"""Tests for the per-sender rate limiter (app/rate_limit.py)."""

import time

from app.rate_limit import RateLimiter


def test_allows_up_to_limit():
    limiter = RateLimiter(max_per_minute=3)
    assert limiter.allowed("8801000000001") is True
    assert limiter.allowed("8801000000001") is True
    assert limiter.allowed("8801000000001") is True
    assert limiter.allowed("8801000000001") is False


def test_limits_are_per_sender():
    limiter = RateLimiter(max_per_minute=1)
    assert limiter.allowed("8801000000001") is True
    assert limiter.allowed("8801000000002") is True
    assert limiter.allowed("8801000000001") is False


def test_window_expires(monkeypatch):
    limiter = RateLimiter(max_per_minute=1)
    assert limiter.allowed("8801000000001") is True
    assert limiter.allowed("8801000000001") is False
    # Fake time 61 seconds later: the old hit is outside the window.
    start = time.monotonic()
    monkeypatch.setattr(time, "monotonic", lambda: start + 61)
    assert limiter.allowed("8801000000001") is True
