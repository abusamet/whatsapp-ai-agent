"""ElevenLabs voice: speech-to-text (Scribe) and text-to-speech.

Verified against ElevenLabs' API reference (see docs/API_REFERENCE.md):

- Base URL ``https://api.elevenlabs.io``; auth header ``xi-api-key: <key>``
  on every request.
- Speech-to-text: ``POST /v1/speech-to-text`` with ``multipart/form-data``
  fields ``model_id`` (``scribe_v2``; ``scribe_v1`` was deprecated in
  Aug 2026) and ``file`` (the audio). Response JSON has ``text`` and
  ``language_code``.
- Text-to-speech: ``POST /v1/text-to-speech/{voice_id}`` with JSON
  ``{"text": ..., "model_id": ...}`` and an ``output_format`` query
  parameter (default ``mp3_44100_128``). Returns binary audio.

WhatsApp voice notes must be OGG/Opus mono (max 16 MB). ElevenLabs TTS
returns MP3 by default, so this module converts MP3 -> OGG/Opus with
``ffmpeg`` when it is installed. Without ffmpeg, replies are sent as a
regular MP3 audio attachment instead of a voice note — the caller in
``agent.py`` handles both cases.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
import tempfile
from pathlib import Path

import httpx

logger = logging.getLogger(__name__)

ELEVENLABS_BASE = "https://api.elevenlabs.io"


class VoiceClient:
    """Minimal async client for ElevenLabs Scribe + TTS."""

    def __init__(
        self,
        api_key: str,
        voice_id: str,
        tts_model: str = "eleven_flash_v2_5",
        stt_model: str = "scribe_v2",
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.api_key = api_key
        self.voice_id = voice_id
        self.tts_model = tts_model
        self.stt_model = stt_model
        self._client = http_client  # created lazily; never at import time
        self._owns_client = http_client is None

    def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=120.0)
        return self._client

    async def close(self) -> None:
        if self._owns_client and self._client is not None:
            await self._client.aclose()

    def _headers(self) -> dict[str, str]:
        return {"xi-api-key": self.api_key}

    async def transcribe(
        self, audio_bytes: bytes, filename: str = "voice.ogg"
    ) -> str | None:
        """Transcribe audio with Scribe. Returns the transcript or None."""
        if not self.api_key:
            return None
        try:
            files = {"file": (filename, audio_bytes, "audio/ogg")}
            resp = await self._http().post(
                f"{ELEVENLABS_BASE}/v1/speech-to-text",
                headers=self._headers(),
                data={"model_id": self.stt_model},
                files=files,
            )
            resp.raise_for_status()
            text = (resp.json().get("text") or "").strip()
            return text or None
        except Exception:  # noqa: BLE001 - transcription failure is handled by caller
            logger.warning("ElevenLabs transcription failed", exc_info=True)
            return None

    async def synthesize(self, text: str) -> bytes | None:
        """Synthesise speech (MP3). Returns audio bytes or None."""
        if not self.api_key or not text.strip():
            return None
        try:
            resp = await self._http().post(
                f"{ELEVENLABS_BASE}/v1/text-to-speech/{self.voice_id}",
                headers={**self._headers(), "Content-Type": "application/json"},
                params={"output_format": "mp3_44100_128"},
                json={"text": text, "model_id": self.tts_model},
            )
            resp.raise_for_status()
            return resp.content or None
        except Exception:  # noqa: BLE001 - TTS failure falls back to text-only reply
            logger.warning("ElevenLabs TTS failed", exc_info=True)
            return None


def mp3_to_ogg_opus(mp3_bytes: bytes) -> bytes | None:
    """Convert MP3 bytes to OGG/Opus mono with ffmpeg.

    Returns the OGG bytes, or None when ffmpeg is missing or fails.
    WhatsApp renders OGG/Opus audio as a voice note.
    """
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        logger.warning("ffmpeg not found; voice note will be sent as MP3 audio")
        return None
    try:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "in.mp3"
            dst = Path(tmp) / "out.ogg"
            src.write_bytes(mp3_bytes)
            result = subprocess.run(
                [
                    ffmpeg, "-y", "-v", "error",
                    "-i", str(src),
                    "-c:a", "libopus", "-ac", "1", "-b:a", "32k",
                    str(dst),
                ],
                capture_output=True,
                timeout=60,
            )
            if result.returncode != 0:
                logger.warning("ffmpeg conversion failed: %s", result.stderr.decode())
                return None
            return dst.read_bytes()
    except Exception:  # noqa: BLE001 - conversion failure falls back to MP3
        logger.warning("ffmpeg conversion failed", exc_info=True)
        return None
