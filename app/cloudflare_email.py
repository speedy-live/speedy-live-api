"""Provider-neutral HTTP transactional email adapter for Python Workers."""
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
    async with httpx.AsyncClient(timeout=12.0) as client:
        response = await client.post(
            str(endpoint),
            json=message,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        )
        response.raise_for_status()
