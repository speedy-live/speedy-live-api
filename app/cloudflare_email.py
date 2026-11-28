"""Transactional email adapter for Cloudflare Workers and local FastAPI tests.

Cloudflare Workers use the platform fetch API through Python's JS FFI. The
local fallback uses httpx so the same adapter can be exercised outside Workers.
"""
import json

import httpx


async def send_verification_email(env, recipient: str, token: str) -> None:
    endpoint = getattr(env, "EMAIL_API_URL", None)
    api_key = getattr(env, "EMAIL_API_KEY", None)
    sender = getattr(env, "EMAIL_FROM", None)
    if not endpoint or not api_key or not sender:
        raise RuntimeError("Transactional email service is not configured")

    message = {
        "from": str(sender),
        "to": [recipient],
        "subject": "Verify your SPEEDY LIVE account",
        "text": (
            "Welcome to SPEEDY LIVE.\n\n"
            f"Your one-time verification code is: {token}\n"
            "It expires in 30 minutes. If you did not create this account, ignore this email."
        ),
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    try:
        # Workers do not provide ordinary outbound TCP sockets. Use the
        # platform Fetch API rather than httpx's socket-based transport.
        from js import Headers, Object, fetch
    except ImportError:
        async with httpx.AsyncClient(timeout=12.0) as client:
            response = await client.post(
                str(endpoint), json=message, headers=headers
            )
            response.raise_for_status()
        return

    worker_headers = Headers.new()
    for name, value in headers.items():
        worker_headers.set(name, value)
    options = Object.new()
    options.method = "POST"
    options.headers = worker_headers
    options.body = json.dumps(message, separators=(",", ":"))
    response = await fetch(str(endpoint), options)
    if not response.ok:
        detail = await response.text()
        raise RuntimeError(
            f"Transactional email service returned HTTP {response.status}: {detail[:300]}"
        )
