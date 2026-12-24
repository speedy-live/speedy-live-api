"""Cloudflare-specific FastAPI application.

This app is isolated from the local SQLite application. Every request obtains
D1/KV/Queue bindings from ASGI scope env; no binding is stored globally.
Email registration remains disabled until an email HTTP service is configured.
"""
import base64
import hashlib
import hmac
import json
import re
import secrets
import time
import uuid
from datetime import datetime, timezone
from pathlib import PurePath

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .cloudflare_d1 import D1Store
from .private_media_storage import private_storage
from .d1_account_store import D1AccountStore
from .d1_media_repository import D1MediaRepository
from .d1_processing_job_repository import D1ProcessingJobRepository
from .d1_call_invitation_repository import D1CallInvitationRepository
from .cloudflare_email import send_verification_email
from .media_validation import validate_image
from .config import MAX_UPLOAD_BYTES
from .worker_crypto import constant_time_equal, hmac_sha256, pbkdf2_sha256, sha256_hex
from .engine.runtime import swap_engine
from .engine.service_client import get_engine_capability
from .engine.contract import IdentityManifest, IdentityPhoto, SwapMode, validate_identity_manifest

app = FastAPI(title="SPEEDY LIVE API", version="0.3.0-cloudflare")

@app.get("/")
async def api_root():
    """Human-readable service landing endpoint; health/readiness remain separate checks."""
    return {
        "service": "SPEEDY LIVE API",
        "status": "online",
        "environment": "staging",
        "health": "/health",
        "readiness": "/ready",
        "engine_capabilities": "/engine/capabilities",
    }
bearer = HTTPBearer(auto_error=False)
CONSENT_VERSION = "photo-processing-v1"
CONSENT_PURPOSE = (
    "Store this photo privately so you can request photo-animation processing. "
    "The photo is not used to train models."
)


def _env(request: Request):
    env = request.scope.get("env")
    if env is None or getattr(env, "DB", None) is None:
        raise HTTPException(status_code=503, detail="Cloudflare D1 database binding is unavailable")
    return env


def _media_binding(env):
    bucket = getattr(env, "R2_MEDIA", None) or getattr(env, "MEDIA_KV", None)
    if bucket is None:
        raise HTTPException(status_code=503, detail="Private media storage is unavailable")
    return bucket


@app.middleware("http")
async def cloudflare_cors(request: Request, call_next):
    origin = request.headers.get("origin")
    env = request.scope.get("env")
    configured = getattr(env, "ALLOWED_ORIGINS", "") if env else ""
    allowed = {item.strip() for item in str(configured).split(",") if item.strip()}
    if request.method == "OPTIONS":
        if not origin or origin not in allowed:
            return Response(status_code=403)
        response = Response(status_code=204)
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Allow-Credentials"] = "true"
        response.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, DELETE, OPTIONS"
        response.headers["Access-Control-Allow-Headers"] = "Authorization, Content-Type"
        response.headers["Access-Control-Max-Age"] = "600"
        response.headers["Vary"] = "Origin"
        return response
    response = await call_next(request)
    if origin and origin in allowed:
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Allow-Credentials"] = "true"
        response.headers["Vary"] = "Origin"
    return response


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _secret(env) -> bytes:
    secret = getattr(env, "JWT_SECRET", None)
    if not secret or len(str(secret)) < 32:
        raise HTTPException(status_code=503, detail="Authentication secret is not configured")
    return str(secret).encode()


def _call_ice_servers(account_id: str, env) -> dict:
    """Return public STUN URLs and short-lived TURN REST credentials, never the shared secret."""
    def csv_values(name: str) -> list[str]:
        raw = getattr(env, name, "")
        return [item.strip() for item in str(raw or "").split(",") if item.strip()]

    stun_urls = csv_values("STUN_URLS")
    turn_urls = csv_values("TURN_URLS")
    ice_servers = []
    if stun_urls:
        ice_servers.append({"urls": stun_urls})

    turn_configured = False
    shared_secret = str(getattr(env, "TURN_SHARED_SECRET", "") or "")
    if turn_urls and len(shared_secret.encode("utf-8")) >= 32:
        try:
            ttl = int(getattr(env, "TURN_CREDENTIAL_TTL_SECONDS", 600))
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=500, detail="TURN credential TTL configuration is invalid") from exc
        if not 60 <= ttl <= 3600:
            raise HTTPException(status_code=500, detail="TURN credential TTL must be between 60 and 3600 seconds")
        expires = int(time.time()) + ttl
        username = f"{expires}:{account_id}"
        digest = hmac.new(
            shared_secret.encode("utf-8"),
            username.encode("utf-8"),
            hashlib.sha1,
        ).digest()
        credential = base64.b64encode(digest).decode("ascii")
        ice_servers.append({
            "urls": turn_urls,
            "username": username,
            "credential": credential,
        })
        turn_configured = True

    return {
        "ice_servers": ice_servers,
        "stun_configured": bool(stun_urls),
        "turn_configured": turn_configured,
        "credential_ttl_seconds": ttl if turn_configured else None,
    }


async def _issue_call_ticket(account_id: str, room: dict, env) -> str:
    """Mint a short-lived, room- and account-scoped WebSocket ticket."""
    now = int(time.time())
    room_expiry = int(datetime.fromisoformat(room["expires_at"]).timestamp())
    expiry = min(now + 120, room_expiry)
    if expiry <= now:
        raise HTTPException(status_code=410, detail="Call room has expired")
    key = await hmac_sha256(_secret(env), b"speedy-live-call-ticket-v1")
    payload = _b64(json.dumps({
        "sub": account_id,
        "room": room["id"],
        "exp": expiry,
        "nonce": secrets.token_urlsafe(18),
    }, separators=(",", ":"), sort_keys=True).encode())
    signature = _b64(await hmac_sha256(key, payload.encode()))
    return payload + "." + signature


