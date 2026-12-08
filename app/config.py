"""Configuration for whatsapp-ai-agent.

Every value comes from environment variables (see ``.env.example``).
No secrets are hard-coded anywhere in this repository.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field


def _env(name: str, default: str = "") -> str:
    value = os.environ.get(name, default)
    return value.strip() if isinstance(value, str) else value


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw.strip())
    except ValueError:
        return default


@dataclass
class Settings:
    # --- WhatsApp Cloud API (Meta, primary channel) ---
    whatsapp_token: str = ""
    whatsapp_phone_number_id: str = ""
    whatsapp_app_secret: str = ""  # Meta App Secret; used to verify webhook signatures
    verify_token: str = "change-me-in-production"
    whatsapp_api_version: str = "v21.0"
    whatsapp_api_base: str = "https://graph.facebook.com"

    # --- Channel selection: "cloud" (Meta Cloud API) or "twilio" ---
    channel: str = "cloud"

    # --- Twilio (alternative channel, only used when channel=twilio) ---
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_whatsapp_from: str = ""  # e.g. whatsapp:+14155238886

    # --- ElevenLabs (voice) ---
    elevenlabs_api_key: str = ""
    elevenlabs_agent_id: str = ""  # optional: your Conversational AI agent id
    # "Rachel" — ElevenLabs' public sample voice. Replace with your own voice id.
    elevenlabs_voice_id: str = "21m00Tcm4TlvDq8ikWAM"
    elevenlabs_tts_model: str = "eleven_flash_v2_5"
    elevenlabs_stt_model: str = "scribe_v2"

    # --- LLM (OpenAI-compatible chat API; optional — FAQ answers work without it) ---
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    openai_model: str = "gpt-4o-mini"

    # --- Business ---
    business_name: str = "Sample Store"
    business_description: str = (
        "A sample online store. Replace data/faq.json and these values "
        "with your own business details."
    )
    greeting_message: str = (
        "Hello! Thanks for messaging {business_name}. "
        "Ask me about prices, delivery, payments, or opening hours — "
        "or type 'agent' to talk to a human."
    )
    business_hours_enabled: bool = True
    business_hours_start: str = "09:00"  # 24h HH:MM
    business_hours_end: str = "18:00"
    business_timezone: str = "UTC"
    # comma-separated 3-letter day names, e.g. mon,tue,wed,thu,fri,sat
    business_days: str = "mon,tue,wed,thu,fri,sat"
    outside_hours_message: str = (
        "Thanks for your message! We are currently closed "
        "(open {start}–{end}, {days}). "
        "We will reply during business hours. "
        "For anything urgent, type 'agent' and a human will follow up."
    )

    # --- Behaviour ---
    reply_voice: bool = True  # reply to voice notes with a voice note
    max_history_turns: int = 10
    rate_limit_per_minute: int = 10
    faq_match_threshold: float = 0.35
    admin_token: str = ""  # token for /admin/* endpoints; empty disables them

    # --- Storage ---
    data_dir: str = "data"
    memory_file: str = "data/conversations.json"
    handoffs_file: str = "data/handoffs.jsonl"
    log_level: str = "INFO"

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            whatsapp_token=_env("WHATSAPP_TOKEN"),
            whatsapp_phone_number_id=_env("WHATSAPP_PHONE_NUMBER_ID"),
            whatsapp_app_secret=_env("WHATSAPP_APP_SECRET"),
            verify_token=_env("VERIFY_TOKEN", "change-me-in-production"),
            whatsapp_api_version=_env("WHATSAPP_API_VERSION", "v21.0"),
            whatsapp_api_base=_env(
                "WHATSAPP_API_BASE", "https://graph.facebook.com"
            ),
            channel=_env("CHANNEL", "cloud").lower(),
            twilio_account_sid=_env("TWILIO_ACCOUNT_SID"),
            twilio_auth_token=_env("TWILIO_AUTH_TOKEN"),
            twilio_whatsapp_from=_env("TWILIO_WHATSAPP_FROM"),
            elevenlabs_api_key=_env("ELEVENLABS_API_KEY"),
            elevenlabs_agent_id=_env("ELEVENLABS_AGENT_ID"),
            elevenlabs_voice_id=_env(
                "ELEVENLABS_VOICE_ID", "21m00Tcm4TlvDq8ikWAM"
            ),
            elevenlabs_tts_model=_env(
                "ELEVENLABS_TTS_MODEL", "eleven_flash_v2_5"
            ),
            elevenlabs_stt_model=_env("ELEVENLABS_STT_MODEL", "scribe_v2"),
            openai_api_key=_env("OPENAI_API_KEY"),
            openai_base_url=_env(
                "OPENAI_BASE_URL", "https://api.openai.com/v1"
            ),
            openai_model=_env("OPENAI_MODEL", "gpt-4o-mini"),
            business_name=_env("BUSINESS_NAME", "Sample Store"),
            business_description=_env(
                "BUSINESS_DESCRIPTION",
                "A sample online store. Replace data/faq.json and these "
                "values with your own business details.",
            ),
            greeting_message=_env(
                "GREETING_MESSAGE",
                "Hello! Thanks for messaging {business_name}. "
                "Ask me about prices, delivery, payments, or opening hours — "
                "or type 'agent' to talk to a human.",
            ),
            business_hours_enabled=_env_bool("BUSINESS_HOURS_ENABLED", True),
            business_hours_start=_env("BUSINESS_HOURS_START", "09:00"),
            business_hours_end=_env("BUSINESS_HOURS_END", "18:00"),
            business_timezone=_env("BUSINESS_TIMEZONE", "UTC"),
            business_days=_env(
                "BUSINESS_DAYS", "mon,tue,wed,thu,fri,sat"
            ),
            outside_hours_message=_env(
                "OUTSIDE_HOURS_MESSAGE",
                "Thanks for your message! We are currently closed "
                "(open {start}–{end}, {days}). "
                "We will reply during business hours. "
                "For anything urgent, type 'agent' and a human will follow up.",
            ),
            reply_voice=_env_bool("REPLY_VOICE", True),
            max_history_turns=_env_int("MAX_HISTORY_TURNS", 10),
            rate_limit_per_minute=_env_int("RATE_LIMIT_PER_MINUTE", 10),
            faq_match_threshold=float(
                _env("FAQ_MATCH_THRESHOLD", "0.35") or "0.35"
            ),
            admin_token=_env("ADMIN_TOKEN"),
            data_dir=_env("DATA_DIR", "data"),
            memory_file=_env("MEMORY_FILE", "data/conversations.json"),
            handoffs_file=_env("HANDOFFS_FILE", "data/handoffs.jsonl"),
            log_level=_env("LOG_LEVEL", "INFO"),
        )

    def greeting(self) -> str:
        return self.greeting_message.format(business_name=self.business_name)

    def outside_hours_text(self) -> str:
        return self.outside_hours_message.format(
            start=self.business_hours_start,
            end=self.business_hours_end,
            days=self.business_days,
        )


def load_settings() -> Settings:
    """Load settings, reading a local ``.env`` file when present."""
    try:
        from dotenv import load_dotenv

        load_dotenv()
    except ImportError:  # python-dotenv is optional
        pass
    return Settings.from_env()


settings = load_settings()
