"""LLM answering through any OpenAI-compatible chat API.

The default is OpenAI (``https://api.openai.com/v1``), but any provider
that speaks the ``/chat/completions`` protocol works — set
``OPENAI_BASE_URL`` (e.g. Groq, OpenRouter, a local server) and
``OPENAI_MODEL``. No provider SDK is required; this is plain HTTP.

The system prompt is built from the business description plus the FAQ
entries, so the model answers in the business's voice and stays close to
the known facts. Keep ``temperature`` low: customer support should be
accurate, not creative.
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

logger = logging.getLogger(__name__)

SYSTEM_PROMPT_TEMPLATE = """You are the customer-support assistant for {business_name}.
{business_description}

Answer the customer's question helpfully and briefly (2-4 sentences).
Use the FAQ facts below when they apply; do not invent prices, dates,
availability, or policies that are not in them. If you do not know the
answer, say so and suggest typing 'agent' to reach a human. Match the
customer's language (English, Bangla, or Banglish).

FAQ:
{faq_text}
"""


def build_system_prompt(
    business_name: str, business_description: str, faq_entries: list[dict]
) -> str:
    faq_text = "\n".join(
        f"- Q: {e.get('question', '')}\n  A: {e.get('answer', '')}"
        for e in faq_entries
    ) or "(no FAQ entries yet)"
    return SYSTEM_PROMPT_TEMPLATE.format(
        business_name=business_name,
        business_description=business_description,
        faq_text=faq_text,
    )


class LLMClient:
    """Thin async client for an OpenAI-compatible ``/chat/completions`` API."""

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.openai.com/v1",
        model: str = "gpt-4o-mini",
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self._client = http_client  # created lazily; never at import time
        self._owns_client = http_client is None

    def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=60.0)
        return self._client

    async def close(self) -> None:
        if self._owns_client and self._client is not None:
            await self._client.aclose()

    async def answer(
        self,
        system_prompt: str,
        history: list[dict[str, str]],
        user_text: str,
    ) -> str | None:
        """Return the assistant's reply, or None on any failure."""
        if not self.api_key:
            return None
        messages: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
        messages.extend(history[-10:])
        messages.append({"role": "user", "content": user_text})
        try:
            resp = await self._http().post(
                f"{self.base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": self.model,
                    "messages": messages,
                    "temperature": 0.3,
                    "max_tokens": 500,
                },
            )
            resp.raise_for_status()
            data = resp.json()
            choices = data.get("choices") or []
            if not choices:
                return None
            content = (choices[0].get("message") or {}).get("content", "")
            return content.strip() or None
        except Exception:  # noqa: BLE001 - LLM failures fall back to FAQ/ canned reply
            logger.warning("LLM request failed", exc_info=True)
            return None