async def _issue_token(account: dict, env) -> str:
    now = int(time.time())
    header = _b64(b'{"alg":"HS256","typ":"JWT"}')
    payload = _b64(json.dumps({
        "sub": account["id"], "role": account["role"], "iss": "speedy-live-api",
        "iat": now, "exp": now + 1800, "jti": str(uuid.uuid4()),
    }, separators=(",", ":")).encode())
    signing = f"{header}.{payload}".encode()
    signature = await hmac_sha256(_secret(env), signing)
    return f"{header}.{payload}.{_b64(signature)}"


async def _account_from_token(request: Request, credentials: HTTPAuthorizationCredentials = Depends(bearer)):
    if credentials is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    env = _env(request)
    debug = str(getattr(env, "DEBUG", "")).lower() == "true"
    try:
        if debug:
            print("SPEEDY LIVE auth: validating access token")
        header, payload, signature = credentials.credentials.split(".")
        header_data = json.loads(base64.urlsafe_b64decode(header + "=" * (-len(header) % 4)))
        if header_data != {"alg": "HS256", "typ": "JWT"}:
            raise ValueError("header")
        signing = f"{header}.{payload}".encode()
        expected = await hmac_sha256(_secret(env), signing)
        actual = base64.urlsafe_b64decode(signature + "=" * (-len(signature) % 4))
        if not constant_time_equal(expected, actual):
            raise ValueError("signature")
        if debug:
            print("SPEEDY LIVE auth: signature valid")
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        if claims.get("iss") != "speedy-live-api" or int(claims.get("exp", 0)) <= int(time.time()):
            raise ValueError("expiry")
        if not claims.get("jti") or claims.get("role") not in ("customer", "admin"):
            raise ValueError("claims")
        store = D1AccountStore(env.DB)
        if await store.token_is_revoked(claims["jti"]):
            raise ValueError("revoked")
        if debug:
            print("SPEEDY LIVE auth: token revocation check passed")
        account = await store.get(claims["sub"])
        if debug:
            print("SPEEDY LIVE auth: account lookup completed")
        if (not account or not account["is_active"] or not account["is_verified"]
                or account["role"] != claims["role"]):
            raise ValueError("account")
        return account, claims
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Invalid or expired access token") from exc


async def customer_account(auth=Depends(_account_from_token)):
    account, _ = auth
    if account["role"] != "customer":
        raise HTTPException(status_code=403, detail="Customer account required")
    return account


async def admin_account(auth=Depends(_account_from_token)):
    account, _ = auth
    if account["role"] != "admin":
        raise HTTPException(status_code=403, detail="Administrator access required")
    return account


def _email(value: str) -> str:
    normalized = value.strip().lower()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", normalized):
        raise HTTPException(status_code=422, detail="Enter a valid email address")
    return normalized


@app.get("/health")
async def health():
    return {"status": "ok", "service": "speedy-live-api-cloudflare"}

@app.get("/engine/capabilities")
async def engine_capabilities(request: Request):
    """Report the installed runtime's actual capability; never simulate readiness."""
    capability = await get_engine_capability(_env(request))
    return {
        "engine_name": capability.name,
        "contract_version": capability.contract_version,
        "available": capability.available,
        "qualified": capability.qualified,
        "status": capability.status,
        "supported_modes": list(capability.supported_modes),
        "planned_modes": list(capability.planned_modes),
        "reason": capability.reason,
        "live_calling": False,
        "lip_sync": False,
    }



@app.get("/ready")
async def ready(request: Request):
    env = request.scope.get("env")
    crypto_checks = {}
    try:
        crypto_checks["sha256"] = (
            await sha256_hex(b"speedy-live") == "a9cb5e642e4ff13e0c7e348720dbdc059d12cd22ef61ac61cb537214adb4c904"
        )
    except Exception as exc:
        crypto_checks["sha256"] = False
    try:
        crypto_checks["hmac"] = (
            await hmac_sha256(b"self-test-key", b"speedy-live") == bytes.fromhex(
                "b521ccd4fbd839415c81dda5d4e10f5fa12a049d5a0f6100b441bb81fde3d16c"
            )
        )
    except Exception as exc:
        crypto_checks["hmac"] = False
    try:
        crypto_checks["pbkdf2"] = (
            await pbkdf2_sha256(
                "worker-self-test", b"0123456789abcdef", 1000
            ) == "d28555793b46217fa2e5c97938ce058a3aae05cb874fea2784e799a41fc9ab02"
        )
    except Exception as exc:
        crypto_checks["pbkdf2"] = False
    # The local Worker smoke environment enables DEBUG. Exercise the full
    # account-hash cost there so login stalls can be separated from D1/route
    # behavior. Production readiness checks retain the lightweight self-test.
    if str(getattr(env, "DEBUG", "")).lower() == "true":
        try:
            crypto_checks["pbkdf2_account_cost"] = (
                await pbkdf2_sha256(
                    "worker-self-test", b"0123456789abcdef", 310_000
                ) == "3456eb5cf3ceec2a34d91ba4be9e43767e292accb2531062842010b72bd5d54d"
            )
        except Exception:
            crypto_checks["pbkdf2_account_cost"] = False
    crypto_ok = all(crypto_checks.values())
    d1_query_ok = False
    if env and getattr(env, "DB", None):
        try:
            probe = await D1Store(env.DB).first("SELECT 1 AS ready")
            d1_query_ok = bool(probe and int(probe.get("ready", 0)) == 1)
        except Exception:
            d1_query_ok = False
    engine_capability = await get_engine_capability(env) if env else await swap_engine.capability()
    return {
        "status": "not_ready_for_customer_workloads",
        "runtime": "cloudflare-python-worker",
        "web_crypto_ok": crypto_ok,
        "web_crypto_checks": crypto_checks,
        "d1_configured": bool(env and getattr(env, "DB", None)),
        "d1_query_ok": d1_query_ok,
        "kv_media_configured": bool(env and getattr(env, "MEDIA_KV", None)),
        "email_configured": bool(env and getattr(env, "EMAIL_API_URL", None)
                                 and getattr(env, "EMAIL_API_KEY", None)
                                 and getattr(env, "EMAIL_FROM", None)),
        "animation_engine": {
            "available": engine_capability.available,
            "qualified": engine_capability.qualified,
            "status": engine_capability.status,
            "supported_modes": list(engine_capability.supported_modes),
        },
        "live_calling": "webrtc_signaling_only" if env and getattr(env, "CALL_ROOMS", None) else "not_configured",
        "recording": "not_implemented",
    }


