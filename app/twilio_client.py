"""Twilio WhatsApp client (alternative channel).

Use this instead of the Meta Cloud API when ``CHANNEL=twilio``.

Verified against Twilio's documentation (see docs/API_REFERENCE.md):

- Send: ``POST https://api.twilio.com/2010-04-01/Accounts/{AccountSid}/Messages.json``
  with HTTP Basic auth (Account SID as username, Auth Token as password)
  and form fields ``From=whatsapp:+<sender>``, ``To=whatsapp:+<recipient>``,
  ``Body=<text>``. ``MediaUrl`` carries media for voice notes/images.
- Incoming messages arrive at your Twilio webhook as form-encoded POSTs
  with ``From``, ``To``, ``Body`` and ``MediaUrl0`` fields.
- Twilio's WhatsApp sandbox is for testing only; production needs a
  registered WhatsApp sender and Meta-approved templates outside the
  24-hour session window.
"""

from __future__ import annotations

from typing import Any

import httpx

TWILIO_BASE = "https://api.twilio.com/2010-04-01"


class TwilioClient:
    """Minimal async client for Twilio Programmable Messaging (WhatsApp)."""

    def __init__(
        self,
        account_sid: str,
        auth_token: str,
        whatsapp_from: str,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.account_sid = account_sid
        self.auth_token = auth_token
        self.whatsapp_from = whatsapp_from  # e.g. "whatsapp:+14155238886"
        self._client = http_client  # created lazily; never at import time
        self._owns_client = http_client is None

    def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=30.0)
        return self._client

    async def close(self) -> None:
        if self._owns_client and self._client is not None:
            await self._client.aclose()

    @staticmethod
    def _to_whatsapp(number: str) -> str:
        return number if number.startswith("whatsapp:") else f"whatsapp:{number}"

    async def send_text(self, to: str, body: str) -> dict[str, Any]:
        resp = await self._http().post(
            f"{TWILIO_BASE}/Accounts/{self.account_sid}/Messages.json",
            auth=(self.account_sid, self.auth_token),
            data={
                "From": self._to_whatsapp(self.whatsapp_from),
                "To": self._to_whatsapp(to),
                "Body": body[:1600],  # Twilio SMS-style body limit for WhatsApp text
            },
        )
        resp.raise_for_status()
        return resp.json()

    async def send_media(self, to: str, media_url: str, body: str = "") -> dict[str, Any]:
        """Send a media message. Twilio fetches ``media_url`` itself, so the
        audio must be hosted at a public URL (e.g. your own file server)."""
        data = {
            "From": self._to_whatsapp(self.whatsapp_from),
            "To": self._to_whatsapp(to),
            "MediaUrl": media_url,
        }
        if body:
            data["Body"] = body
        resp = await self._http().post(
            f"{TWILIO_BASE}/Accounts/{self.account_sid}/Messages.json",
            auth=(self.account_sid, self.auth_token),
            data=data,
        )
        resp.raise_for_status()
        return resp.json()
