"""Tests for human handoff logic (app/handoff.py + app/memory.py)."""

import json
import tempfile
from pathlib import Path

from app.handoff import (
    HANDOFF_REPLY,
    RESUME_REPLY,
    is_handoff_request,
    is_resume_request,
    log_handoff,
)
from app.memory import ConversationMemory


def test_handoff_keywords_english():
    assert is_handoff_request("I want to talk to a human")
    assert is_handoff_request("connect me to an agent please")
    assert is_handoff_request("real person please")


def test_handoff_keywords_bangla():
    assert is_handoff_request("মানুষের সাথে কথা বলতে চাই")
    assert is_handoff_request("এজেন্ট দরকার")


def test_normal_question_is_not_handoff():
    assert not is_handoff_request("What is the price?")
    assert not is_handoff_request("ডেলিভারি কতদিন লাগবে?")


def test_resume_keywords():
    assert is_resume_request("resume")
    assert is_resume_request("আবার শুরু করো")
    assert not is_resume_request("hello")


def test_pause_and_resume_state():
    with tempfile.TemporaryDirectory() as tmp:
        memory = ConversationMemory(Path(tmp) / "conversations.json")
        wa_id = "8801000000001"
        assert memory.is_paused(wa_id) is False
        memory.set_paused(wa_id, True)
        assert memory.is_paused(wa_id) is True
        # Pause survives reload from the JSON file.
        memory2 = ConversationMemory(Path(tmp) / "conversations.json")
        assert memory2.is_paused(wa_id) is True
        memory2.set_paused(wa_id, False)
        assert memory2.is_paused(wa_id) is False


def test_handoff_log_appends_jsonl():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "handoffs.jsonl"
        log_handoff(path, "8801000000001", "Test User", "I need a human")
        lines = path.read_text(encoding="utf-8").strip().splitlines()
        assert len(lines) == 1
        record = json.loads(lines[0])
        assert record["wa_id"] == "8801000000001"
        assert record["status"] == "waiting_for_human"
        assert "human" in record["last_message"]


def test_replies_are_non_empty():
    assert HANDOFF_REPLY
    assert RESUME_REPLY
