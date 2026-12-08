"""TW-1750: Notify provisioning — the channel directory gets
populated and the first sender gets wired, so the TW-1515
delivery worker can actually deliver a welfare alert.

TW-1515 built the drain and stopped at two honest gaps:

- the Notify-side channel directory (SOCIAL_NOTIFY_CHANNEL_
  DIRECTORY: a JSON hash -> channel file held outside the
  Social schema) had no writer anywhere, so every notice
  resolved nothing and stayed queued/channel_unresolved;
- configured_senders() was empty in every real deployment
  because no deployment config carried a sender credential.

This file pins the provisioning half:

- adding a trusted contact records hash -> normalized channel
  in the directory at the same moment (the only moment the
  plaintext channel exists), on the insert path AND on the
  already-exists path (backfill for contacts added before
  provisioning existed);
- the directory file is owner-only (0600), written atomically,
  and channel values never appear in any log record;
- provisioning is best-effort: an unwritable or unconfigured
  directory never breaks adding a contact — the notice just
  stays channel_unresolved, the honest state TW-1515 built;
- the sender registry contract: configured_senders() builds
  the Resend email sender from settings.resend_api_key and the
  Twilio SMS sender from its three settings, each only when
  its credential set is complete (the registry shape Twilio
  slots into later without rework);
- end to end through the REAL seams (default directory
  resolver, default configured_senders): a welfare alert to an
  email contact is delivered and marked sent, with only the
  vendor SDK leaf stubbed — no live credential exists for the
  Social app yet, so the final network send is the founder's
  credential step, not something a test may fake at a higher
  layer than the provider's own send().
"""

from __future__ import annotations

import json
import logging
import stat
from datetime import timedelta
from pathlib import Path

import pytest
from test_social_checkin_loop import START, _attendee, _checkin
from test_social_core_loop import FakeDb, add_member, make_event, make_group

from app.config import settings
from app.notify import providers
from app.social import channel_directory, models, notify_worker, service

EMAIL_RAW = "Cousin@Example.COM"
EMAIL_NORM = "cousin@example.com"
PHONE_RAW = "+1 (303) 555-0100"
PHONE_NORM = "13035550100"


@pytest.fixture()
def db():
    return FakeDb()


@pytest.fixture()
def member(db):
    return add_member(db, standing="regular")


@pytest.fixture()
def directory(tmp_path, monkeypatch):
    path = tmp_path / "notify" / "channels.json"
    monkeypatch.setenv(channel_directory.DIRECTORY_ENV, str(path))
    return path


def _add_contact(db, uid, channel, name="Aunt May"):
    return service.add_trusted_contact(
        db,
        uid,
        models.TrustedContactCreate(
            contact_name=name, contact_channel=channel, relationship="family"
        ),
    )


