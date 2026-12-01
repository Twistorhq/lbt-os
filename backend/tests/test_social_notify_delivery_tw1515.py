"""TW-1515: the Notify delivery worker drains the rsn_notifications
outbox so queued welfare notices actually reach trusted contacts.

TW-1496 built the seam and stopped at honest 'queued': the
escalation enqueues ONE notice (the earliest trusted contact) and
mark_notification_sent is the only path to 'sent'. The founder
ruled Dec 1, 2026: a welfare alert notifies EVERY trusted contact
on the member's list. This worker is where that happens:

- fan-out: for each welfare case, every trusted contact of the
  alerting member gets their own notice row (idempotent per
  case + contact, so a re-run never double-notifies);
- delivery: a queued notice is sent only when the Notify side can
  resolve the stored channel HASH back to a channel (its own
  directory, never the Social schema) AND a real sender is
  configured for that channel. Otherwise the notice stays
  'queued' with the reason recorded — never marked sent;
- a send that happened is recorded through
  service.mark_notification_sent, still the ONLY writer of 'sent';
- per-contact outcomes land in rsn_notification_deliveries
  (migration_social_v5);
- sanctions: a member banned since the alert fired is terminal —
  the platform does not deliver for a removed account (notice
  marked 'failed', outcome 'skipped'/member_banned). A suspension
  or restriction does NOT block a safety delivery: the alert is
  about the member's physical safety, and those sanctions gate
  voice and reveals, not rescue.
"""

from __future__ import annotations

import re
from datetime import timedelta
from pathlib import Path

import pytest
from test_social_checkin_loop import END, START, _attendee, _checkin
from test_social_core_loop import FakeDb, add_member, make_event, make_group

from app.services import scheduler
from app.social import models, notify_worker, service

REPO_ROOT = Path(__file__).resolve().parents[2]

PHONE_A = "+1 (303) 555-0100"
PHONE_B = "+1 (303) 555-0101"
EMAIL_C = "cousin@example.com"


@pytest.fixture()
def db():
    return FakeDb()


@pytest.fixture()
def host(db):
    return add_member(db, standing="regular")


@pytest.fixture()
def group(db, host):
    return make_group(db, host)


@pytest.fixture()
def event(db, host, group):
    return make_event(db, host, group, starts_at=START)


def _checked_in(db, group, event, **kw):
    uid = _attendee(db, group, event, **kw)
    _checkin(db, uid, event)
    return uid


def _add_contact(db, uid, channel, name="Aunt May"):
    return service.add_trusted_contact(
        db,
        uid,
        models.TrustedContactCreate(
            contact_name=name, contact_channel=channel, relationship="family"
        ),
    )


def _alert(db, uid, event):
    """Fire the welfare escalation the way TW-1496 pins it."""
    return service.respond_welfare_check(
        db,
        uid,
        models.WelfareResponseIn(
            event_id=event["id"], response="need_help", help_action="none"
        ),
        now=START + timedelta(minutes=61),
    )


def _notices(db, **kw):
    rows = db.rows("rsn_notifications")
    for key, val in kw.items():
        rows = [r for r in rows if r.get(key) == val]
    return rows


def _outcomes(db):
    return db.rows("rsn_notification_deliveries")


class RecordingSender:
    """A Notify-side sender stand-in: records calls, can be told
    to fail. Returns notify_worker.DeliveryResult like the real
    provider-backed senders."""

    def __init__(self, *, ok=True, error=None):
        self.calls = []
        self._ok = ok
        self._error = error

    def __call__(self, *, channel, to, subject, body):
        self.calls.append(
            {"channel": channel, "to": to, "subject": subject, "body": body}
        )
        if self._ok:
            return notify_worker.DeliveryResult(
                ok=True,
                provider="testpipe",
                provider_message_id=f"msg-{len(self.calls)}",
            )
        return notify_worker.DeliveryResult(
            ok=False, provider="testpipe", error=self._error or "provider down"
        )


def _directory(*channels):
    """A Notify-side channel directory: hash -> raw channel, the
    only place a raw channel may live."""
    mapping = {service._channel_hash(c): c for c in channels}
    return lambda channel_hash: mapping.get(channel_hash)