@app.post("/auth/register", status_code=202)
async def register(data: dict, request: Request):
    env = _env(request)
    email = _email(str(data.get("email", "")))
    password = data.get("password")
    if not isinstance(password, str) or not 12 <= len(password) <= 256:
        raise HTTPException(status_code=422, detail="Password must be 12–256 characters")
    if not all(getattr(env, name, None) for name in ("EMAIL_API_URL", "EMAIL_API_KEY", "EMAIL_FROM")):
        raise HTTPException(status_code=503, detail="Email verification delivery is not configured yet")
    store = D1AccountStore(env.DB)
    existing = await store.get_by_email(email)
    if existing:
        # A previous registration may have succeeded while the user never
        # received the verification message. Re-send only for the same
        # active, unverified customer after proving password ownership.
        generic = {"message": "If this account needs verification, a new email will be sent."}
        if (existing["is_active"] and existing["role"] == "customer"
                and not existing["is_verified"]
                and await store.verify_password(existing, password)
                and await store.allow_verification_resend(existing["id"])):
            try:
                token = await store.issue_email_token(existing["id"])
                await send_verification_email(env, email, token)
            except Exception as exc:
                await store.clear_email_tokens(existing["id"])
                raise HTTPException(
                    status_code=503,
                    detail="Email delivery is temporarily unavailable; please try again.",
                ) from exc
        return generic
    account = await store.create(email, password, role="customer")
    try:
        token = await store.issue_email_token(account["id"])
        await send_verification_email(env, email, token)
    except Exception as exc:
        await store.delete_unverified_account(account["id"])
        raise HTTPException(status_code=503, detail="Email verification delivery failed; please try again.") from exc
    return {"message": "Check your email for your one-time verification code."}


@app.post("/auth/verify-email")
async def verify_email(data: dict, request: Request):
    token = data.get("token")
    if not isinstance(token, str) or not 20 <= len(token) <= 200:
        raise HTTPException(status_code=400, detail="Verification code is invalid or expired")
    if not await D1AccountStore(_env(request).DB).consume_email_token(token):
        raise HTTPException(status_code=400, detail="Verification code is invalid or expired")
    return {"message": "Email verified. You can now sign in."}


@app.post("/auth/resend-verification")
async def resend_verification(data: dict, request: Request):
    env = _env(request)
    email = _email(str(data.get("email", "")))
    password = data.get("password")
    if not isinstance(password, str) or len(password) > 256:
        return {"message": "If the account needs verification, a new email will be sent."}
    ip = request.client.host if request.client else "unknown"
    store = D1AccountStore(env.DB)
    generic = {"message": "If the account needs verification, a new email will be sent."}
    if await store.login_is_blocked(email, ip):
        return generic
    account = await store.get_by_email(email)
    if not account or not account["is_active"] or not await store.verify_password(account, password):
        await store.record_login_failure(email, ip)
        return generic
    await store.clear_login_failures(email, ip)
    if account["role"] != "customer" or account["is_verified"]:
        return generic
    if not await store.allow_verification_resend(account["id"]):
        return generic
    try:
        token = await store.issue_email_token(account["id"])
        await send_verification_email(env, email, token)
    except Exception as exc:
        await store.clear_email_tokens(account["id"])
        raise HTTPException(status_code=503, detail="Email delivery is temporarily unavailable") from exc
    return generic


@app.post("/auth/login")
async def login(data: dict, request: Request):
    env = _env(request)
    debug = str(getattr(env, "DEBUG", "")).lower() == "true"
    email = _email(str(data.get("email", "")))
    password = data.get("password")
    if not isinstance(password, str) or len(password) > 256:
        raise HTTPException(status_code=401, detail="Email or password is incorrect")
    ip = request.client.host if request.client else "unknown"
    store = D1AccountStore(env.DB)
    if debug:
        print("SPEEDY LIVE login: checking failed-login limit")
    if await store.login_is_blocked(email, ip):
        raise HTTPException(status_code=429, detail="Too many failed attempts. Try again in 15 minutes.")
    if debug:
        print("SPEEDY LIVE login: loading account")
    account = await store.get_by_email(email)
    if debug:
        print("SPEEDY LIVE login: account lookup completed")
    if not account or not account["is_active"] or not await store.verify_password(account, password):
        if debug:
            print("SPEEDY LIVE login: password check rejected")
        await store.record_login_failure(email, ip)
        raise HTTPException(status_code=401, detail="Email or password is incorrect")
    if debug:
        print("SPEEDY LIVE login: password check passed")
    if not account["is_verified"]:
        raise HTTPException(status_code=403, detail="Please verify your email before signing in")
    await store.clear_login_failures(email, ip)
    if debug:
        print("SPEEDY LIVE login: issuing access token")
    return {
        "access_token": await _issue_token(account, env), "token_type": "bearer",
        "account": {"id": account["id"], "email": account["email"],
                    "role": account["role"], "is_verified": True},
    }


@app.post("/auth/logout")
async def logout(request: Request, auth=Depends(_account_from_token)):
    _, claims = auth
    await D1AccountStore(_env(request).DB).revoke_token(claims["jti"], claims["exp"])
    return {"message": "Signed out successfully."}


@app.get("/auth/me")
async def customer_me(account=Depends(customer_account)):
    return {"id": account["id"], "email": account["email"], "role": "customer", "is_verified": True}


@app.get("/admin/auth/me")
async def admin_me(account=Depends(admin_account)):
    return {"id": account["id"], "email": account["email"], "role": "admin", "is_verified": True}

