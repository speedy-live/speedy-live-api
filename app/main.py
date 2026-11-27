"""SPEEDY LIVE API — staging service and account authentication foundation."""
from contextlib import asynccontextmanager
import re

from fastapi import Depends, FastAPI, HTTPException, Request, status
from pydantic import BaseModel, Field

from . import account_store
from .account_store import (
    consume_email_token, create_account, get_account_by_email,
    init_db, issue_email_token, verify_password, login_is_blocked,
    record_login_failure, clear_login_failures, revoke_token, allow_verification_resend,
)
from .email_delivery import send_verification_email
from .security import admin_account, current_account, issue_access_token, bearer, decode_access_token
from fastapi.security import HTTPAuthorizationCredentials
from .media_routes import router as media_router

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield

app = FastAPI(
    title="SPEEDY LIVE API",
    version="0.2.0",
    description="Staging API. AI inference and media workflows are not yet qualified.",
    lifespan=lifespan,
)

import os
_allowed_origins = [
    origin.strip() for origin in os.getenv("SPEEDY_ALLOWED_ORIGINS", "").split(",")
    if origin.strip()
]
if _allowed_origins:
    from fastapi.middleware.cors import CORSMiddleware
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )

app.include_router(media_router)

class RegisterInput(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=12, max_length=256)

class LoginInput(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=1, max_length=256)

class VerifyInput(BaseModel):
    token: str = Field(min_length=20, max_length=200)

def normalized_email(value: str) -> str:
    value = value.strip().lower()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
        raise HTTPException(status_code=422, detail="Enter a valid email address")
    return value

def public_account(account: dict) -> dict:
    return {
        "id": account["id"], "email": account["email"],
        "role": account["role"], "is_verified": bool(account["is_verified"]),
    }

@app.get("/health", tags=["service"])
def health() -> dict[str, str]:
    return {"status": "ok", "service": "speedy-live-api"}

@app.get("/ready", tags=["service"])
def readiness() -> dict[str, object]:
    return {
        "status": "not_ready_for_customer_workloads",
        "api": "account_auth_staging",
        "animation_engine": {"available": False, "qualified": False,
            "message": "No production animation model or inference adapter is installed."},
        "customer_authentication": "staging_only",
        "private_media": "staging_local_filesystem_only",
        "live_calling": "not_implemented",
        "recording": "not_implemented",
    }

@app.post("/auth/register", status_code=status.HTTP_202_ACCEPTED, tags=["authentication"])
def register(data: RegisterInput):
    email = normalized_email(data.email)
    if get_account_by_email(email):
        # Avoid disclosing whether an account is registered.
        return {"message": "If registration can proceed, a verification email will be sent."}
    try:
        account = create_account(email, data.password, role="customer")
        token = issue_email_token(account["id"])
        send_verification_email(email, token)
    except RuntimeError as exc:
        # SMTP must be configured before this endpoint is enabled publicly.
        raise HTTPException(status_code=503, detail="Email verification is temporarily unavailable") from exc
    except Exception as exc:
        # Do not leak database/provider details to callers.
        raise HTTPException(status_code=503, detail="Registration could not be completed") from exc
    return {"message": "Check your email for a verification code."}

@app.post("/auth/verify-email", tags=["authentication"])
def verify_email(data: VerifyInput):
    if not consume_email_token(data.token):
        raise HTTPException(status_code=400, detail="Verification code is invalid or expired")
    return {"message": "Email verified. You can now sign in."}

@app.post("/auth/resend-verification", tags=["authentication"])
def resend_verification(data: LoginInput, request: Request):
    email = normalized_email(data.email)
    client_ip = request.client.host if request.client else "unknown"
    if login_is_blocked(email, client_ip):
        return {"message": "If the account needs verification, a new email will be sent."}

    account = get_account_by_email(email)
    if not account or not account["is_active"] or not verify_password(account, data.password):
        record_login_failure(email, client_ip)
        return {"message": "If the account needs verification, a new email will be sent."}

    clear_login_failures(email, client_ip)
    if account["role"] == "customer" and not account["is_verified"] and allow_verification_resend(account["id"]):
        token = issue_email_token(account["id"])
        try:
            send_verification_email(email, token)
        except Exception:
            raise HTTPException(status_code=503, detail="Email delivery is temporarily unavailable")
    return {"message": "If the account needs verification, a new email will be sent."}

@app.post("/auth/login", tags=["authentication"])
def login(data: LoginInput, request: Request):
    email = normalized_email(data.email)
    client_ip = request.client.host if request.client else "unknown"
    if login_is_blocked(email, client_ip):
        raise HTTPException(status_code=429, detail="Too many failed attempts. Try again in 15 minutes.")
    account = get_account_by_email(email)
    if not account or not account["is_active"] or not verify_password(account, data.password):
        record_login_failure(email, client_ip)
        raise HTTPException(status_code=401, detail="Email or password is incorrect")
    if not account["is_verified"]:
        raise HTTPException(status_code=403, detail="Please verify your email before signing in")
    clear_login_failures(email, client_ip)
    return {"access_token": issue_access_token(account), "token_type": "bearer",
            "account": public_account(account)}

@app.post("/auth/logout", tags=["authentication"])
def logout(credentials: HTTPAuthorizationCredentials = Depends(bearer)):
    if credentials is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    claims = decode_access_token(credentials.credentials)
    revoke_token(claims["jti"], int(claims["exp"]))
    return {"message": "Signed out successfully."}


@app.get("/auth/me", tags=["authentication"])
def customer_me(account: dict = Depends(current_account)):
    if account["role"] != "customer":
        raise HTTPException(status_code=403, detail="Customer account required")
    return public_account(account)

@app.get("/admin/auth/me", tags=["admin"])
def admin_me(account: dict = Depends(admin_account)):
    return public_account(account)
