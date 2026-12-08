"""Human handoff: pause auto-replies when a customer asks for a person.

When a message contains a handoff keyword, the agent stops replying to
that chat, records the handoff (JSONL log for the team to follow up), and
sends one acknowledgement. The customer can resume the bot with a resume
keyword, or a team member can resume it through ``POST /admin/resume``.

Keywords cover English and Bangla, since this agent is built for
Bangladeshi businesses serving both.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

HANDOFF_KEYWORDS = (
    "agent",
    "human",
    "representative",
    "real person",
    "live agent",
    "customer care",
    "customer service",
    "support team",
    "talk to someone",
    "speak to someone",
    "মানুষ",
    "এজেন্ট",
    "কাস্টমার কেয়ার",
    "মানুষের সাথে",
)

RESUME_KEYWORDS = (
    "resume",
    "continue bot",
    "bot resume",
    "start bot",
    "আবার শুরু",
    "বট চালু",
)

HANDOFF_REPLY = (
    "Understood — I've paused automatic replies and flagged this chat for "
    "a human agent. Someone from our team will reply here shortly. "
    "To resume the automatic assistant later, just type 'resume'."
)

RESUME_REPLY = (
    "Welcome back! Automatic replies are on again. "
    "How can I help you today?"
)


def _contains(text: str, keywords: tuple[str, ...]) -> bool:
    lowered = text.lower()
    return any(kw.lower() in lowered for kw in keywords)


def is_handoff_request(text: str) -> bool:
    return _contains(text, HANDOFF_KEYWORDS)


def is_resume_request(text: str) -> bool:
    return _contains(text, RESUME_KEYWORDS)


def log_handoff(path: str | Path, wa_id: str, name: str, text: str) -> None:
    """Append one handoff record (JSONL) for the support team."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "at": datetime.now(timezone.utc).isoformat(),
        "wa_id": wa_id,
        "name": name,
        "last_message": text,
        "status": "waiting_for_human",
    }
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
