"""Minimal HS256 access-token implementation with strict signature and expiry checks."""
import base64
import hashlib
import hmac
import json
import time
import uuid

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .account_store import get_account, token_is_revoked
from .config import TOKEN_ISSUER, required_secret

bearer = HTTPBearer(auto_error=False)


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def issue_access_token(account: dict) -> str:
    now = int(time.time())
    header = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    payload = _b64(json.dumps({
        "sub": account["id"], "role": account["role"], "iss": TOKEN_ISSUER,
        "iat": now, "exp": now + 1800, "jti": str(uuid.uuid4()),
    }, separators=(",", ":")).encode())
    signing = f"{header}.{payload}".encode()
    signature = hmac.new(required_secret().encode(), signing, hashlib.sha256).digest()
    return f"{header}.{payload}.{_b64(signature)}"


def decode_access_token(token: str) -> dict:
    try:
        header, payload, signature = token.split(".")
        header_data = json.loads(base64.urlsafe_b64decode(header + "=" * (-len(header) % 4)))
        if header_data != {"alg": "HS256", "typ": "JWT"}:
            raise ValueError("header")
        signing = f"{header}.{payload}".encode()
        expected = hmac.new(required_secret().encode(), signing, hashlib.sha256).digest()
        actual = base64.urlsafe_b64decode(signature + "=" * (-len(signature) % 4))
        if not hmac.compare_digest(expected, actual):
            raise ValueError("signature")
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        if claims.get("iss") != TOKEN_ISSUER or int(claims.get("exp", 0)) <= int(time.time()):
            raise ValueError("claims")
        if claims.get("role") not in ("customer", "admin") or not claims.get("sub") or not claims.get("jti"):
            raise ValueError("subject")
        if token_is_revoked(claims["jti"]):
            raise ValueError("revoked")
        return claims
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Invalid or expired access token") from exc


def current_account(credentials: HTTPAuthorizationCredentials = Depends(bearer)) -> dict:
    if credentials is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    claims = decode_access_token(credentials.credentials)
    account = get_account(claims["sub"])
    # Re-check the current account state and role on every protected request.
    if not account or not account["is_active"] or not account["is_verified"]:
        raise HTTPException(status_code=401, detail="Account unavailable")
    if account["role"] != claims["role"]:
        raise HTTPException(status_code=401, detail="Account role changed")
    return account


def admin_account(account: dict = Depends(current_account)) -> dict:
    if account["role"] != "admin":
        raise HTTPException(status_code=403, detail="Administrator access required")
    return account


def customer_account(account: dict = Depends(current_account)) -> dict:
    if account["role"] != "customer":
        raise HTTPException(status_code=403, detail="Customer account required")
    return account
