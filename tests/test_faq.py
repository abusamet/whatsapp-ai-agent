"""Tests for the FAQ matcher (app/faq.py)."""

from app.faq import load_faq, match_faq, tokenize

FAQ_PATH = "data/faq.json"


def test_load_faq_reads_sample_entries():
    entries = load_faq(FAQ_PATH)
    assert len(entries) == 8
    assert all(e.get("question") and e.get("answer") for e in entries)


def test_match_opening_hours():
    entries = load_faq(FAQ_PATH)
    entry, score = match_faq("What time do you open?", entries)
    assert entry is not None
    assert entry["id"] == "opening-hours"
    assert score >= 0.35


def test_match_delivery_bangla():
    entries = load_faq(FAQ_PATH)
    entry, score = match_faq("ডেলিভারি কতদিন লাগবে?", entries)
    assert entry is not None
    assert entry["id"] == "delivery"
    assert score >= 0.35


def test_match_payment_bkash():
    entries = load_faq(FAQ_PATH)
    entry, _ = match_faq("Can I pay with bKash?", entries)
    assert entry is not None
    assert entry["id"] == "payment"


def test_no_match_for_unrelated_question():
    entries = load_faq(FAQ_PATH)
    entry, score = match_faq("What is the weather on Mars?", entries)
    assert entry is None
    assert score < 0.35


def test_empty_query_matches_nothing():
    entries = load_faq(FAQ_PATH)
    entry, score = match_faq("", entries)
    assert entry is None
    assert score == 0.0


def test_tokenize_handles_bangla_and_english():
    tokens = tokenize("ডেলিভারি Delivery 123")
    assert "ডেলিভারি" in tokens
    assert "delivery" in tokens
