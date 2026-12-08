"""Tests for webhook signature verification (app/whatsapp.py)."""

import hashlib
import hmac

from app.whatsapp import verify_signature

APP_SECRET = "test-app-secret"
BODY = b'{"object": "whatsapp_business_account"}'


def _header(body: bytes, secret: str) -> str:
    digest = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def test_valid_signature_passes():
    assert verify_signature(BODY, _header(BODY, APP_SECRET), APP_SECRET) is True


def test_wrong_secret_fails():
    assert verify_signature(BODY, _header(BODY, "other-secret"), APP_SECRET) is False


def test_tampered_body_fails():
    assert (
        verify_signature(b'{"object": "tampered"}', _header(BODY, APP_SECRET), APP_SECRET)
        is False
    )


def test_missing_header_fails():
    assert verify_signature(BODY, None, APP_SECRET) is False


def test_missing_app_secret_fails():
    assert verify_signature(BODY, _header(BODY, APP_SECRET), "") is False


def test_malformed_header_fails():
    assert verify_signature(BODY, "not-a-sha256-header", APP_SECRET) is False
