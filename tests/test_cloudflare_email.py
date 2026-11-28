from types import SimpleNamespace

import httpx
import pytest

from app.cloudflare_email import send_verification_email


@pytest.mark.asyncio
async def test_email_adapter_posts_verification_message_with_bearer_secret(monkeypatch):
    captured = {}

    async def handler(request):
        captured["url"] = str(request.url)
        captured["authorization"] = request.headers.get("authorization")
        captured["body"] = request.read().decode()
        return httpx.Response(202, json={"accepted": True})

    real_client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: real_client(
        transport=httpx.MockTransport(handler), **kwargs
    ))
    env = SimpleNamespace(
        EMAIL_API_URL="https://mail.example.test/send",
        EMAIL_API_KEY="test-secret-not-real",
        EMAIL_FROM="SPEEDY LIVE <verify@example.test>",
    )
    await send_verification_email(env, "person@example.test", "one-time-token")
    assert captured["url"] == "https://mail.example.test/send"
    assert captured["authorization"] == "Bearer test-secret-not-real"
    assert '"to":["person@example.test"]' in captured["body"]
    assert "one-time-token" in captured["body"]


@pytest.mark.asyncio
async def test_email_adapter_rejects_missing_configuration():
    with pytest.raises(RuntimeError):
        await send_verification_email(SimpleNamespace(), "person@example.test", "token")


@pytest.mark.asyncio
async def test_email_adapter_surfaces_provider_failure(monkeypatch):
    async def handler(request):
        return httpx.Response(503, text="temporarily unavailable")

    real_client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: real_client(
        transport=httpx.MockTransport(handler), **kwargs
    ))
    env = SimpleNamespace(
        EMAIL_API_URL="https://mail.example.test/send",
        EMAIL_API_KEY="test-secret-not-real",
        EMAIL_FROM="SPEEDY LIVE <verify@example.test>",
    )
    with pytest.raises(httpx.HTTPStatusError):
        await send_verification_email(env, "person@example.test", "token")
