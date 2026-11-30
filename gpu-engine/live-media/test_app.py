import time

import pytest
from fastapi.testclient import TestClient

import app as signaling


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("SPEEDY_LIVE_INTERNAL_TOKEN", "internal-secret-" + "x" * 40)
    monkeypatch.setenv("SPEEDY_LIVE_TICKET_SECRET", "ticket-secret-" + "y" * 40)
    monkeypatch.setenv("SPEEDY_LIVE_ROOM_TTL_SECONDS", "900")
    monkeypatch.setenv("SPEEDY_LIVE_MAX_ACTIVE_ROOMS", "5000")
    signaling._rooms.clear()
    return TestClient(signaling.app)


def create_room(client):
    response = client.post(
        "/internal/rooms",
        headers={"Authorization": "Bearer " + "internal-secret-" + "x" * 40},
        json={"participants": ["account_A", "account_B"]},
    )
    assert response.status_code == 200
    return response.json()


def test_health_does_not_expose_secrets(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "speedy-live-signaling",
        "media_transport": False,
    }


def test_room_creation_requires_internal_secret(client):
    response = client.post("/internal/rooms", json={"participants": ["a", "b"]})
    assert response.status_code == 401


def test_room_creation_requires_two_distinct_accounts(client):
    response = client.post(
        "/internal/rooms",
        headers={"Authorization": "Bearer " + "internal-secret-" + "x" * 40},
        json={"participants": ["same", "same"]},
    )
    assert response.status_code == 422


def test_websocket_requires_valid_participant_ticket(client):
    room = create_room(client)
    with client.websocket_connect(f"/v1/rooms/{room['room_id']}/signal") as socket:
        socket.send_json({"type": "auth", "ticket": "forged"})
        with pytest.raises(Exception):
            socket.receive_json()


def test_websocket_authenticates_and_rejects_wrong_room_member(client):
    room = create_room(client)
    ticket = room["participant_tickets"]["account_A"]
    with client.websocket_connect(f"/v1/rooms/{room['room_id']}/signal") as socket:
        socket.send_json({"type": "auth", "ticket": ticket})
        assert socket.receive_json()["type"] == "ready"
        socket.send_json({"type": "offer", "to": "not-a-room-member", "payload": {"sdp": "x"}})
        with pytest.raises(Exception):
            socket.receive_json()


def test_room_ticket_cannot_be_reused_for_another_room(client):
    first = create_room(client)
    second = create_room(client)
    ticket = first["participant_tickets"]["account_A"]
    with client.websocket_connect(f"/v1/rooms/{second['room_id']}/signal") as socket:
        socket.send_json({"type": "auth", "ticket": ticket})
        with pytest.raises(Exception):
            socket.receive_json()


def test_participant_ticket_is_single_use(client):
    room = create_room(client)
    ticket = room["participant_tickets"]["account_A"]
    with client.websocket_connect(f"/v1/rooms/{room['room_id']}/signal") as socket:
        socket.send_json({"type": "auth", "ticket": ticket})
        assert socket.receive_json()["type"] == "ready"
    with client.websocket_connect(f"/v1/rooms/{room['room_id']}/signal") as socket:
        socket.send_json({"type": "auth", "ticket": ticket})
        with pytest.raises(Exception):
            socket.receive_json()


def test_signaling_rejects_non_string_message_type(client):
    room = create_room(client)
    ticket = room["participant_tickets"]["account_A"]
    with client.websocket_connect(f"/v1/rooms/{room['room_id']}/signal") as socket:
        socket.send_json({"type": "auth", "ticket": ticket})
        assert socket.receive_json()["type"] == "ready"
        socket.send_json({"type": ["offer"], "to": "account_B", "payload": {"sdp": "x"}})
        with pytest.raises(Exception):
            socket.receive_json()


def test_ticket_rejects_unexpected_claims(client, monkeypatch):
    secret = signaling._secret("SPEEDY_LIVE_TICKET_SECRET")
    malformed = signaling._sign({
        "sub": "account_A", "room": "a" * 32, "exp": int(time.time()) + 60,
        "nonce": "n" * 24, "admin": True,
    }, secret)
    with pytest.raises(ValueError):
        signaling._verify(malformed, secret)


def test_expired_rooms_are_purged_before_new_room(client, monkeypatch):
    room = create_room(client)
    signaling._rooms[room["room_id"]].expires_at = int(time.time()) - 1
    next_room = create_room(client)
    assert room["room_id"] not in signaling._rooms
    assert next_room["room_id"] in signaling._rooms


def test_active_room_capacity_is_enforced(client, monkeypatch):
    monkeypatch.setenv("SPEEDY_LIVE_MAX_ACTIVE_ROOMS", "1")
    create_room(client)
    response = client.post(
        "/internal/rooms",
        headers={"Authorization": "Bearer " + "internal-secret-" + "x" * 40},
        json={"participants": ["account_C", "account_D"]},
    )
    assert response.status_code == 503


def test_invalid_room_capacity_configuration_fails_closed(client, monkeypatch):
    monkeypatch.setenv("SPEEDY_LIVE_MAX_ACTIVE_ROOMS", "0")
    response = client.post(
        "/internal/rooms",
        headers={"Authorization": "Bearer " + "internal-secret-" + "x" * 40},
        json={"participants": ["account_C", "account_D"]},
    )
    assert response.status_code == 500


def test_readiness_never_claims_production_media_readiness(client):
    response = client.get("/ready")
    assert response.status_code == 200
    body = response.json()
    assert body["ready"] is False
    assert body["room_state"] == "process_local"
    assert body["distributed_presence"] is False
    assert body["media_transport"] is False
    assert body["turn_configured"] is False
    assert body["recording"] is False
