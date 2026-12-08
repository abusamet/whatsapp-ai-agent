"""FastAPI app: WhatsApp webhook + admin endpoints.

Routes
------
- ``GET /`` — health check.
- ``GET /webhook`` — Meta's verification handshake: Meta sends
  ``hub.mode=subscribe``, ``hub.verify_token`` and ``hub.challenge``;
  we echo ``hub.challenge`` with HTTP 200 only when the token matches,
  otherwise 403.
- ``POST /webhook`` — incoming WhatsApp events. Verifies the
  ``X-Hub-Signature-256`` header when ``WHATSAPP_APP_SECRET`` is set,
  parses the envelope, and queues each message for handling in the
  background. Always answers 200 quickly (Meta retries for up to 7 days
  otherwise).
- ``POST /webhook/twilio`` — Twilio inbound messages (form-encoded),
  only when ``CHANNEL=twilio``.
- ``POST /admin/resume`` — resume a paused chat (header ``X-Admin-Token``).
- ``GET /admin/handoffs`` — list recent handoff records (same auth).

Run with: ``uvicorn app.main:app --host 0.0.0.0 --port 8000``
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from fastapi import BackgroundTasks, FastAPI, Form, Header, Request, Response
from fastapi.responses import JSONResponse, PlainTextResponse

from .agent import Agent
from .config import settings
from .llm import LLMClient
from .twilio_client import TwilioClient
from .voice import VoiceClient
from .whatsapp import WhatsAppClient, parse_webhook, verify_signature

logging.basicConfig(level=settings.log_level)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="whatsapp-ai-agent",
    description=(
        "Open-source WhatsApp AI customer-support agent. "
        "Answers customers automatically (text + voice notes) using a FAQ "
        "knowledge base, an optional LLM, and ElevenLabs voice."
    ),
    version="0.1.0",
)

_whatsapp = WhatsAppClient(
    token=settings.whatsapp_token,
    phone_number_id=settings.whatsapp_phone_number_id,
    api_base=settings.whatsapp_api_base,
    api_version=settings.whatsapp_api_version,
)
_voice = (
    VoiceClient(
        api_key=settings.elevenlabs_api_key,
        voice_id=settings.elevenlabs_voice_id,
        tts_model=settings.elevenlabs_tts_model,
        stt_model=settings.elevenlabs_stt_model,
    )
    if settings.elevenlabs_api_key
    else None
)
_llm = (
    LLMClient(
        api_key=settings.openai_api_key,
        base_url=settings.openai_base_url,
        model=settings.openai_model,
    )
    if settings.openai_api_key
    else None
)
_twilio = (
    TwilioClient(
        account_sid=settings.twilio_account_sid,
        auth_token=settings.twilio_auth_token,
        whatsapp_from=settings.twilio_whatsapp_from,
    )
    if settings.channel == "twilio"
    else None
)

agent = Agent(settings, _whatsapp, voice=_voice, llm=_llm)


@app.get("/")
async def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "service": "whatsapp-ai-agent",
        "channel": settings.channel,
        "business": settings.business_name,
        "faq_entries": len(agent.faq_entries),
        "voice_enabled": _voice is not None,
        "llm_enabled": _llm is not None,
    }


@app.get("/webhook")
async def verify_webhook(request: Request) -> Response:
    """Meta verification handshake (GET).

    Meta sends ``hub.mode=subscribe``, ``hub.verify_token`` and
    ``hub.challenge`` as query parameters. We echo ``hub.challenge`` with
    HTTP 200 only when the token matches, otherwise 403.
    (FastAPI cannot name a parameter ``hub.mode``, so the query is read raw.)
    """
    params = dict(request.query_params)
    mode = params.get("hub.mode")
    token = params.get("hub.verify_token")
    challenge = params.get("hub.challenge")
    if mode == "subscribe" and token == settings.verify_token and challenge:
        logger.info("webhook verified")
        return PlainTextResponse(challenge, status_code=200)
    logger.warning("webhook verification failed (mode=%r)", mode)
    return PlainTextResponse("Forbidden", status_code=403)


@app.post("/webhook")
async def receive_webhook(
    request: Request,
    background: BackgroundTasks,
    x_hub_signature_256: str | None = Header(default=None),
) -> Response:
    """Incoming WhatsApp events (POST)."""
    raw_body = await request.body()
    if settings.whatsapp_app_secret:
        if not verify_signature(
            raw_body, x_hub_signature_256, settings.whatsapp_app_secret
        ):
            logger.warning("webhook signature mismatch; rejecting")
            return PlainTextResponse("Forbidden", status_code=403)
    elif x_hub_signature_256 is None:
        logger.warning(
            "WHATSAPP_APP_SECRET is not set — webhook signatures are NOT verified. "
            "Set it in production."
        )
    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return PlainTextResponse("Bad Request", status_code=400)

    for message in parse_webhook(payload):
        background.add_task(agent.handle_incoming, message)
        # Mark as read in the background too, so the customer sees blue ticks.
        if message.get("id"):
            background.add_task(_whatsapp.mark_read, message["id"])
    return PlainTextResponse("OK", status_code=200)


@app.post("/webhook/twilio")
async def receive_twilio_webhook(
    background: BackgroundTasks,
    From: str = Form(default=""),  # noqa: N803 - Twilio's field name
    Body: str = Form(default=""),  # noqa: N803 - Twilio's field name
    ProfileName: str = Form(default=""),  # noqa: N803
    MediaUrl0: str = Form(default=""),  # noqa: N803
    MediaContentType0: str = Form(default=""),  # noqa: N803
) -> Response:
    """Twilio inbound messages (form-encoded). Only used with CHANNEL=twilio."""
    if settings.channel != "twilio":
        return PlainTextResponse("Twilio channel not enabled", status_code=404)
    sender = From.removeprefix("whatsapp:")
    if not sender:
        return PlainTextResponse("Bad Request", status_code=400)
    message: dict[str, Any] = {
        "from": sender,
        "id": "",
        "timestamp": "",
        "type": "text",
        "text": Body,
        "profile_name": ProfileName,
    }
    if MediaUrl0 and MediaContentType0.startswith("audio"):
        # Twilio hosts the media; download it via the URL it gave us.
        message["type"] = "audio"
        message["audio_url"] = MediaUrl0
    background.add_task(agent.handle_incoming, message)
    return PlainTextResponse("OK", status_code=200)


def _admin_ok(admin_token: str | None) -> bool:
    return bool(settings.admin_token) and admin_token == settings.admin_token


@app.post("/admin/resume")
async def admin_resume(
    request: Request, x_admin_token: str | None = Header(default=None)
) -> Response:
    """Resume auto-replies for a paused chat: ``{"wa_id": "+880..."}``."""
    if not _admin_ok(x_admin_token):
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    body = await request.json()
    wa_id = str(body.get("wa_id", "")).strip()
    if not wa_id:
        return JSONResponse({"error": "wa_id required"}, status_code=400)
    agent.memory.set_paused(wa_id, False)
    return JSONResponse({"wa_id": wa_id, "paused": False})


@app.get("/admin/handoffs")
async def admin_handoffs(
    x_admin_token: str | None = Header(default=None),
) -> Response:
    """List handoff records waiting for a human."""
    if not _admin_ok(x_admin_token):
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    path = Path(settings.handoffs_file)
    records = []
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return JSONResponse({"handoffs": records[-50:]})
