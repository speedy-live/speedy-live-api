"""SPEEDY LIVE API — initial service shell.

This deliberately exposes only non-sensitive service health information.
No customer authentication, media upload, inference, admin routes, or
recording endpoints are claimed to be implemented yet.
"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(
    title="SPEEDY LIVE API",
    version="0.1.0",
    description="Staging API foundation. Animation engine is not yet qualified.",
)

# Restrict browser origins when deployed. Configure exact origins through
# SPEEDY_ALLOWED_ORIGINS; never use wildcard origins with credentials.
import os

_allowed_origins = [
    origin.strip()
    for origin in os.getenv("SPEEDY_ALLOWED_ORIGINS", "").split(",")
    if origin.strip()
]
if _allowed_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )


@app.get("/health", tags=["service"])
def health() -> dict[str, str]:
    """Liveness probe; confirms only that the API process responds."""
    return {"status": "ok", "service": "speedy-live-api"}


@app.get("/ready", tags=["service"])
def readiness() -> dict[str, object]:
    """Readiness probe; do not mistake this for AI engine availability."""
    return {
        "status": "not_ready_for_customer_workloads",
        "api": "starting",
        "animation_engine": {
            "available": False,
            "qualified": False,
            "message": "No production animation model or inference adapter is installed.",
        },
        "customer_authentication": "not_implemented",
        "private_media": "not_implemented",
        "live_calling": "not_implemented",
        "recording": "not_implemented",
    }