# ---------------------------------------------------------------------------
# Fan-out: everyone on the list, exactly once each
# ---------------------------------------------------------------------------


class TestFanOut:
    def test_worker_fans_out_to_every_trusted_contact(self, db, group, event):
        uid = _checked_in(db, group, event)
        _add_contact(db, uid, PHONE_A, name="Aunt May")
        _add_contact(db, uid, PHONE_B, name="Uncle Ben")
        _add_contact(db, uid, EMAIL_C, name="Cousin")
        _alert(db, uid, event)
        # TW-1496 escalation enqueued only the earliest contact.
        assert len(_notices(db)) == 1

        summary = notify_worker.run_delivery(db, now=END)

        assert summary["fanned_out"] == 2
        notes = _notices(db)
        assert len(notes) == 3
        contact_ids = {n["trusted_contact_id"] for n in notes}
        assert len(contact_ids) == 3, "one notice per contact, no duplicates"
        assert {n["status"] for n in notes} == {"queued"}

    def test_fan_out_is_idempotent_across_runs(self, db, group, event):
        uid = _checked_in(db, group, event)
        _add_contact(db, uid, PHONE_A)
        _add_contact(db, uid, PHONE_B, name="Uncle Ben")
        _alert(db, uid, event)

        notify_worker.run_delivery(db, now=END)
        summary = notify_worker.run_delivery(db, now=END)

        assert summary["fanned_out"] == 0
        assert len(_notices(db)) == 2

    def test_contact_added_after_the_alert_joins_the_fan_out(self, db, group, event):
        uid = _checked_in(db, group, event)
        _add_contact(db, uid, PHONE_A)
        _alert(db, uid, event)
        _add_contact(db, uid, PHONE_B, name="Uncle Ben")

        notify_worker.run_delivery(db, now=END)

        assert len(_notices(db)) == 2


# ---------------------------------------------------------------------------
# Delivery: sent only through the hook, only when it really sent
# ---------------------------------------------------------------------------


class TestDelivery:
    def test_all_contacts_are_sent_and_recorded(self, db, group, event):
        uid = _checked_in(db, group, event)
        _add_contact(db, uid, PHONE_A, name="Aunt May")
        _add_contact(db, uid, PHONE_B, name="Uncle Ben")
        _add_contact(db, uid, EMAIL_C, name="Cousin")
        _alert(db, uid, event)

        sms = RecordingSender()
        email = RecordingSender()
        summary = notify_worker.run_delivery(
            db,
            now=END,
            resolver=_directory(PHONE_A, PHONE_B, EMAIL_C),
            senders={"sms": sms, "email": email},
        )

        assert summary["sent"] == 3
        assert len(sms.calls) == 2
        assert len(email.calls) == 1
        assert {c["to"] for c in sms.calls} == {
            "+1 (303) 555-0100",
            "+1 (303) 555-0101",
        }
        assert email.calls[0]["to"] == EMAIL_C
        for note in _notices(db):
            assert note["status"] == "sent"
            assert note["sent_at"] is not None
        outcomes = _outcomes(db)
        assert len(outcomes) == 3
        assert {o["outcome"] for o in outcomes} == {"sent"}
        assert {o["provider"] for o in outcomes} == {"testpipe"}
        assert all(o["provider_message_id"] for o in outcomes)
        # The escalation read now honestly reports 'sent'.
        esc = service.welfare_escalation(db, event["id"], uid, now=END)
        assert esc["notify_status"] == "sent"

    def test_second_run_never_double_notifies(self, db, group, event):
        uid = _checked_in(db, group, event)
        _add_contact(db, uid, PHONE_A)
        _add_contact(db, uid, PHONE_B, name="Uncle Ben")
        _alert(db, uid, event)

        sms = RecordingSender()
        kwargs = dict(resolver=_directory(PHONE_A, PHONE_B), senders={"sms": sms})
        notify_worker.run_delivery(db, now=END, **kwargs)
        summary = notify_worker.run_delivery(db, now=END, **kwargs)

        assert summary["sent"] == 0
        assert len(sms.calls) == 2, "each contact notified exactly once"
        assert len(_outcomes(db)) == 2

    def test_provider_failure_stays_queued_and_retries(self, db, group, event):
        uid = _checked_in(db, group, event)
        _add_contact(db, uid, PHONE_A)
        _alert(db, uid, event)

        failing = RecordingSender(ok=False, error="carrier rejected +13035550100")
        summary = notify_worker.run_delivery(
            db,
            now=END,
            resolver=_directory(PHONE_A),
            senders={"sms": failing},
        )
        assert summary["sent"] == 0
        assert summary["provider_failed"] == 1
        note = _notices(db)[0]
        assert note["status"] == "queued"
        assert note["sent_at"] is None
        outcome = _outcomes(db)[0]
        assert outcome["outcome"] == "provider_failed"
        # Provider error text is scrubbed before it is stored: the
        # raw channel never lands in the outcome record (TW-552).
        assert "13035550100" not in str(outcome["reason"])

        healthy = RecordingSender()
        summary = notify_worker.run_delivery(
            db,
            now=END,
            resolver=_directory(PHONE_A),
            senders={"sms": healthy},
        )
        assert summary["sent"] == 1
        assert _notices(db)[0]["status"] == "sent"


