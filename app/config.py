"""Environment-backed configuration. Secrets are never stored in source control."""
import os
from pathlib import Path


def required_secret() -> str:
    value = os.getenv("SPEEDY_JWT_SECRET", "")
    if len(value) < 32:
        raise RuntimeError("SPEEDY_JWT_SECRET must be set to at least 32 characters")
    return value


DATABASE_PATH = os.getenv("SPEEDY_DATABASE_PATH", "speedy_live.sqlite3")
TOKEN_ISSUER = "speedy-live-api"
ACCESS_TOKEN_MINUTES = 30
EMAIL_TOKEN_MINUTES = 30
PASSWORD_ITERATIONS = 310_000

PRIVATE_MEDIA_DIR = os.getenv("SPEEDY_PRIVATE_MEDIA_DIR", "/var/lib/speedy-live/private-media")
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_IMAGE_PIXELS = 40_000_000