@app.post("/calls/invitations", status_code=201)
async def create_call_invitation(data: dict, request: Request, account=Depends(customer_account)):
    """Invite one verified customer; this does not yet create a media room."""
    callee_id = data.get("callee_account_id")
    if not isinstance(callee_id, str) or not callee_id.strip() or len(callee_id) > 80:
        raise HTTPException(status_code=422, detail="A valid customer account ID is required")
    callee_id = callee_id.strip()
    if callee_id == account["id"]:
        raise HTTPException(status_code=422, detail="You cannot call your own account")

    env = _env(request)
    callee = await D1Store(env.DB).first(
        """SELECT id FROM accounts
           WHERE id=? AND role='customer' AND is_active=1 AND is_verified=1""",
        (callee_id,),
    )
    if not callee:
        raise HTTPException(status_code=404, detail="Customer account is unavailable")

    try:
        invitation = await D1CallInvitationRepository(env.DB).create(account["id"], callee_id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {
        "invitation": invitation,
        "signaling_service_configured": bool(getattr(env, "CALL_ROOMS", None)),
        "media_transport_ready": False,
        "message": "Call invitation sent. The recipient must accept before a signaling room is created.",
    }


@app.get("/calls/invitations")
async def list_call_invitations(request: Request, limit: int = 50,
                                account=Depends(customer_account)):
    items = await D1CallInvitationRepository(_env(request).DB).list_for_account(
        account["id"], limit
    )
    return {"items": items, "signaling_service_configured": bool(getattr(_env(request), "CALL_ROOMS", None))}


@app.post("/calls/invitations/{invitation_id}/accept")
async def accept_call_invitation(invitation_id: str, request: Request,
                                 account=Depends(customer_account)):
    env = _env(request)
    if getattr(env, "CALL_ROOMS", None) is None:
        raise HTTPException(status_code=503, detail="Call signaling is not configured")
    try:
        room = await D1CallInvitationRepository(env.DB).accept(
            account["id"], invitation_id
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Pending call invitation not found") from exc
    return {
        "invitation_id": invitation_id,
        "status": "accepted",
        "room_id": room["id"],
        "room_expires_at": room["expires_at"],
        "signaling_available": True,
        "media_transport_ready": False,
        "message": "Invitation accepted and a signaling room was created. Camera/microphone and ICE/TURN media setup are still required.",
    }


@app.get("/calls/ice-config")
async def get_call_ice_config(request: Request, account=Depends(customer_account)):
    """Return ICE server URLs and short-lived TURN credentials for this customer."""
    return _call_ice_servers(account["id"], _env(request))


@app.get("/calls/rooms/{room_id}/ticket")
async def get_call_room_ticket(room_id: str, request: Request,
                               account=Depends(customer_account)):
    """Issue a fresh short-lived ticket only to a participant in an active room."""
    now = datetime.now(timezone.utc).isoformat()
    room = await D1Store(_env(request).DB).first(
        """SELECT id,caller_account_id,callee_account_id,expires_at
           FROM call_rooms
           WHERE id=? AND status='active' AND expires_at>?
             AND (caller_account_id=? OR callee_account_id=?)""",
        (room_id, now, account["id"], account["id"]),
    )
    if not room:
        raise HTTPException(status_code=404, detail="Active call room not found")
    env = _env(request)
    if getattr(env, "CALL_ROOMS", None) is None:
        raise HTTPException(status_code=503, detail="Call signaling is not configured")
    ticket = await _issue_call_ticket(account["id"], room, env)
    return {
        "room_id": room_id,
        "ticket": ticket,
        "websocket_path": f"/calls/rooms/{room_id}/signal",
        "auth_message": {"type": "auth", "ticket": ticket},
        "expires_in": 120,
        "signaling_available": True,
        "media_transport_ready": False,
    }


@app.get("/calls/history")
async def get_call_history(request: Request, limit: int = 50,
                           account=Depends(customer_account)):
    """Return only call history belonging to the authenticated participant."""
    safe_limit = max(1, min(int(limit), 100))
    items = await D1Store(_env(request).DB).all(
        """SELECT r.id AS room_id,r.invitation_id,r.status,r.created_at,
                  r.started_at,r.ended_at,r.expires_at,
                  CASE WHEN r.caller_account_id=? THEN r.callee_account_id
                       ELSE r.caller_account_id END AS peer_account_id,
                  (SELECT COUNT(*) FROM call_recording_consents c
                   WHERE c.room_id=r.id AND c.consented=1) AS recording_consent_count
           FROM call_rooms r
           WHERE r.caller_account_id=? OR r.callee_account_id=?
           ORDER BY r.created_at DESC LIMIT ?""",
        (account["id"], account["id"], account["id"], safe_limit),
    )
    return {"items": items, "recording_available": False}


@app.get("/calls/rooms/{room_id}/recording-consent")
async def get_call_recording_consent(room_id: str, request: Request,
                                     account=Depends(customer_account)):
    db = D1Store(_env(request).DB)
    room = await db.first(
        """SELECT id,status,caller_account_id,callee_account_id
           FROM call_rooms WHERE id=? AND (caller_account_id=? OR callee_account_id=?)""",
        (room_id, account["id"], account["id"]),
    )
    if not room:
        raise HTTPException(status_code=404, detail="Call room not found")
    consents = await db.all(
        """SELECT account_id,consented,updated_at FROM call_recording_consents
           WHERE room_id=?""",
        (room_id,),
    )
    by_account = {item["account_id"]: bool(item["consented"]) for item in consents}
    return {
        "room_id": room_id,
        "participants": {
            room["caller_account_id"]: by_account.get(room["caller_account_id"], False),
            room["callee_account_id"]: by_account.get(room["callee_account_id"], False),
        },
        "both_participants_consented": (
            by_account.get(room["caller_account_id"], False)
            and by_account.get(room["callee_account_id"], False)
        ),
        "recording_available": False,
        "message": "Consent preferences are recorded, but call recording is not implemented or enabled.",
    }


@app.put("/calls/rooms/{room_id}/recording-consent")
async def set_call_recording_consent(room_id: str, data: dict, request: Request,
                                     account=Depends(customer_account)):
    consented = data.get("consented")
    if not isinstance(consented, bool):
        raise HTTPException(status_code=422, detail="consented must be true or false")
    db = D1Store(_env(request).DB)
    room = await db.first(
        """SELECT id,status FROM call_rooms
           WHERE id=? AND status='active' AND expires_at>?
             AND (caller_account_id=? OR callee_account_id=?)""",
        (room_id, datetime.now(timezone.utc).isoformat(), account["id"], account["id"]),
    )
    if not room:
        raise HTTPException(status_code=404, detail="Active call room not found")
    now = datetime.now(timezone.utc).isoformat()
    await db.run(
        """INSERT INTO call_recording_consents(room_id,account_id,consented,updated_at)
           VALUES(?,?,?,?)
           ON CONFLICT(room_id,account_id) DO UPDATE SET
             consented=excluded.consented,updated_at=excluded.updated_at""",
        (room_id, account["id"], 1 if consented else 0, now),
    )
    return {
        "room_id": room_id,
        "your_consent": consented,
        "recording_available": False,
        "message": "Your recording consent preference was saved. Recording remains unavailable until a recording service is implemented.",
    }


@app.post("/calls/invitations/{invitation_id}/reject")
async def reject_call_invitation(invitation_id: str, request: Request,
                                 account=Depends(customer_account)):
    changed = await D1CallInvitationRepository(_env(request).DB).respond(
        account["id"], invitation_id, "rejected"
    )
    if not changed:
        raise HTTPException(status_code=404, detail="Pending call invitation not found")
    return {"invitation_id": invitation_id, "status": "rejected"}


@app.delete("/calls/invitations/{invitation_id}")
async def cancel_call_invitation(invitation_id: str, request: Request,
                                 account=Depends(customer_account)):
    changed = await D1CallInvitationRepository(_env(request).DB).cancel(
        account["id"], invitation_id
    )
    if not changed:
        raise HTTPException(status_code=404, detail="Pending call invitation not found")
    return {"invitation_id": invitation_id, "status": "cancelled"}


@app.get("/admin/processing/summary")
async def admin_processing_summary(request: Request, account=Depends(admin_account)):
    """Privacy-safe processing queue totals; never returns customer or media identifiers."""
    env = _env(request)
    try:
        rows = await D1Store(env.DB).all(
            """SELECT status,mode,COUNT(*) AS count
               FROM processing_jobs
               GROUP BY status,mode"""
        )
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail="Processing job statistics are unavailable; apply the processing migrations first.",
        ) from exc

    statuses = {name: 0 for name in ("queued", "processing", "completed", "failed", "cancelled")}
    modes = {name: 0 for name in ("photo", "face", "body", "movement", "full")}
    for row in rows:
        status = row.get("status")
        mode = row.get("mode")
        count = max(0, int(row.get("count", 0)))
        if status in statuses:
            statuses[status] += count
        if mode in modes:
            modes[mode] += count

    return {
        "total": sum(statuses.values()),
        "by_status": statuses,
        "by_mode": modes,
        "processing_queue_binding": (
            "configured" if getattr(env, "MEDIA_PROCESSING", None) else "unavailable"
        ),
        "model_inference": "qualified" if (await get_engine_capability(env)).qualified else "not_qualified",
    }


@app.get("/admin/processing/jobs")
async def admin_processing_jobs(
    request: Request, limit: int = 25, offset: int = 0,
    status: str | None = None, account=Depends(admin_account),
):
    """Privacy-minimal recent job operations; never returns media or identity IDs."""
    if limit < 1 or limit > 100 or offset < 0:
        raise HTTPException(status_code=422, detail="Invalid pagination")
    allowed_statuses = {"queued", "processing", "completed", "failed", "cancelled"}
    if status is not None and status not in allowed_statuses:
        raise HTTPException(status_code=422, detail="Invalid processing status")
    where = "WHERE 1=1"
    params = []
    if status:
        where += " AND j.status=?"
        params.append(status)
    store = D1Store(_env(request).DB)
    total_row = await store.first(
        f"SELECT COUNT(*) AS total FROM processing_jobs j {where}", tuple(params)
    )
    rows = await store.all(
        f"""SELECT j.id,j.mode,j.status,j.progress,j.stage,j.error_code,
                   j.created_at,j.updated_at,j.started_at,j.completed_at,
                   a.email AS customer_email
            FROM processing_jobs j
            JOIN accounts a ON a.id=j.account_id
            {where}
            ORDER BY j.created_at DESC LIMIT ? OFFSET ?""",
        tuple(params + [limit, offset]),
    )
    return {
        "items": [{
            "id": row["id"], "mode": row["mode"], "status": row["status"],
            "progress": int(row["progress"]), "stage": row["stage"],
            "error_code": row.get("error_code"), "created_at": row["created_at"],
            "updated_at": row["updated_at"], "started_at": row.get("started_at"),
            "completed_at": row.get("completed_at"), "customer_email": row["customer_email"],
        } for row in rows],
        "total": int((total_row or {}).get("total", 0)),
        "limit": limit, "offset": offset,
    }


@app.get("/admin/engine/status")
async def admin_engine_status(request: Request, account=Depends(admin_account)):
    """Protected operational snapshot; never reports an uninstalled model as ready."""
    env = _env(request)
    d1_ok = False
    try:
        probe = await D1Store(env.DB).first("SELECT 1 AS ready")
        d1_ok = bool(probe and int(probe.get("ready", 0)) == 1)
    except Exception:
        d1_ok = False
    media_configured = bool(getattr(env, "R2_MEDIA", None) or getattr(env, "MEDIA_KV", None))
    queue_configured = bool(getattr(env, "MEDIA_DELETIONS", None))
    capability = await get_engine_capability(env)
    return {
        "service": "SPEEDY LIVE",
        "environment": "staging",
        "api": "online",
        "database": "online" if d1_ok else "unavailable",
        "private_media_binding": "R2" if getattr(env, "R2_MEDIA", None) else ("KV staging fallback" if media_configured else "unavailable"),
        "deletion_queue_binding": "configured" if queue_configured else "unavailable",
        "processing_queue_binding": (
            "configured" if getattr(env, "MEDIA_PROCESSING", None) else "unavailable"
        ),
        "photorealistic_swap_engine": {
            "available": capability.available,
            "qualified": capability.qualified,
            "status": capability.status,
            "supported_modes": list(capability.supported_modes),
            "planned_modes": list(capability.planned_modes),
            "reason": capability.reason,
        },
        "live_calling": "webrtc_signaling_only" if getattr(env, "CALL_ROOMS", None) else "not_configured",
        "recording": "not_implemented",
    }


def _public_asset(asset: dict) -> dict:
    return {
        "id": asset["id"], "original_filename": asset["original_filename"],
        "mime_type": asset["mime_type"], "byte_size": asset["byte_size"],
        "sha256": asset["sha256"], "created_at": asset["created_at"],
        "deleted_at": asset["deleted_at"], "consent_active": bool(asset["consent_active"]),
    }


@app.post("/processing/jobs", status_code=202)
async def submit_processing_job(data: dict, request: Request, account=Depends(customer_account)):
    """Queue a job only after a real, qualified inference runtime is available."""
    media_id = str(data.get("media_id", "")).strip()
    identity_id = str(data.get("identity_id", "")).strip()
    mode = str(data.get("mode", "")).strip()
    capability = await get_engine_capability(_env(request))
    if (not capability.available or not capability.qualified
            or mode not in capability.supported_modes):
        raise HTTPException(
            status_code=503,
            detail="AI processing is not available yet. Your photo has not been submitted or queued.",
        )

    if not media_id or not identity_id or mode not in {"photo", "face", "body", "movement", "full"}:
        raise HTTPException(status_code=422, detail="A source photo, identity and valid processing mode are required")

    env = _env(request)
    queue = getattr(env, "MEDIA_PROCESSING", None)
    if queue is None:
        raise HTTPException(status_code=503, detail="The private processing queue is not configured")

    source = await D1MediaRepository(env.DB).get_asset(account["id"], media_id)
    if not source or source["deleted_at"] or not source["consent_active"]:
        raise HTTPException(status_code=404, detail="Source photo not found or processing consent is inactive")

    identity = await D1Store(env.DB).first(
        """SELECT manifest_json FROM photo_identities
           WHERE id=? AND account_id=? AND deleted_at IS NULL""",
        (identity_id, account["id"]),
    )
    if not identity:
        raise HTTPException(status_code=404, detail="Registered identity not found")
    try:
        manifest = json.loads(identity["manifest_json"])
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=409, detail="Registered identity manifest is invalid") from exc
    consent = manifest.get("consent", {})
    allowed_modes = manifest.get("requested_modes", [])
    if (manifest.get("owner_account_id") != account["id"]
            or consent.get("granted") is not True
            or consent.get("purpose") != "photorealistic-live-swap"
            or mode not in allowed_modes):
        raise HTTPException(status_code=403, detail="The identity does not authorize this processing request")

    job = await D1ProcessingJobRepository(env.DB).create(
        account["id"], media_id, identity_id, mode
    )
    try:
        await queue.send(json.dumps({
            "type": "processing_job",
            "job_id": job["id"],
            "schema_version": 1,
        }), contentType="text")
    except Exception as exc:
        # Keep the durable queued record for scheduled recovery; do not claim it was dispatched.
        if str(getattr(env, "DEBUG", "")).lower() == "true":
            print(f"SPEEDY LIVE processing queue publish failed: {type(exc).__name__}")
        raise HTTPException(
            status_code=503,
            detail="The processing request was saved but could not be dispatched. Please retry shortly.",
        ) from exc
    return {"job": job, "message": "Processing request accepted."}


