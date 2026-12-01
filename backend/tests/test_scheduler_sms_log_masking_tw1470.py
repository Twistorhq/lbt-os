"""TW-1470: the weekly-brief SMS path must never log a raw phone number.

Phase 1 finding T5: services/scheduler.py logged the destination
number in plaintext on all three _send_sms paths (debug when Twilio
is unconfigured, info on success, warning on failure) — a standard 5
violation. The missed-call layer already logs with
call_service._mask_number; the scheduler now uses the same helper.

TW-1475 moved the send itself into services/trades_sms.py (the
sanctioned Trades SMS path over the Notify twilio_sms provider);
the masked-logging guarantee moved with it and is pinned here
against the new home. The assertions are unchanged: the raw number
never appears in log output on any path and the masked form does.
"""

from __future__ import annotations

import logging
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.config import settings
from app.notify import service as notify_service
from app.services import trades_sms

RAW_NUMBER = "+13035550142"
MASKED_NUMBER = "(***) ***-0142"
LOGGER_NAME = "app.services.trades_sms"


class _FakeMessages:
    def __init__(self, fail: bool = False):
        self.fail = fail
        self.created: list[dict] = []

    def create(self, **kwargs):
        if self.fail:
            # Twilio-style errors echo the destination number.
            raise RuntimeError(f"twilio boom for {kwargs.get('to')}")
        self.created.append(kwargs)
        return SimpleNamespace(sid="SM-test-1")


class _FakeTwilioClient:
    fail = False
    last_messages: _FakeMessages | None = None

    def __init__(self, *_args, **_kwargs):
        self.messages = _FakeMessages(fail=_FakeTwilioClient.fail)
        _FakeTwilioClient.last_messages = self.messages


def _fake_db():
    db = MagicMock()

    def _fake_insert(row):
        saved = dict(row)
        saved.setdefault("id", "msg-test-1")
        r = MagicMock()
        r.data = [saved]
        ex = MagicMock()
        ex.execute.return_value = r
        return ex

    tbl = db.table.return_value
    tbl.insert.side_effect = _fake_insert
    sel = MagicMock()
    sel.execute.return_value = MagicMock(data=[])
    sel.eq.return_value = sel
    tbl.select.return_value = sel
    return db


@pytest.fixture
def twilio_configured(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "twilio_account_sid", "AC-test")
    monkeypatch.setattr(settings, "twilio_auth_token", "test-token")
    monkeypatch.setattr(settings, "twilio_from_number", "+13035550000")
    _FakeTwilioClient.fail = False
    _FakeTwilioClient.last_messages = None


@pytest.fixture(autouse=True)
def _no_toll(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(
        notify_service.toll_service,
        "record_toll_event",
        lambda *a, **k: {"id": "toll-1"},
    )


def test_unconfigured_path_logs_masked_number_only(monkeypatch, caplog):
    monkeypatch.setattr(settings, "twilio_account_sid", "")
    monkeypatch.setattr(settings, "twilio_auth_token", "")
    monkeypatch.setattr(settings, "twilio_from_number", "")
    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME):
        result = trades_sms.send_sms(_fake_db(), "org-1", to=RAW_NUMBER, body="brief")
    assert result.status == "not_configured"
    assert RAW_NUMBER not in caplog.text
    assert MASKED_NUMBER in caplog.text


def test_success_path_logs_masked_number_only(monkeypatch, twilio_configured, caplog):
    import twilio.rest

    monkeypatch.setattr(twilio.rest, "Client", _FakeTwilioClient)
    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME):
        result = trades_sms.send_sms(_fake_db(), "org-1", to=RAW_NUMBER, body="brief")
    assert result.status == "sent"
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
        result = trades_sms.send_sms(_fake_db(), "org-1", to=RAW_NUMBER, body="brief")
    assert result.status == "failed"
    assert RAW_NUMBER not in caplog.text
    assert MASKED_NUMBER in caplog.text
