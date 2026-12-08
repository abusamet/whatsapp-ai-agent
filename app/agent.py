"""Message orchestration: turn one incoming WhatsApp message into a reply.

Pipeline for every incoming message:

1. De-duplicate by WhatsApp message id (Meta retries webhooks for up to
   7 days, so the same message can arrive twice).
2. Rate-limit per sender.
3. Resume / handoff keywords first — a paused chat stays paused until
   the customer types a resume word or a team member resumes it.
4. Voice notes: download audio -> ElevenLabs Scribe -> text.
5. Business hours: outside hours, send the closed message (once per
   chat per day is enough — the memory flag keeps it simple).
6. First message from a new customer: greeting + answer.
7. Answer: FAQ match first (works without any LLM key); then the LLM
   with FAQ context; then a polite "I don't know" fallback.
8. Reply as text; if the customer sent a voice note and voice replies
   are enabled, also send the reply as a voice note (ElevenLabs TTS,
   converted to OGG/Opus with ffmpeg when available).

The agent never sends a message the customer did not trigger, and never
messages outside the 24-hour customer-service window — WhatsApp rejects
those anyway (see docs/API_REFERENCE.md).
"""

from __future__ import annotations

import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from . import faq as faq_mod
from . import handoff as handoff_mod
from .config import Settings
from .faq import load_faq, match_faq
from .llm import LLMClient, build_system_prompt
from .memory import ConversationMemory
from .rate_limit import RateLimiter
from .voice import VoiceClient, mp3_to_ogg_opus
from .whatsapp import WhatsAppClient

logger = logging.getLogger(__name__)

FALLBACK_REPLY = (
    "Sorry, I don't have an answer for that yet. "
    "Type 'agent' and a human from our team will help you."
)

RATE_LIMIT_REPLY = (
    "You're sending messages very quickly — please wait a moment and "
    "try again."
)

UNSUPPORTED_REPLY = (
    "Thanks for your message! I can read text messages and voice notes. "
    "Could you send your question as text or a voice note?"
)


def _parse_hhmm(value: str) -> tuple[int, int]:
    try:
        hour, minute = value.split(":")
        return int(hour), int(minute)
    except ValueError:
        return 0, 0


