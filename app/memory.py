"""Per-customer conversation memory.

Short, in-memory history (last N turns) per WhatsApp id, persisted to a
local JSON file so a restart does not forget who is mid-conversation.
Only message text and names are stored — never media, never tokens.
The file is excluded from git (see .gitignore).
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any


class ConversationMemory:
    """Thread-safe per-customer memory with JSON persistence."""

    def __init__(self, path: str | Path, max_turns: int = 10) -> None:
        self.path = Path(path)
        self.max_turns = max_turns
        self._lock = threading.Lock()
        self._data: dict[str, dict[str, Any]] = {}
        self._load()

    def _load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                self._data = raw
        except (FileNotFoundError, json.JSONDecodeError):
            self._data = {}

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(self._data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        tmp.replace(self.path)

    def _customer(self, wa_id: str) -> dict[str, Any]:
        return self._data.setdefault(
            wa_id,
            {"name": "", "history": [], "paused": False, "seen": False},
        )

    def is_new(self, wa_id: str) -> bool:
        with self._lock:
            return not self._customer(wa_id).get("seen", False)

    def mark_seen(self, wa_id: str, name: str = "") -> None:
        with self._lock:
            cust = self._customer(wa_id)
            cust["seen"] = True
            if name:
                cust["name"] = name
            self._save()

    def history(self, wa_id: str) -> list[dict[str, str]]:
        with self._lock:
            return list(self._customer(wa_id).get("history", []))

    def add_turn(self, wa_id: str, role: str, text: str) -> None:
        with self._lock:
            cust = self._customer(wa_id)
            history = cust.setdefault("history", [])
            history.append({"role": role, "content": text})
            del history[: max(0, len(history) - self.max_turns * 2)]
            self._save()

    def is_paused(self, wa_id: str) -> bool:
        with self._lock:
            return bool(self._customer(wa_id).get("paused", False))

    def set_paused(self, wa_id: str, paused: bool) -> None:
        with self._lock:
            self._customer(wa_id)["paused"] = paused
            self._save()
