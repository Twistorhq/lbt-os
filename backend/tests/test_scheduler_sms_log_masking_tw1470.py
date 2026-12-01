"""TW-1470: the weekly-brief SMS helper must never log a raw phone number.

Phase 1 finding T5: services/scheduler.py logged the destination
number in plaintext on all three _send_sms paths (debug when Twilio
is unconfigured, info on success, warning on failure) — a standard 5
violation. The missed-call layer already logs with
call_service._mask_number; the scheduler now uses the same helper.

These tests pin, via caplog, that the raw number never appears in
log output on any path and the masked form does.
"""

from __future__ import annotations

import logging

import pytest

from app.config import settings
from app.services import scheduler

RAW_NUMBER = "+13035550142"
MASKED_NUMBER = "(***) ***-0142"
LOGGER_NAME = "app.services.scheduler"


class _FakeMessages:
    def __init__(self, fail: bool = False):
        self.fail = fail
        self.created: list[dict] = []

    def create(self, **kwargs):
        if self.fail:
            raise RuntimeError("twilio boom")
        self.created.append(kwargs)
        return object()


class _FakeTwilioClient:
    fail = False
    last_messages: _FakeMessages | None = None

    def __init__(self, *_args, **_kwargs):
        self.messages = _FakeMessages(fail=_FakeTwilioClient.fail)
        _FakeTwilioClient.last_messages = self.messages


@pytest.fixture
def twilio_configured(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "twilio_account_sid", "AC-test")
    monkeypatch.setattr(settings, "twilio_auth_token", "test-token")
    monkeypatch.setattr(settings, "twilio_from_number", "+13035550000")
    _FakeTwilioClient.fail = False
    _FakeTwilioClient.last_messages = None


def test_unconfigured_path_logs_masked_number_only(monkeypatch, caplog):
    monkeypatch.setattr(settings, "twilio_account_sid", "")
    monkeypatch.setattr(settings, "twilio_auth_token", "")
    monkeypatch.setattr(settings, "twilio_from_number", "")
    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME):
        scheduler._send_sms(to=RAW_NUMBER, body="brief")
    assert RAW_NUMBER not in caplog.text
    assert MASKED_NUMBER in caplog.text


def test_success_path_logs_masked_number_only(monkeypatch, twilio_configured, caplog):
    import twilio.rest

    monkeypatch.setattr(twilio.rest, "Client", _FakeTwilioClient)
    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME):
        scheduler._send_sms(to=RAW_NUMBER, body="brief")
    # The SMS itself still goes to the real destination.
    assert _FakeTwilioClient.last_messages is not None
    assert _FakeTwilioClient.last_messages.created[0]["to"] == RAW_NUMBER
    assert RAW_NUMBER not in caplog.text
    assert MASKED_NUMBER in caplog.text


def test_failure_path_logs_masked_number_only(monkeypatch, twilio_configured, caplog):
    import twilio.rest

    _FakeTwilioClient.fail = True
    monkeypatch.setattr(twilio.rest, "Client", _FakeTwilioClient)
    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME):
        scheduler._send_sms(to=RAW_NUMBER, body="brief")
    assert RAW_NUMBER not in caplog.text
    assert MASKED_NUMBER in caplog.text
