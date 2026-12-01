"""TW-1496: the welfare escalation must actually happen (finding X1).

The Phase 1 review probe: a silent alert plus a need-help answer
wrote 1 welfare row, 0 reports, 0 evidence packets, 0 notifications
— while the response claimed notify_trusted_contact: true. The
design spec (05-checkin-loop.md) promises the long press notifies
the trusted contact and the staff safety queue and freezes
evidence. These tests pin the executed version:

- a priority Safety Desk case opens (rsn_reports, staff queue),
- an evidence packet is frozen (legal hold, hash-chained manifest),
- a Notify message is enqueued to the member's trusted contact
  through the rsn_notifications seam — status "queued" until the
  delivery layer's completion hook marks it "sent",
- the response reports the honest notify_status (sent / queued /
  no_contact_on_file), and a client-claimed help_action of
  "trusted_contact_notified" is never stored as fact.
"""

from __future__ import annotations

import hashlib
import re
from datetime import timedelta
from pathlib import Path

import pytest
from test_social_checkin_loop import END, START, _attendee, _checkin
from test_social_core_loop import FakeDb, add_member, make_event, make_group

from app.social import models, service

REPO_ROOT = Path(__file__).resolve().parents[2]
CHANNEL = "+1 (303) 555-0100"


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


def _add_contact(db, uid, channel=CHANNEL):
    return service.add_trusted_contact(
        db,
        uid,
        models.TrustedContactCreate(
            contact_name="Aunt May", contact_channel=channel, relationship="aunt"
        ),
    )


def _respond(db, uid, event, **kw):
    return service.respond_welfare_check(
        db,
        uid,
        models.WelfareResponseIn(event_id=event["id"], **kw),
        now=START + timedelta(minutes=61),
    )


def _welfare_cases(db):
    return [
        r
        for r in db.rows("rsn_reports")
        if str(r.get("description") or "").startswith("WELFARE ESCALATION")
    ]


# ---------------------------------------------------------------------------
# Trusted contacts: the member can finally set one (X1 prerequisite)
# ---------------------------------------------------------------------------


class TestTrustedContacts:
    def test_add_stores_hash_only_and_lists_without_it(self, db):
        uid = add_member(db)
        out = _add_contact(db, uid)
        assert out["contact_name"] == "Aunt May"
        assert out["relationship"] == "aunt"

        rows = db.rows("rsn_trusted_contacts")
        assert len(rows) == 1
        expected = hashlib.sha256("13035550100".encode()).hexdigest()
        assert rows[0]["contact_channel_hash"] == expected
        # The raw channel is never stored, in any field.
        assert not any(CHANNEL in str(v) for v in rows[0].values())

        listed = service.list_trusted_contacts(db, uid)
        assert len(listed) == 1
        assert listed[0]["contact_name"] == "Aunt May"
        assert "contact_channel_hash" not in listed[0]

    def test_add_same_channel_twice_is_one_contact(self, db):
        uid = add_member(db)
        first = _add_contact(db, uid)
        second = _add_contact(db, uid, channel="+13035550100")
        assert first["id"] == second["id"]
        assert len(db.rows("rsn_trusted_contacts")) == 1

    def test_add_requires_voice(self, db):
        ghost = add_member(db, tier=None)
        with pytest.raises(service.ForbiddenError):
            _add_contact(db, ghost)


# ---------------------------------------------------------------------------
# The escalation executes: case, frozen packet, enqueued notify
# ---------------------------------------------------------------------------


