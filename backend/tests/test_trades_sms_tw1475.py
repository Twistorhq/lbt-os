"""TW-1475: the Trades SMS sending path, wired behind Twilio configuration.

Founder ruling (Dec 1, 2026): the Twilio exception is approved for
Trades SMS. The path lives in services/trades_sms.py and rides the
Notify provider pattern (pinned twilio_sms adapter), so every send is
recorded per message in the ntf_messages / ntf_attempts ledger.

Pinned behavior:
  - Unconfigured (any of TWILIO_ACCOUNT_SID / TWILIO_AUTH_TOKEN /
    TWILIO_FROM_NUMBER unset): an honest not-configured result — no
    Twilio client is constructed, no ledger row pretends a send, and
    no exception escapes into unrelated flows.
  - Configured: the send goes through a (mocked) Twilio client via
    the Notify twilio_sms provider, and the delivery status is the
    ledger record: sent with the Twilio message SID, or failed with
    the attempt trail scrubbed of the destination number.
  - The scheduler's weekly-brief SMS routes through this module —
    the old direct-Twilio helper in scheduler.py is gone.
"""

from __future__ import annotations

import logging
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from app.config import settings
from app.notify import service as notify_service
from app.services import scheduler, trades_sms

RAW_NUMBER = "+13035550142"
FROM_NUMBER = "+13035550000"
ORG_ID = "org-1"


class _FakeMessages:
    def __init__(self, fail: bool = False):
        self.fail = fail
        self.created: list[dict] = []

    def create(self, **kwargs):
        if self.fail:
            # Twilio-style errors echo the destination number.
            raise RuntimeError(f"twilio boom for {kwargs.get('to')}")
        self.created.append(kwargs)
        return SimpleNamespace(sid="SM-test-123")


class _FakeTwilioClient:
    fail = False
    instances: list["_FakeTwilioClient"] = []

    def __init__(self, sid, token):
        self.sid = sid
        self.token = token
        self.messages = _FakeMessages(fail=_FakeTwilioClient.fail)
        _FakeTwilioClient.instances.append(self)


class _FakeTable:
    def __init__(self, db: "_FakeDb", name: str):
        self._db = db
        self._name = name

    def insert(self, row):
        saved = dict(row)
        saved.setdefault("id", f"{self._name}-id-1")
        self._db.inserted.setdefault(self._name, []).append(saved)
        result = MagicMock()
        result.data = [saved]
        execute = MagicMock()
        execute.execute.return_value = result
        return execute

    def select(self, *_args, **_kwargs):
        chain = MagicMock()
        chain.eq.return_value = chain
        chain.execute.return_value = MagicMock(data=[])
        return chain


class _FakeDb:
    """Records inserts per table; reads come back empty."""

    def __init__(self):
        self.inserted: dict[str, list[dict]] = {}

    def table(self, name):
        return _FakeTable(self, name)


@pytest.fixture
def twilio_configured(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "twilio_account_sid", "AC-test")
    monkeypatch.setattr(settings, "twilio_auth_token", "test-token")
    monkeypatch.setattr(settings, "twilio_from_number", FROM_NUMBER)
    _FakeTwilioClient.fail = False
    _FakeTwilioClient.instances = []
    with patch.object(
        notify_service.toll_service,
        "record_toll_event",
        return_value={"id": "toll-1"},
    ):
        yield


@pytest.fixture
def twilio_unconfigured(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "twilio_account_sid", "")
    monkeypatch.setattr(settings, "twilio_auth_token", "")
    monkeypatch.setattr(settings, "twilio_from_number", "")


def _patch_client(monkeypatch: pytest.MonkeyPatch):
    import twilio.rest

    monkeypatch.setattr(twilio.rest, "Client", _FakeTwilioClient)


# ---------------------------------------------------------------------------
# Configuration gate
# ---------------------------------------------------------------------------


def test_not_configured_is_an_honest_result_not_a_fake_send(
    monkeypatch, twilio_unconfigured
):
    import twilio.rest

    def _forbidden_client(*_args, **_kwargs):
        raise AssertionError("Twilio client must not be constructed")

    monkeypatch.setattr(twilio.rest, "Client", _forbidden_client)
    db = _FakeDb()
    result = trades_sms.send_sms(db, ORG_ID, to=RAW_NUMBER, body="brief")
    assert trades_sms.twilio_sms_configured() is False
    assert result.status == "not_configured"
    assert result.error == "twilio-not-configured"
    assert result.message_id is None
    assert result.provider_message_id is None
    # No ledger row: nothing may pretend a message was sent.
    assert db.inserted == {}