@app.get("/processing/jobs")
async def list_processing_jobs(request: Request, account=Depends(customer_account)):
    """Return only processing jobs owned by the authenticated customer."""
    repository = D1ProcessingJobRepository(_env(request).DB)
    return {"items": await repository.list(account["id"], limit=100)}


@app.get("/processing/jobs/{job_id}")
async def get_processing_job(job_id: str, request: Request, account=Depends(customer_account)):
    job = await D1ProcessingJobRepository(_env(request).DB).get(account["id"], job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Processing job not found")
    return job


@app.delete("/processing/jobs/{job_id}")
async def cancel_processing_job(job_id: str, request: Request, account=Depends(customer_account)):
    repository = D1ProcessingJobRepository(_env(request).DB)
    if await repository.cancel(account["id"], job_id):
        return {"message": "Processing cancellation requested.", "job_id": job_id}
    job = await repository.get(account["id"], job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Processing job not found")
    raise HTTPException(status_code=409, detail="This processing job can no longer be cancelled")


@app.get("/processing/jobs/{job_id}/result")
async def get_processing_result(job_id: str, request: Request, account=Depends(customer_account)):
    env = _env(request)
    result = await D1ProcessingJobRepository(env.DB).get_result(account["id"], job_id)
    if not result:
        job = await D1ProcessingJobRepository(env.DB).get(account["id"], job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Processing job not found")
        raise HTTPException(status_code=409, detail="The processing result is not ready")
    try:
        data = await private_storage(env).get(result["result_storage_key"])
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Processing result is no longer available") from exc
    return Response(
        content=data,
        media_type=result["result_mime_type"],
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": 'attachment; filename="speedy-live-result"',
        },
    )


@app.post("/media", status_code=201)
async def upload_photo(
    request: Request,
    file: UploadFile = File(...),
    consent: bool = Form(...),
    account=Depends(customer_account),
):
    if not consent:
        raise HTTPException(status_code=400, detail="Explicit photo-processing consent is required.")
    filename = PurePath(file.filename or "photo").name[:180]
    declared_type = (file.content_type or "").lower()
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    await file.close()
    try:
        mime_type, width, height = validate_image(data, declared_type)
    except ValueError as exc:
        raise HTTPException(status_code=415, detail=str(exc)) from exc

    env = _env(request)
    storage = private_storage(env)
    repository = D1MediaRepository(env.DB)
    key = f"{uuid.uuid4().hex[:2]}/{uuid.uuid4().hex}.bin"
    await storage.put(key, data, mime_type)
    try:
        asset = await repository.create_asset(
            account["id"], key, filename, mime_type, len(data),
            await sha256_hex(data), CONSENT_VERSION, CONSENT_PURPOSE,
        )
    except Exception:
        await storage.delete(key)
        raise
    return _public_asset(asset) | {"width": width, "height": height}


@app.get("/admin/identities/summary")
async def admin_identity_summary(request: Request, account=Depends(admin_account)):
    """Privacy-preserving identity inventory; never returns customer photos or manifests."""
    env = _env(request)
    row = await D1Store(env.DB).first(
        """SELECT COUNT(*) AS total,
                  SUM(CASE WHEN deleted_at IS NULL THEN 1 ELSE 0 END) AS active,
                  SUM(CASE WHEN deleted_at IS NOT NULL THEN 1 ELSE 0 END) AS deleted
           FROM photo_identities"""
    )
    return {
        "total_identities": int((row or {}).get("total") or 0),
        "active_identities": int((row or {}).get("active") or 0),
        "deleted_identities": int((row or {}).get("deleted") or 0),
        "photos_visible_to_admin": False,
        "engine_status": "foundation_only",
    }


@app.post("/identities", status_code=201)
async def create_identity(data: dict, request: Request, account=Depends(customer_account)):
    """Register a consented identity manifest using only this customer's stored photos."""
    env = _env(request)
    photos_data = data.get("photos")
    modes_data = data.get("requested_modes")
    if not isinstance(photos_data, list) or not isinstance(modes_data, list):
        raise HTTPException(status_code=422, detail="Photos and requested swap modes are required")
    try:
        photos = tuple(IdentityPhoto(
            media_id=str(item["media_id"]),
            mime_type=str(item["mime_type"]),
            width=int(item["width"]),
            height=int(item["height"]),
            sha256=str(item["sha256"]),
        ) for item in photos_data)
        manifest = IdentityManifest(
            identity_id=str(data.get("identity_id") or uuid.uuid4()),
            owner_account_id=account["id"],
            photos=photos,
            consent_granted=data.get("consent_granted") is True,
            consent_purpose=str(data.get("consent_purpose", "")),
            consent_version=str(data.get("consent_version", "")),
            consented_at=str(data.get("consented_at", "")),
            requested_modes=tuple(SwapMode(mode) for mode in modes_data),
            contract_version=str(data.get("contract_version", "1.0.0")),
        )
        validate_identity_manifest(manifest, expected_owner=account["id"])
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc) or "Identity manifest is invalid") from exc

    for photo in manifest.photos:
        stored = await D1MediaRepository(env.DB).get_asset(account["id"], photo.media_id)
        if (not stored or stored["deleted_at"] or not stored["consent_active"]
                or stored["mime_type"] != photo.mime_type
                or int(stored["byte_size"]) <= 0
                or stored["sha256"].lower() != photo.sha256.lower()):
            raise HTTPException(status_code=422, detail="Every identity photo must be an active, owned upload")
    manifest_json = json.dumps({
        "contract_version": manifest.contract_version,
        "identity_id": manifest.identity_id,
        "owner_account_id": account["id"],
        "photos": [photo.__dict__ for photo in manifest.photos],
        "consent": {
            "granted": True,
            "purpose": manifest.consent_purpose,
            "version": manifest.consent_version,
            "granted_at": manifest.consented_at,
        },
        "requested_modes": [mode.value for mode in manifest.requested_modes],
    }, separators=(",", ":"))
    await D1Store(env.DB).run(
        """INSERT INTO photo_identities
           (id,account_id,manifest_json,consent_version,created_at,deleted_at)
           VALUES(?,?,?,?,?,NULL)""",
        (manifest.identity_id, account["id"], manifest_json,
         manifest.consent_version, manifest.consented_at),
    )
    return {
        "identity_id": manifest.identity_id,
        "status": "registered",
        "engine_status": "foundation_only",
        "message": "Identity manifest saved. Photorealistic reconstruction is not yet deployed.",
    }


