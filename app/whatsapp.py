"""WhatsApp Cloud API client (Meta).

Verified against Meta's WhatsApp Business Platform documentation
(see docs/API_REFERENCE.md for sources):

- Base URL: ``https://graph.facebook.com/<API version>``
- Send a message: ``POST /{phone-number-id}/messages`` with
  ``Authorization: Bearer <access token>`` and a JSON body
  ``{"messaging_product": "whatsapp", "to": ..., "type": "text",
  "text": {"body": ...}}``. Text is capped at 4096 characters.
- Upload media: ``POST /{phone-number-id}/media`` (multipart).
- Download media: ``GET /{media-id}`` returns a temporary ``url``;
  download that URL with the same bearer token.
- Voice notes are audio messages: incoming voice notes arrive as
  ``type: "audio"`` with an ``audio.id``. To *send* a voice note, send
  ``type: "audio"`` with an OGG/Opus mono file (max 16 MB); other audio
  formats are delivered as regular audio attachments.
- Free-form messages only work inside the 24-hour customer-service
  window (24h after the customer's last message); outside it, only
  approved template messages can be sent.

Incoming webhooks are verified with the ``X-Hub-Signature-256`` header:
``sha256=<HMAC-SHA256 of the raw request body, keyed with the App Secret>``.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
from typing import Any

import httpx

logger = logging.getLogger(__name__)


def verify_signature(raw_body: bytes, signature_header: str | None, app_secret: str) -> bool:
    """Verify Meta's ``X-Hub-Signature-256`` header.

    Returns True when the header matches an HMAC-SHA256 of ``raw_body``
    keyed with ``app_secret``. When no app secret is configured, returns
    False (the caller decides whether to reject or only warn).
    """
    if not app_secret or not signature_header:
        return False
    if not signature_header.startswith("sha256="):
        return False
    expected = hmac.new(
        app_secret.encode("utf-8"), raw_body, hashlib.sha256
    ).hexdigest()
    given = signature_header[len("sha256="):]
    return hmac.compare_digest(expected, given)


def parse_webhook(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract incoming messages from a WhatsApp webhook envelope.

    Envelope: ``{"object": "whatsapp_business_account", "entry":
    [{"changes": [{"field": "messages", "value": {...}}]}]}``.
    Returns a list of normalised messages::

        {"from": wa_id, "id": wamid, "timestamp": "...", "type": "text",
         "text": "...", "profile_name": "..."}
        {"from": wa_id, "id": wamid, "timestamp": "...", "type": "audio",
         "audio_id": "...", "voice": True, "profile_name": "..."}

    Status updates (``value.statuses``) are ignored.
    """
    messages: list[dict[str, Any]] = []
    if payload.get("object") != "whatsapp_business_account":
        return messages
    for entry in payload.get("entry", []) or []:
        for change in entry.get("changes", []) or []:
            value = change.get("value", {}) or {}
            if change.get("field") != "messages":
                continue
            contacts = {
                c.get("wa_id"): c.get("profile", {}).get("name", "")
                for c in value.get("contacts", []) or []
            }
            for msg in value.get("messages", []) or []:
                sender = msg.get("from", "")
                base = {
                    "from": sender,
                    "id": msg.get("id", ""),
                    "timestamp": msg.get("timestamp", ""),
                    "type": msg.get("type", ""),
                    "profile_name": contacts.get(sender, ""),
                }
                if msg.get("type") == "text":
                    base["text"] = (msg.get("text") or {}).get("body", "")
                    messages.append(base)
                elif msg.get("type") == "audio":
                    audio = msg.get("audio") or {}
                    base["audio_id"] = audio.get("id", "")
                    base["voice"] = bool(audio.get("voice", False))
                    base["mime_type"] = audio.get("mime_type", "")
                    messages.append(base)
                else:
                    # Image, video, document, sticker, interactive, etc.
                    # Logged, not answered — the agent only handles text/audio.
                    logger.info(
                        "unsupported message type %s from %s (id %s)",
                        msg.get("type"),
                        sender,
                        msg.get("id"),
                    )
    return messages


class WhatsAppClient:
    """Minimal async client for the WhatsApp Cloud API."""

    def __init__(
        self,
        token: str,
        phone_number_id: str,
        api_base: str = "https://graph.facebook.com",
        api_version: str = "v21.0",
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.token = token
        self.phone_number_id = phone_number_id
        self.base_url = f"{api_base.rstrip('/')}/{api_version}"
        self._client = http_client  # created lazily; never at import time
        self._owns_client = http_client is None

    def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=30.0)
        return self._client

    async def close(self) -> None:
        if self._owns_client and self._client is not None:
            await self._client.aclose()

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json",
        }

    async def send_text(self, to: str, body: str) -> dict[str, Any]:
        """Send a text message. ``body`` is truncated to 4096 chars (API limit)."""
        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to,
            "type": "text",
            "text": {"body": body[:4096], "preview_url": False},
        }
        resp = await self._http().post(
            f"{self.base_url}/{self.phone_number_id}/messages",
            headers=self._headers(),
            json=payload,
        )
        resp.raise_for_status()
        return resp.json()

    async def upload_media(
        self, data: bytes, mime_type: str, filename: str = "audio.ogg"
    ) -> str:
        """Upload media bytes; returns the media id."""
        files = {"file": (filename, data, mime_type)}
        resp = await self._http().post(
            f"{self.base_url}/{self.phone_number_id}/media",
            headers={"Authorization": f"Bearer {self.token}"},
            files=files,
            data={"messaging_product": "whatsapp"},
        )
        resp.raise_for_status()
        return resp.json()["id"]

    async def send_audio(self, to: str, media_id: str) -> dict[str, Any]:
        """Send an audio message by media id.

        When the uploaded file is OGG/Opus mono, WhatsApp renders it as a
        voice note; other formats arrive as a regular audio attachment.
        """
        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to,
            "type": "audio",
            "audio": {"id": media_id},
        }
        resp = await self._http().post(
            f"{self.base_url}/{self.phone_number_id}/messages",
            headers=self._headers(),
            json=payload,
        )
        resp.raise_for_status()
        return resp.json()

    async def download_media(self, media_id: str) -> bytes:
        """Download a media object (e.g. an incoming voice note) by id."""
        meta = await self._http().get(
            f"{self.base_url}/{media_id}",
            headers={"Authorization": f"Bearer {self.token}"},
        )
        meta.raise_for_status()
        url = meta.json()["url"]
        data = await self._http().get(
            url, headers={"Authorization": f"Bearer {self.token}"}
        )
        data.raise_for_status()
        return data.content

    async def mark_read(self, message_id: str) -> None:
        """Mark an incoming message as read (blue ticks). Best-effort."""
        try:
            await self._http().post(
                f"{self.base_url}/{self.phone_number_id}/messages",
                headers=self._headers(),
                json={
                    "messaging_product": "whatsapp",
                    "status": "read",
                    "message_id": message_id,
                },
            )
        except Exception:  # noqa: BLE001 - read receipts must never break replies
            logger.debug("mark_read failed for %s", message_id, exc_info=True)