def _read_directory(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# Provisioning: the directory gets its writer
# ---------------------------------------------------------------------------


def test_add_trusted_contact_provisions_directory_entry(db, member, directory):
    _add_contact(db, member, EMAIL_RAW)
    mapping = _read_directory(directory)
    assert mapping == {service._channel_hash(EMAIL_RAW): EMAIL_NORM}


def test_add_trusted_contact_provisions_phone_normalized(db, member, directory):
    _add_contact(db, member, PHONE_RAW)
    mapping = _read_directory(directory)
    assert mapping == {service._channel_hash(PHONE_RAW): PHONE_NORM}


def test_directory_file_is_owner_only(db, member, directory):
    _add_contact(db, member, EMAIL_RAW)
    assert stat.S_IMODE(directory.stat().st_mode) == 0o600


def test_readd_backfills_directory_for_existing_contact(
    db, member, tmp_path, monkeypatch
):
    """A contact added before provisioning existed joins the
    directory when the member re-adds the same channel."""
    monkeypatch.delenv(channel_directory.DIRECTORY_ENV, raising=False)
    _add_contact(db, member, EMAIL_RAW)
    path = tmp_path / "channels.json"
    monkeypatch.setenv(channel_directory.DIRECTORY_ENV, str(path))
    _add_contact(db, member, EMAIL_RAW)
    assert _read_directory(path) == {service._channel_hash(EMAIL_RAW): EMAIL_NORM}


def test_unset_directory_env_leaves_add_unchanged(db, member, monkeypatch):
    monkeypatch.delenv(channel_directory.DIRECTORY_ENV, raising=False)
    out = _add_contact(db, member, EMAIL_RAW)
    assert out["contact_name"] == "Aunt May"
    assert channel_directory.directory_path() is None
    assert channel_directory.record_channel("x" * 64, EMAIL_NORM) is False


def test_provisioning_failure_never_breaks_add(db, member, tmp_path, monkeypatch):
    """The directory path sits under a regular file: every write
    fails. Adding the contact still succeeds — the failure mode
    is an honestly unresolved notice, never a broken add."""
    blocker = tmp_path / "blocker"
    blocker.write_text("not a directory", encoding="utf-8")
    monkeypatch.setenv(channel_directory.DIRECTORY_ENV, str(blocker / "channels.json"))
    out = _add_contact(db, member, EMAIL_RAW)
    assert out["contact_name"] == "Aunt May"
    assert service.list_trusted_contacts(db, member)


def test_channel_values_never_appear_in_logs(db, member, directory, caplog):
    with caplog.at_level(logging.DEBUG):
        _add_contact(db, member, EMAIL_RAW)
        resolver = notify_worker.directory_resolver()
        assert resolver(service._channel_hash(EMAIL_RAW)) == EMAIL_NORM
    for record in caplog.records:
        assert EMAIL_RAW not in record.getMessage()
        assert EMAIL_NORM not in record.getMessage()


def test_non_string_directory_value_fails_closed(db, member, directory):
    """A hand-edited null in the directory must resolve nothing,
    never the literal string 'None' (Rosa nit, TW-1750 gate)."""
    directory.parent.mkdir(parents=True, exist_ok=True)
    channel_hash = service._channel_hash(EMAIL_RAW)
    directory.write_text(json.dumps({channel_hash: None}), encoding="utf-8")
    assert channel_directory.load_directory() == {}
    resolver = notify_worker.directory_resolver()
    assert resolver(channel_hash) is None


def test_forget_channel_removes_entry(db, member, directory):
    _add_contact(db, member, EMAIL_RAW)
    channel_hash = service._channel_hash(EMAIL_RAW)
    assert channel_directory.forget_channel(channel_hash) is True
    assert _read_directory(directory) == {}
    assert channel_directory.load_directory().get(channel_hash) is None


def test_corrupt_directory_fails_closed(db, member, directory):
    directory.parent.mkdir(parents=True, exist_ok=True)
    directory.write_text("{not json", encoding="utf-8")
    assert channel_directory.load_directory() == {}
    resolver = notify_worker.directory_resolver()
    assert resolver(service._channel_hash(EMAIL_RAW)) is None
    # A corrupt directory is never clobbered by a provision write.
    assert channel_directory.record_channel("y" * 64, EMAIL_NORM) is False
    assert directory.read_text(encoding="utf-8") == "{not json"


# ---------------------------------------------------------------------------
# Sender registry: the Resend slot, the Twilio shape
# ---------------------------------------------------------------------------


@pytest.fixture()
def clean_sender_settings(monkeypatch):
    monkeypatch.setattr(settings, "resend_api_key", None)
    monkeypatch.setattr(settings, "twilio_account_sid", None)
    monkeypatch.setattr(settings, "twilio_auth_token", None)
    monkeypatch.setattr(settings, "twilio_from_number", None)
    return monkeypatch


def test_no_credentials_no_senders(clean_sender_settings):
    assert notify_worker.configured_senders() == {}


def test_resend_key_configures_email_sender_only(clean_sender_settings):
    clean_sender_settings.setattr(settings, "resend_api_key", "test-resend-key")
    senders = notify_worker.configured_senders()
    assert set(senders) == {"email"}


def test_twilio_settings_configure_sms_sender_only(clean_sender_settings):
    clean_sender_settings.setattr(settings, "twilio_account_sid", "AC-test")
    clean_sender_settings.setattr(settings, "twilio_auth_token", "test-token")
    clean_sender_settings.setattr(settings, "twilio_from_number", "+13035550100")
    senders = notify_worker.configured_senders()
    assert set(senders) == {"sms"}


def test_partial_twilio_settings_configure_nothing(clean_sender_settings):
    clean_sender_settings.setattr(settings, "twilio_account_sid", "AC-test")
    assert notify_worker.configured_senders() == {}


# ---------------------------------------------------------------------------
# End to end through the real seams
# ---------------------------------------------------------------------------


@pytest.fixture()
def host(db):
    return add_member(db, standing="regular")


@pytest.fixture()
def group(db, host):
    return make_group(db, host)


@pytest.fixture()
def event(db, host, group):
    return make_event(db, host, group, starts_at=START)


class _RecordingResendLeaf:
    """Stubs ONLY the vendor SDK leaf (ResendEmailProvider.send).
    configured_senders(), _provider_sender, the directory
    resolver, and the worker all run real."""

    def __init__(self):
        self.calls = []

    def send(self, *, to, subject, body, metadata):
        self.calls.append({"to": to, "subject": subject, "body": body})
        return providers.ProviderResult(ok=True, provider_message_id="msg-tw1750")


def test_welfare_email_delivers_end_to_end(
    db, host, group, event, directory, clean_sender_settings, monkeypatch
):
    member = _attendee(db, group, event)
    _checkin(db, member, event)
    _add_contact(db, member, EMAIL_RAW)
    service.respond_welfare_check(
        db,
        member,
        models.WelfareResponseIn(
            event_id=event["id"], response="need_help", help_action="none"
        ),
        now=START + timedelta(minutes=61),
    )
    clean_sender_settings.setattr(settings, "resend_api_key", "test-resend-key")
    leaf = _RecordingResendLeaf()
    monkeypatch.setattr(providers.ResendEmailProvider, "send", leaf.send)

    summary = notify_worker.run_delivery(db, now=START + timedelta(minutes=62))

    assert summary["sent"] == 1
    assert leaf.calls and leaf.calls[0]["to"] == EMAIL_NORM
    notices = [
        n
        for n in db.rows("rsn_notifications")
        if n["kind"] == "welfare_trusted_contact"
    ]
    assert [n["status"] for n in notices] == ["sent"]
    outcomes = db.rows("rsn_notification_deliveries")
    assert len(outcomes) == 1
    assert outcomes[0]["outcome"] == "sent"
    assert outcomes[0]["provider"] == "resend"
    assert outcomes[0]["provider_message_id"] == "msg-tw1750"


def test_provisioned_directory_without_key_stays_queued_no_sender(
    db, host, group, event, directory, clean_sender_settings
):
    """The TW-1750 delta, stated as a test: with the directory
    provisioned through the real add path, the channel now
    RESOLVES — the only remaining gap is the sender credential,
    recorded honestly as no_sender_configured."""
    member = _attendee(db, group, event)
    _checkin(db, member, event)
    _add_contact(db, member, EMAIL_RAW)
    service.respond_welfare_check(
        db,
        member,
        models.WelfareResponseIn(
            event_id=event["id"], response="need_help", help_action="none"
        ),
        now=START + timedelta(minutes=61),
    )

    summary = notify_worker.run_delivery(db, now=START + timedelta(minutes=62))

    assert summary["sent"] == 0
    assert summary["undelivered"] == 1
    outcomes = db.rows("rsn_notification_deliveries")
    assert len(outcomes) == 1
    assert outcomes[0]["outcome"] == "undelivered"
    assert outcomes[0]["reason"] == "no_sender_configured"
    notices = [
        n
        for n in db.rows("rsn_notifications")
        if n["kind"] == "welfare_trusted_contact"
    ]
    assert [n["status"] for n in notices] == ["queued"]