@app.get("/identities")
async def list_identities(request: Request, account=Depends(customer_account)):
    env = _env(request)
    rows = await D1Store(env.DB).all(
        """SELECT id,manifest_json,consent_version,created_at
           FROM photo_identities WHERE account_id=? AND deleted_at IS NULL
           ORDER BY created_at DESC LIMIT 100""",
        (account["id"],),
    )
    items = []
    for row in rows:
        manifest = json.loads(row["manifest_json"])
        items.append({
            "identity_id": row["id"],
            "created_at": row["created_at"],
            "consent_version": row["consent_version"],
            "photo_count": len(manifest.get("photos", [])),
            "requested_modes": manifest.get("requested_modes", []),
            "engine_status": "foundation_only",
        })
    return {"items": items}


@app.delete("/identities/{identity_id}")
async def delete_identity(identity_id: str, request: Request, account=Depends(customer_account)):
    env = _env(request)
    result = await D1Store(env.DB).run(
        """UPDATE photo_identities SET deleted_at=?
           WHERE id=? AND account_id=? AND deleted_at IS NULL""",
        (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), identity_id, account["id"]),
    )
    if result["changes"] != 1:
        raise HTTPException(status_code=404, detail="Identity not found")
    return {"message": "Identity manifest deleted and no longer available for processing."}


