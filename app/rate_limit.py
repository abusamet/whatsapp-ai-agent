"""Simple per-sender rate limiting (sliding window, in-memory).

Protects the webhook from a single customer (or a retry storm) flooding
the LLM / TTS providers. Defaults: 10 messages per minute per sender.
"""

from __future__ import annotations

import threading
import time
from collections import deque


class RateLimiter:
    def __init__(self, max_per_minute: int = 10) -> None:
        self.max_per_minute = max_per_minute
        self._lock = threading.Lock()
        self._hits: dict[str, deque[float]] = {}

    def allowed(self, key: str) -> bool:
        """Return True when ``key`` may send now; record the hit."""
        now = time.monotonic()
        window_start = now - 60.0
        with self._lock:
            queue = self._hits.setdefault(key, deque())
            while queue and queue[0] <= window_start:
                queue.popleft()
            if len(queue) >= self.max_per_minute:
                return False
            queue.append(now)
            return True

    def reset(self, key: str) -> None:
        with self._lock:
            self._hits.pop(key, None)
