"""SMTP email delivery. Configure credentials only as environment secrets."""
import os
import smtplib
from email.message import EmailMessage


def send_verification_email(recipient: str, token: str) -> None:
    host = os.getenv("SMTP_HOST")
    username = os.getenv("SMTP_USERNAME")
    password = os.getenv("SMTP_PASSWORD")
    sender = os.getenv("SMTP_FROM")
    if not all((host, username, password, sender)):
        raise RuntimeError("Email delivery is not configured")
    port = int(os.getenv("SMTP_PORT", "587"))
    message = EmailMessage()
    message["Subject"] = "Verify your SPEEDY LIVE account"
    message["From"] = sender
    message["To"] = recipient
    base = os.getenv("SPEEDY_CUSTOMER_URL", "").rstrip("/")
    if not base.startswith("https://"):
        raise RuntimeError("SPEEDY_CUSTOMER_URL must be an HTTPS URL")
    message.set_content(
        "Welcome to SPEEDY LIVE.\n\n"
        f"Verify your email using this one-time code: {token}\n"
        "The code expires in 30 minutes. If you did not create this account, ignore this email."
    )
    with smtplib.SMTP(host, port, timeout=15) as smtp:
        smtp.starttls()
        smtp.login(username, password)
        smtp.send_message(message)