@app.get("/media")
async def list_photos(request: Request, account=Depends(customer_account)):
    env = _env(request)
    debug = str(getattr(env, "DEBUG", "")).lower() == "true"
    if debug:
        print("SPEEDY LIVE media list: starting D1 query")
    items = await D1MediaRepository(env.DB).list_assets(account["id"])
    if debug:
        print(f"SPEEDY LIVE media list: D1 returned {len(items)} item(s)")
    return {"items": [_public_asset(item) for item in items]}


@app.get("/media/{media_id}")
async def get_photo(media_id: str, request: Request, account=Depends(customer_account)):
    asset = await D1MediaRepository(_env(request).DB).get_asset(account["id"], media_id)
    if not asset or asset["deleted_at"]:
        raise HTTPException(status_code=404, detail="Photo not found")
    return _public_asset(asset)


@app.get("/media/{media_id}/content")
async def get_photo_content(media_id: str, request: Request, account=Depends(customer_account)):
    env = _env(request)
    asset = await D1MediaRepository(env.DB).get_asset(account["id"], media_id)
    if not asset or asset["deleted_at"] or not asset["consent_active"]:
        raise HTTPException(status_code=404, detail="Photo not found")
    try:
        data = await KVPrivateStorage(_media_binding(env)).get(asset["storage_key"])
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Photo content not found") from exc
    return Response(
        content=data, media_type=asset["mime_type"],
        headers={"Cache-Control": "private, no-store",
                 "X-Content-Type-Options": "nosniff",
                 "Content-Disposition": "inline; filename=photo"},
    )


