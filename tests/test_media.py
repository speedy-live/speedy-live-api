import io
import stat
from pathlib import Path
import pytest
from PIL import Image
from fastapi.testclient import TestClient

from app import account_store, main, security, media_storage


@pytest.fixture
def media_client(tmp_path, monkeypatch):
    monkeypatch.setattr(account_store, "DATABASE_PATH", str(tmp_path / "media.sqlite3"))
    monkeypatch.setattr(security, "required_secret", lambda: "test-secret-value-that-is-long-enough-123456")
    monkeypatch.setattr(media_storage, "PRIVATE_MEDIA_DIR", str(tmp_path / "private"))
    sent = {}
    monkeypatch.setattr(main, "send_verification_email", lambda email, token: sent.update(email=email, token=token))
    with TestClient(main.app) as client:
        client.post("/auth/register", json={"email": "media@example.com", "password": "a-very-long-password"})
        client.post("/auth/verify-email", json={"token": sent["token"]})
        login = client.post("/auth/login", json={"email": "media@example.com", "password": "a-very-long-password"})
        yield client, {"Authorization": f"Bearer {login.json()['access_token']}"}


def image_bytes():
    stream = io.BytesIO()
    Image.new("RGB", (32, 32), "blue").save(stream, format="PNG")
    return stream.getvalue()


def test_upload_requires_explicit_consent(media_client):
    client, headers = media_client
    response = client.post("/media", headers=headers, files={"file": ("portrait.png", image_bytes(), "image/png")}, data={"consent": "false"})
    assert response.status_code == 400


def test_customer_can_upload_list_read_and_delete_only_own_media(media_client):
    client, headers = media_client
    upload = client.post(
        "/media", headers=headers,
        files={"file": ("portrait.png", image_bytes(), "image/png")},
        data={"consent": "true"},
    )
    assert upload.status_code == 201
    media = upload.json()
    assert media["consent_active"] is True
    assert "storage_key" not in media
    root = Path(media_storage.PRIVATE_MEDIA_DIR)
    assert stat.S_IMODE(root.stat().st_mode) == 0o700
    stored_files = list(root.rglob("*.bin"))
    assert len(stored_files) == 1
    assert stat.S_IMODE(stored_files[0].stat().st_mode) == 0o600
    media_id = media["id"]

    listing = client.get("/media", headers=headers)
    assert listing.status_code == 200 and len(listing.json()["items"]) == 1

    content = client.get(f"/media/{media_id}/content", headers=headers)
    assert content.status_code == 200
    assert content.content == image_bytes()
    assert content.headers["content-type"] == "image/png"
    assert content.headers["cache-control"] == "private, no-store"

    deleted = client.delete(f"/media/{media_id}", headers=headers)
    assert deleted.status_code == 200
    assert client.get(f"/media/{media_id}/content", headers=headers).status_code == 404
    assert client.get("/media", headers=headers).json()["items"] == []


def test_rejects_non_image_payload(media_client):
    client, headers = media_client
    response = client.post(
        "/media", headers=headers,
        files={"file": ("bad.png", b"not an image", "image/png")},
        data={"consent": "true"},
    )
    assert response.status_code == 415


def test_customer_cannot_read_another_customers_photo(media_client, tmp_path, monkeypatch):
    client, headers = media_client
    upload = client.post(
        "/media", headers=headers,
        files={"file": ("portrait.png", image_bytes(), "image/png")},
        data={"consent": "true"},
    )
    media_id = upload.json()["id"]
    # A different valid customer token is created directly in the isolated test database.
    second = account_store.create_account("second@example.com", "another-long-password")
    with account_store.connect() as db:
        db.execute("UPDATE accounts SET is_verified=1 WHERE id=?", (second["id"],))
    login = client.post("/auth/login", json={"email": "second@example.com", "password": "another-long-password"})
    second_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    assert client.get(f"/media/{media_id}", headers=second_headers).status_code == 404
    assert client.get(f"/media/{media_id}/content", headers=second_headers).status_code == 404


def test_admin_cannot_use_customer_media_endpoints(media_client):
    client, _ = media_client
    admin = account_store.create_trusted_admin("media-admin@example.com", "admin-long-password")
    with account_store.connect() as db:
        db.execute("UPDATE accounts SET is_verified=1 WHERE id=?", (admin["id"],))
    login = client.post("/auth/login", json={
        "email": "media-admin@example.com", "password": "admin-long-password"
    })
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    assert client.get("/media", headers=headers).status_code == 403
    assert client.post(
        "/media", headers=headers,
        files={"file": ("portrait.png", image_bytes(), "image/png")},
        data={"consent": "true"},
    ).status_code == 403


def test_private_media_endpoints_require_authentication(media_client):
    client, _ = media_client
    assert client.get("/media").status_code == 401
    assert client.post(
        "/media", files={"file": ("portrait.png", image_bytes(), "image/png")},
        data={"consent": "true"},
    ).status_code == 401