class Agent:
    """Stateless-ish orchestrator; state lives in ConversationMemory."""

    def __init__(
        self,
        settings: Settings,
        whatsapp: WhatsAppClient,
        voice: VoiceClient | None = None,
        llm: LLMClient | None = None,
        memory: ConversationMemory | None = None,
        rate_limiter: RateLimiter | None = None,
    ) -> None:
        self.settings = settings
        self.whatsapp = whatsapp
        self.voice = voice
        self.llm = llm
        self.memory = memory or ConversationMemory(
            settings.memory_file, settings.max_history_turns
        )
        self.rate_limiter = rate_limiter or RateLimiter(
            settings.rate_limit_per_minute
        )
        self.faq_entries = load_faq(f"{settings.data_dir}/faq.json")
        self._seen_ids: set[str] = set()

    # -- business hours -------------------------------------------------
    def _within_business_hours(self, now: datetime | None = None) -> bool:
        if not self.settings.business_hours_enabled:
            return True
        try:
            tz = ZoneInfo(self.settings.business_timezone)
        except Exception:  # noqa: BLE001 - bad timezone config means "always open"
            logger.warning("bad BUSINESS_TIMEZONE %r", self.settings.business_timezone)
            return True
        now = (now or datetime.now(tz)).astimezone(tz)
        days = {
            d.strip().lower()
            for d in self.settings.business_days.split(",")
            if d.strip()
        }
        if now.strftime("%a").lower() not in days:
            return False
        start_h, start_m = _parse_hhmm(self.settings.business_hours_start)
        end_h, end_m = _parse_hhmm(self.settings.business_hours_end)
        minutes = now.hour * 60 + now.minute
        return start_h * 60 + start_m <= minutes < end_h * 60 + end_m

    # -- answering ------------------------------------------------------
    async def _answer(self, wa_id: str, text: str) -> str:
        entry, score = match_faq(
            text, self.faq_entries, self.settings.faq_match_threshold
        )
        if entry is not None:
            logger.info("FAQ match for %s: %s (%.2f)", wa_id, entry.get("id"), score)
            return str(entry["answer"])
        if self.llm is not None:
            system = build_system_prompt(
                self.settings.business_name,
                self.settings.business_description,
                self.faq_entries,
            )
            reply = await self.llm.answer(
                system, self.memory.history(wa_id), text
            )
            if reply:
                return reply
        return FALLBACK_REPLY

    # -- sending --------------------------------------------------------
    async def _send_reply(
        self, wa_id: str, text: str, as_voice: bool = False
    ) -> None:
        await self.whatsapp.send_text(wa_id, text)
        if not as_voice or not self.settings.reply_voice or self.voice is None:
            return
        mp3 = await self.voice.synthesize(text)
        if not mp3:
            return
        ogg = mp3_to_ogg_opus(mp3)
        if ogg is not None:
            media_id = await self.whatsapp.upload_media(
                ogg, "audio/ogg; codecs=opus", "reply.ogg"
            )
            await self.whatsapp.send_audio(wa_id, media_id)
        else:
            # No ffmpeg: send the MP3 as a regular audio attachment.
            media_id = await self.whatsapp.upload_media(
                mp3, "audio/mpeg", "reply.mp3"
            )
            await self.whatsapp.send_audio(wa_id, media_id)

    # -- main entry -----------------------------------------------------
    async def handle_incoming(self, message: dict) -> None:
        """Handle one normalised message (see whatsapp.parse_webhook)."""
        wa_id = message.get("from", "")
        msg_id = message.get("id", "")
        if not wa_id:
            return
        if msg_id:
            if msg_id in self._seen_ids:
                logger.info("duplicate webhook delivery ignored: %s", msg_id)
                return
            self._seen_ids.add(msg_id)

        if not self.rate_limiter.allowed(wa_id):
            logger.warning("rate limit hit for %s", wa_id)
            await self.whatsapp.send_text(wa_id, RATE_LIMIT_REPLY)
            return

        name = message.get("profile_name", "")
        is_new = self.memory.is_new(wa_id)
        self.memory.mark_seen(wa_id, name)

        # Resume always wins, even in a paused chat.
        text = (message.get("text") or "").strip()
        msg_type = message.get("type", "")
        if msg_type == "audio":
            text = ""  # filled in below after transcription
        if text and handoff_mod.is_resume_request(text):
            was_paused = self.memory.is_paused(wa_id)
            self.memory.set_paused(wa_id, False)
            if was_paused:
                await self.whatsapp.send_text(wa_id, handoff_mod.RESUME_REPLY)
            return

        if self.memory.is_paused(wa_id):
            # Paused for a human — stay silent, but keep the log fresh.
            logger.info("chat %s paused for human; auto-reply skipped", wa_id)
            return

        if text and handoff_mod.is_handoff_request(text):
            self.memory.set_paused(wa_id, True)
            handoff_mod.log_handoff(
                self.settings.handoffs_file, wa_id, name, text
            )
            await self.whatsapp.send_text(wa_id, handoff_mod.HANDOFF_REPLY)
            return

        # Voice note -> transcript.
        came_as_voice = msg_type == "audio"
        if came_as_voice:
            audio_id = message.get("audio_id", "")
            audio_url = message.get("audio_url", "")
            audio_bytes: bytes | None = None
            if audio_url:
                # Twilio hosts the media at a public URL.
                import httpx

                try:
                    async with httpx.AsyncClient(timeout=60.0) as client:
                        resp = await client.get(audio_url)
                        resp.raise_for_status()
                        audio_bytes = resp.content
                except Exception:  # noqa: BLE001 - download failure -> polite reply
                    logger.warning(
                        "media download failed for %s", wa_id, exc_info=True
                    )
            elif audio_id and self.voice is not None:
                try:
                    audio_bytes = await self.whatsapp.download_media(audio_id)
                except Exception:  # noqa: BLE001 - download failure -> polite reply
                    logger.warning(
                        "media download failed for %s", wa_id, exc_info=True
                    )
            if not audio_bytes:
                await self.whatsapp.send_text(wa_id, UNSUPPORTED_REPLY)
                return
            text = await self.voice.transcribe(audio_bytes) or "" if self.voice else ""
            if not text:
                await self.whatsapp.send_text(
                    wa_id,
                    "Sorry, I couldn't hear that voice note clearly. "
                    "Could you send it again, or type your question?",
                )
                return

        if not text:
            await self.whatsapp.send_text(wa_id, UNSUPPORTED_REPLY)
            return

        if not self._within_business_hours():
            await self.whatsapp.send_text(
                wa_id, self.settings.outside_hours_text()
            )
            return

        reply = await self._answer(wa_id, text)
        if is_new:
            reply = f"{self.settings.greeting()}\n\n{reply}"
        self.memory.add_turn(wa_id, "user", text)
        self.memory.add_turn(wa_id, "assistant", reply)
        await self._send_reply(wa_id, reply, as_voice=came_as_voice)