# ---------------------------------------------------------------------------
# Honest undelivered states: no directory, no sender -> still queued
# ---------------------------------------------------------------------------


class TestHonestUndelivered:
    def test_no_directory_leaves_queued_with_reason(self, db, group, event):
        uid = _checked_in(db, group, event)
        _add_contact(db, uid, PHONE_A)
        _alert(db, uid, event)

        sms = RecordingSender()
        summary = notify_worker.run_delivery(db, now=END, senders={"sms": sms})

        assert summary["sent"] == 0
        assert summary["undelivered"] == 1
        assert sms.calls == [], "nothing may be sent to an unresolved hash"
        note = _notices(db)[0]
        assert note["status"] == "queued"
        assert note["sent_at"] is None
        outcome = _outcomes(db)[0]
        assert outcome["outcome"] == "undelivered"
        assert outcome["reason"] == "channel_unresolved"

        # A repeat run with the same gap records no duplicate outcome.
        notify_worker.run_delivery(db, now=END, senders={"sms": sms})
        assert len(_outcomes(db)) == 1

    def test_no_sender_for_channel_leaves_queued_with_reason(self, db, group, event):
        uid = _checked_in(db, group, event)
        _add_contact(db, uid, EMAIL_C, name="Cousin")
        _alert(db, uid, event)

        summary = notify_worker.run_delivery(
            db, now=END, resolver=_directory(EMAIL_C), senders={}
        )

        assert summary["sent"] == 0
        assert summary["undelivered"] == 1
        note = _notices(db)[0]
        assert note["status"] == "queued"
        outcome = _outcomes(db)[0]
        assert outcome["outcome"] == "undelivered"
        assert outcome["reason"] == "no_sender_configured"


# ---------------------------------------------------------------------------
# Sanctions and removals
# ---------------------------------------------------------------------------