class TestEscalationExecutes:
    def test_silent_alert_opens_case_freezes_packet_enqueues_notify(
        self, db, group, event
    ):
        uid = _checked_in(db, group, event)
        contact = _add_contact(db, uid)
        out = _respond(db, uid, event, response="fine", help_action="silent_alert")

        esc = out["escalation"]
        assert esc is not None and esc["reason"] == "silent_alert"
        assert esc["notify_status"] == "queued"
        assert esc["evidence_frozen"] is True
        assert esc["dispatches_rescue"] is False
        # The old self-certifying claim keys are gone.
        assert "notify_trusted_contact" not in esc
        assert "evidence_packet_freeze_requested" not in esc

        cases = _welfare_cases(db)
        assert len(cases) == 1
        case = cases[0]
        assert case["reporter_id"] == uid
        assert case["target_id"] == event["id"]
        assert case["status"] == "open"
        assert esc["case_id"] == case["id"]
        # The case is staff-queue only: it carries no metro, and the
        # desk's ambassador scoping fails closed on a metro-less case
        # (the _report_metro rule), so ambassadors never see it.
        assert case["metro"] is None
        assert case["category"] == "other_serious"

        packets = db.rows("rsn_evidence_packets")
        assert len(packets) == 1
        packet = packets[0]
        assert packet["case_ref"] == case["id"]
        assert packet["legal_hold"] is True
        manifest = packet["snapshot_manifest"]
        assert manifest["items"], "the freeze snapshots the welfare rows"
        assert manifest["chain_head"] == manifest["items"][-1]["item_hash"]
        assert esc["evidence_packet_id"] == packet["id"]

        notes = db.rows("rsn_notifications")
        assert len(notes) == 1
        note = notes[0]
        assert note["status"] == "queued"
        assert note["sent_at"] is None
        assert note["trusted_contact_id"] == contact["id"]
        assert note["user_id"] == uid
        assert note["case_ref"] == case["id"]

    def test_need_help_without_contact_reports_no_contact_on_file(
        self, db, group, event
    ):
        uid = _checked_in(db, group, event)
        out = _respond(db, uid, event, response="need_help")
        esc = out["escalation"]
        assert esc is not None and esc["reason"] == "need_help"
        assert esc["notify_status"] == "no_contact_on_file"
        # The desk case and the frozen packet still happen: staff are
        # the safety net when no contact is on file.
        assert len(_welfare_cases(db)) == 1
        assert len(db.rows("rsn_evidence_packets")) == 1
        assert db.rows("rsn_notifications") == []

    def test_client_claim_of_notification_is_never_stored(self, db, group, event):
        # Claude's probe: a client-claimed trusted_contact_notified
        # was stored with 0 contacts on file.
        uid = _checked_in(db, group, event)
        out = _respond(
            db,
            uid,
            event,
            response="need_help",
            help_action="trusted_contact_notified",
        )
        row = db.rows("rsn_welfare_checks")[0]
        assert row["help_action"] != "trusted_contact_notified"
        assert out["escalation"]["notify_status"] == "no_contact_on_file"
        assert db.rows("rsn_notifications") == []

    def test_escalation_is_idempotent(self, db, group, event):
        uid = _checked_in(db, group, event)
        _add_contact(db, uid)
        _respond(db, uid, event, response="need_help")
        _respond(db, uid, event, response="need_help")
        service.welfare_escalation(db, event["id"], uid, now=END)
        assert len(_welfare_cases(db)) == 1
        assert len(db.rows("rsn_evidence_packets")) == 1
        assert len(db.rows("rsn_notifications")) == 1

    def test_two_unanswered_prompts_execute_escalation(self, db, group, event):
        uid = _checked_in(db, group, event)
        _add_contact(db, uid)
        service.prompt_welfare_check(
            db, event["id"], uid, now=START + timedelta(minutes=60)
        )
        assert _welfare_cases(db) == []
        service.prompt_welfare_check(
            db, event["id"], uid, now=START + timedelta(minutes=75)
        )
        # The second unanswered prompt fires the escalation on the
        # prompt path itself, not only when someone reads the state.
        assert len(_welfare_cases(db)) == 1
        assert len(db.rows("rsn_notifications")) == 1

    def test_sent_is_reachable_only_through_the_delivery_hook(self, db, group, event):
        uid = _checked_in(db, group, event)
        _add_contact(db, uid)
        _respond(db, uid, event, response="fine", help_action="silent_alert")
        note = db.rows("rsn_notifications")[0]
        esc = service.welfare_escalation(db, event["id"], uid, now=END)
        assert esc["notify_status"] == "queued"

        service.mark_notification_sent(db, note["id"], now=END)
        esc = service.welfare_escalation(db, event["id"], uid, now=END)
        assert esc["notify_status"] == "sent"
        assert db.rows("rsn_notifications")[0]["sent_at"] is not None


# ---------------------------------------------------------------------------
# The notify seam's schema contract (migration_social_v4)
# ---------------------------------------------------------------------------


class TestNotifyMigrationContract:
    @pytest.fixture(scope="class")
    def sql(self) -> str:
        path = REPO_ROOT / "supabase" / "migration_social_v4.sql"
        assert path.exists(), "supabase/migration_social_v4.sql missing"
        return path.read_text()

    def test_notifications_table_created_idempotently(self, sql):
        assert re.search(r"CREATE TABLE IF NOT EXISTS rsn_notifications", sql), (
            "rsn_notifications must be created idempotently"
        )

    def test_notifications_rls_deny_all(self, sql):
        assert "ALTER TABLE rsn_notifications ENABLE ROW LEVEL SECURITY" in sql
        assert "rsn_notifications_deny_all" in sql
