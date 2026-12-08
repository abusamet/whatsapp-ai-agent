"""Tests for the WhatsApp webhook routes (app/main.py).

Covers the Meta verification handshake (GET /webhook) and the incoming
event endpoint (POST /webhook), including signature verification.
The agent handler is monkeypatched so no real API calls happen.
"""

import hashlib
import hmac
import json

import pytest
from fastapi.testclient import TestClient

import app.main as main_module


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setattr(main_module.settings, "verify_token", "test-verify-token")
    monkeypatch.setattr(main_module.settings, "whatsapp_app_secret", "test-secret")
    handled: list[dict] = []

    async def fake_handle(message: dict) -> None:
        handled.append(message)

    monkeypatch.setattr(main_module.agent, "handle_incoming", fake_handle)
    with TestClient(main_module.app) as test_client:
        test_client.handled = handled  # type: ignore[attr-defined]
        yield test_client


def test_verify_handshake_success(client):
    resp = client.get(
        "/webhook",
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": "test-verify-token",
            "hub.challenge": "1158201444",
        },
    )
    assert resp.status_code == 200
    assert resp.text == "1158201444"


def test_verify_handshake_wrong_token(client):
    resp = client.get(
        "/webhook",
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": "wrong-token",
            "hub.challenge": "1158201444",
        },
    )
    assert resp.status_code == 403


def test_verify_handshake_wrong_mode(client):
    resp = client.get(
        "/webhook",
        params={
            "hub.mode": "unsubscribe",
            "hub.verify_token": "test-verify-token",
            "hub.challenge": "1158201444",
        },
    )
    assert resp.status_code == 403


def _signed(body: bytes) -> dict[str, str]:
    digest = hmac.new(b"test-secret", body, hashlib.sha256).hexdigest()
    return {"X-Hub-Signature-256": f"sha256={digest}"}


def _text_payload() -> dict:
    return {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "12345",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "messaging_product": "whatsapp",
                            "metadata": {
                                "display_phone_number": "15551234567",
                                "phone_number_id": "999",
                            },
                            "contacts": [
                                {"profile": {"name": "Test User"}, "wa_id": "8801000000001"}
                            ],
                            "messages": [
                                {
                                    "from": "8801000000001",
                                    "id": "wamid.test1",
                                    "timestamp": "1796698800",
                                    "type": "text",
                                    "text": {"body": "What are your opening hours?"},
                                }
                            ],
                        },
                    }
                ],
            }
        ],
    }


def test_post_text_message_ok(client):
    body = json.dumps(_text_payload()).encode()
    resp = client.post("/webhook", content=body, headers=_signed(body))
    assert resp.status_code == 200
    assert len(client.handled) == 1
    assert client.handled[0]["from"] == "8801000000001"
    assert client.handled[0]["text"] == "What are your opening hours?"


def test_post_bad_signature_rejected(client):
    body = json.dumps(_text_payload()).encode()
    resp = client.post(
        "/webhook",
        content=body,
        headers={"X-Hub-Signature-256": "sha256=deadbeef"},
    )
    assert resp.status_code == 403
    assert len(client.handled) == 0


def test_post_status_update_ignored(client):
    payload = {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "12345",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "messaging_product": "whatsapp",
                            "statuses": [
                                {
                                    "id": "wamid.sent1",
                                    "status": "delivered",
                                    "timestamp": "1796698800",
                                    "recipient_id": "8801000000001",
                                }
                            ],
                        },
                    }
                ],
            }
        ],
    }
    body = json.dumps(payload).encode()
    resp = client.post("/webhook", content=body, headers=_signed(body))
    assert resp.status_code == 200
    assert len(client.handled) == 0


def test_health_endpoint(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"