def test_partial_config_is_not_configured(monkeypatch, twilio_unconfigured):
    monkeypatch.setattr(settings, "twilio_account_sid", "AC-test")
    db = _FakeDb()
    result = trades_sms.send_sms(db, ORG_ID, to=RAW_NUMBER, body="brief")
    assert trades_sms.twilio_sms_configured() is False
    assert result.status == "not_configured"
    assert db.inserted == {}


# ---------------------------------------------------------------------------
# Configured send path (mocked Twilio client)
# ---------------------------------------------------------------------------


def test_configured_send_uses_twilio_and_records_sent(monkeypatch, twilio_configured):
    _patch_client(monkeypatch)
    db = _FakeDb()
    result = trades_sms.send_sms(db, ORG_ID, to=RAW_NUMBER, body="brief body")

    assert trades_sms.twilio_sms_configured() is True
    assert result.status == "sent"
    assert result.provider_message_id == "SM-test-123"
    assert result.provider_used == "twilio_sms"

    # The Twilio client got the configured credentials and destination.
    assert len(_FakeTwilioClient.instances) == 1
    client = _FakeTwilioClient.instances[0]
    assert (client.sid, client.token) == ("AC-test", "test-token")
    sent = client.messages.created
    assert len(sent) == 1
    assert sent[0]["to"] == RAW_NUMBER
    assert sent[0]["from_"] == FROM_NUMBER
    assert sent[0]["body"] == "brief body"

    # Delivery status recorded per message in the Notify ledger.
    messages = db.inserted["ntf_messages"]
    assert len(messages) == 1
    record = messages[0]
    assert result.message_id == record["id"]
    assert record["channel"] == "sms"
    assert record["workflow"] == "trades_sms"
    assert record["status"] == "sent"
    assert record["provider_used"] == "twilio_sms"
    assert record["recipient_hash"].startswith("sha256:")

    attempts = db.inserted["ntf_attempts"]
    assert len(attempts) == 1
    assert attempts[0]["provider"] == "twilio_sms"
    assert attempts[0]["status"] == "sent"


def test_provider_failure_records_failed_and_never_raises(
    monkeypatch, twilio_configured, caplog
):
    _FakeTwilioClient.fail = True
    _patch_client(monkeypatch)
    db = _FakeDb()
    with caplog.at_level(logging.DEBUG):
        result = trades_sms.send_sms(db, ORG_ID, to=RAW_NUMBER, body="brief")

    assert result.status == "failed"
    assert result.provider_message_id is None
    assert result.error

    messages = db.inserted["ntf_messages"]
    assert len(messages) == 1
    assert messages[0]["status"] == "failed"
    assert result.message_id == messages[0]["id"]

    attempts = db.inserted["ntf_attempts"]
    assert len(attempts) == 1
    assert attempts[0]["status"] == "failed"
    # The attempt trail is scrubbed: Twilio's error echoed the number.
    assert RAW_NUMBER not in (attempts[0]["error"] or "")
    # And no log line carries the raw number either (TW-552 / TW-1470).
    assert RAW_NUMBER not in caplog.text


# ---------------------------------------------------------------------------
# Scheduler wiring: the weekly brief rides the Trades SMS path
# ---------------------------------------------------------------------------


def test_weekly_brief_sms_routes_through_trades_sms(monkeypatch):
    calls = []

    def _spy(db, org_id, *, to, body, workflow="trades_sms"):
        calls.append(
            {"db": db, "org_id": org_id, "to": to, "body": body, "workflow": workflow}
        )
        return trades_sms.TradesSmsResult(status="not_configured")

    monkeypatch.setattr(trades_sms, "send_sms", _spy)
    db = _FakeDb()
    scheduler._weekly_brief_sms(
        db=db,
        org_id=ORG_ID,
        to=RAW_NUMBER,
        org_name="Acme HVAC",
        metrics={},
        actions=[],
    )
    assert len(calls) == 1
    assert calls[0]["org_id"] == ORG_ID
    assert calls[0]["to"] == RAW_NUMBER
    assert calls[0]["workflow"] == "weekly_brief"
    assert "Monday brief for Acme HVAC" in calls[0]["body"]


def test_scheduler_no_longer_sends_twilio_directly():
    assert not hasattr(scheduler, "_send_sms")