@app.delete("/media/{media_id}")
async def delete_photo(media_id: str, request: Request, account=Depends(customer_account)):
    env = _env(request)
    repository = D1MediaRepository(env.DB)
    if not await repository.request_delete(account["id"], media_id):
        raise HTTPException(status_code=404, detail="Photo not found")
    # D1 queue record is durable even if the producer is temporarily unavailable.
    try:
        await env.MEDIA_DELETIONS.send(json.dumps({"media_id": media_id}), contentType="text")
    except Exception as exc:
        # The durable D1 record remains available to the scheduled recovery
        # handler. Log only the exception type when local DEBUG is enabled.
        if str(getattr(env, "DEBUG", "")).lower() == "true":
            print(f"SPEEDY LIVE deletion Queue publish failed: {type(exc).__name__}")
    return {"message": "Photo deletion requested and processing consent withdrawn."}


# Protected administrator operations. Customer media and identity manifests are
# intentionally excluded from all administrative list/detail responses.
@app.get("/admin/customers")
async def admin_list_customers(
    request: Request,
    q: str = "",
    limit: int = 50,
    offset: int = 0,
    account=Depends(admin_account),
):
    env = _env(request)
    limit = max(1, min(int(limit), 100))
    offset = max(0, min(int(offset), 1000000))
    query = q.strip().lower()[:254]
    where = "WHERE role='customer'"
    params = []
    if query:
        # Literal substring search: percent and underscore are not SQL wildcards.
        where += " AND instr(lower(email), ?) > 0"
        params.append(query)
    count = await D1Store(env.DB).first(
        f"SELECT COUNT(*) AS total FROM accounts {where}", tuple(params)
    )
    rows = await D1Store(env.DB).all(
        f"""SELECT id,email,is_verified,is_active,created_at
            FROM accounts {where}
            ORDER BY created_at DESC LIMIT ? OFFSET ?""",
        tuple(params) + (limit, offset),
    )
    return {
        "items": [{
            "id": row["id"],
            "email": row["email"],
            "is_verified": bool(row["is_verified"]),
            "is_active": bool(row["is_active"]),
            "created_at": row["created_at"],
        } for row in rows],
        "total": int((count or {}).get("total") or 0),
        "limit": limit,
        "offset": offset,
    }


@app.post("/admin/customers/{customer_id}/status")
async def admin_set_customer_status(
    customer_id: str,
    data: dict,
    request: Request,
    account=Depends(admin_account),
):
    active = data.get("is_active")
    if not isinstance(active, bool):
        raise HTTPException(status_code=422, detail="is_active must be a boolean")
    env = _env(request)
    now = datetime.now(timezone.utc).isoformat()
    event_id = str(uuid.uuid4())
    details = json.dumps({"is_active": active}, separators=(",", ":"))
    try:
        results = await D1Store(env.DB).batch([
            ("""UPDATE accounts SET is_active=?
                WHERE id=? AND role='customer' AND is_active<>?""",
             (1 if active else 0, customer_id, 1 if active else 0)),
            ("""INSERT INTO admin_audit_events
                (id,actor_account_id,action,target_type,target_id,details_json,created_at)
                SELECT ?,? ,?, 'customer', ?, ?, ?
                WHERE changes()=1""",
             (event_id, account["id"],
              "customer_activated" if active else "customer_suspended",
              customer_id, details, now)),
        ])
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Customer status update is unavailable. Confirm migration 0006 is applied.") from exc
    if not results or results[0]["changes"] != 1:
        exists = await D1Store(env.DB).first(
            "SELECT id,is_active FROM accounts WHERE id=? AND role='customer'",
            (customer_id,),
        )
        if not exists:
            raise HTTPException(status_code=404, detail="Customer account not found")
        return {"customer_id": customer_id, "is_active": bool(exists["is_active"]), "changed": False}
    return {"customer_id": customer_id, "is_active": active, "changed": True}


@app.get("/admin/audit")
async def admin_list_audit_events(
    request: Request,
    limit: int = 50,
    offset: int = 0,
    account=Depends(admin_account),
):
    limit = max(1, min(int(limit), 100))
    offset = max(0, min(int(offset), 1000000))
    env = _env(request)
    try:
        count = await D1Store(env.DB).first(
            "SELECT COUNT(*) AS total FROM admin_audit_events"
        )
        rows = await D1Store(env.DB).all(
            """SELECT e.id,e.actor_account_id,a.email AS actor_email,e.action,
                      e.target_type,e.target_id,e.details_json,e.created_at
               FROM admin_audit_events e
               LEFT JOIN accounts a ON a.id=e.actor_account_id
               ORDER BY e.created_at DESC LIMIT ? OFFSET ?""",
            (limit, offset),
        )
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Audit history is unavailable. Confirm migration 0006 is applied.") from exc
    events = []
    for row in rows:
        try:
            details = json.loads(row["details_json"] or "{}")
        except (TypeError, ValueError):
            details = {}
        events.append({
            "id": row["id"],
            "actor_account_id": row["actor_account_id"],
            "actor_email": row["actor_email"],
            "action": row["action"],
            "target_type": row["target_type"],
            "target_id": row["target_id"],
            "details": details,
            "created_at": row["created_at"],
        })
    return {"items": events, "total": int((count or {}).get("total") or 0),
            "limit": limit, "offset": offset}