class TestSanctions:
    def test_banned_member_is_terminal_and_never_sent(self, db, group, event):
        uid = _checked_in(db, group, event)
        _add_contact(db, uid, PHONE_A)
        _alert(db, uid, event)
        # The ban lands after the alert fired (anchor-level ban,
        # the same enforcement get_member_context reads).
        for row in db.rows("vfy_identity_anchors"):
            if row["user_id"] == uid:
                row["is_banned"] = True

        sms = RecordingSender()
        summary = notify_worker.run_delivery(
            db,
            now=END,
            resolver=_directory(PHONE_A),
            senders={"sms": sms},
        )

        assert sms.calls == []
        assert summary["skipped"] == 1
        note = _notices(db)[0]
        assert note["status"] == "failed"
        assert note["sent_at"] is None
        outcome = _outcomes(db)[0]
        assert outcome["outcome"] == "skipped"
        assert outcome["reason"] == "member_banned"
        # Terminal: later runs leave it alone.
        summary = notify_worker.run_delivery(
            db,
            now=END,
            resolver=_directory(PHONE_A),
            senders={"sms": sms},
        )
        assert summary["skipped"] == 0
        assert len(_outcomes(db)) == 1

    def test_suspended_member_still_gets_the_safety_delivery(self, db, group, event):
        uid = _checked_in(db, group, event)
        _add_contact(db, uid, PHONE_A)
        _alert(db, uid, event)
        db.seed(
            "rsn_sanctions",
            {
                "id": "sanction-1",
                "user_id": uid,
                "level": "suspension",
                "status": "active",
                "expires_at": END + timedelta(days=1),
            },
        )

        sms = RecordingSender()
        summary = notify_worker.run_delivery(
            db,
            now=END,
            resolver=_directory(PHONE_A),
            senders={"sms": sms},
        )

        assert summary["sent"] == 1
        assert len(sms.calls) == 1

    def test_removed_contact_is_terminal(self, db, group, event):
        uid = _checked_in(db, group, event)
        contact = _add_contact(db, uid, PHONE_A)
        _alert(db, uid, event)
        db.tables["rsn_trusted_contacts"] = [
            r for r in db.rows("rsn_trusted_contacts") if r["id"] != contact["id"]
        ]

        sms = RecordingSender()
        summary = notify_worker.run_delivery(
            db,
            now=END,
            resolver=_directory(PHONE_A),
            senders={"sms": sms},
        )

        assert sms.calls == []
        assert summary["skipped"] == 1
        assert _notices(db)[0]["status"] == "failed"
        outcome = _outcomes(db)[0]
        assert outcome["outcome"] == "skipped"
        assert outcome["reason"] == "contact_removed"


# ---------------------------------------------------------------------------
# The v5 migration contract
# ---------------------------------------------------------------------------


class TestDeliveryMigrationContract:
    @pytest.fixture(scope="class")
    def sql(self) -> str:
        path = REPO_ROOT / "supabase" / "migration_social_v5.sql"
        assert path.exists(), "supabase/migration_social_v5.sql missing"
        return path.read_text()

    def test_deliveries_table_created_idempotently(self, sql):
        assert re.search(
            r"CREATE TABLE IF NOT EXISTS rsn_notification_deliveries", sql
        ), "rsn_notification_deliveries must be created idempotently"

    def test_deliveries_rls_deny_all(self, sql):
        assert (
            "ALTER TABLE rsn_notification_deliveries ENABLE ROW LEVEL SECURITY" in sql
        )
        assert "rsn_notification_deliveries_deny_all" in sql


# ---------------------------------------------------------------------------
# Scheduler wiring: the worker must actually run (the X2 lesson)
# ---------------------------------------------------------------------------


class TestWorkerScheduled:
    @pytest.fixture()
    def started_scheduler(self):
        scheduler.start_scheduler()
        try:
            yield scheduler._scheduler
        finally:
            scheduler.stop_scheduler()

    def test_delivery_job_is_registered(self, started_scheduler):
        job = started_scheduler.get_job("social_notify_delivery")
        assert job is not None, "run_delivery is not scheduled"

    def test_delivery_job_runs_every_minute(self, started_scheduler):
        job = started_scheduler.get_job("social_notify_delivery")
        assert job is not None
        assert job.trigger.interval == timedelta(minutes=1)

    def test_job_invokes_run_delivery_with_the_app_db(self, monkeypatch):
        calls = []

        class _Db:
            pass

        db = _Db()
        monkeypatch.setattr(scheduler, "get_db", lambda: db)

        def fake_run_delivery(db_arg, now=None):
            calls.append(db_arg)
            return {"sent": 0}

        monkeypatch.setattr(notify_worker, "run_delivery", fake_run_delivery)
        scheduler._job_social_notify_delivery()
        assert calls == [db]

    def test_job_swallows_worker_errors(self, monkeypatch):
        monkeypatch.setattr(scheduler, "get_db", lambda: object())

        def boom(db_arg, now=None):
            raise RuntimeError("worker broke")

        monkeypatch.setattr(notify_worker, "run_delivery", boom)
        scheduler._job_social_notify_delivery()  # must not raise
