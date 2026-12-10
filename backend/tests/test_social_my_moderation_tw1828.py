"""TW-1828 finish: the member's own moderation read (the appeal screen).

GET /social/me/moderation lists the actions that bind the member,
each with its appeal position, so the screen can show the 30-day
cooldown and the two-decided-appeals cap as honest states instead of
a refusal after the fact. These tests pin:

- subject-safe projections only: no staff note, no issued_by, no
  identity anchor, no reporter, no report text; the member's own
  appeals carry status and dates, never the assignee, decider, or the
  staff outcome note;
- positions agree with create_appeal: eligible, pending, cooldown
  (with the date), limit_reached, and not_appealable for a lifted or
  expired action;
- banned and suspended members can still read it (they are the ones
  who need to appeal); nobody sees another member's actions;
- every read is audited.

Prepared by Twistor Holdings LLC
"""

from __future__ import annotations

from datetime import timedelta
from uuid import UUID

import pytest
from test_social_appeal_refile_tw945 import AFTER_COOLDOWN, _decide, _file
from test_social_core_loop import NOW, FakeDb, add_member
from test_social_safety_desk import (
    add_lead,
    appeal,
    file_report,
    sanction,
    staff_case,
)

from app.social import models, service

STAFF_ONLY_KEYS = {
    "note",
    "issued_by",
    "identity_anchor_hash",
    "report_id",
    "reporter_id",
    "description",
}
APPEAL_STAFF_KEYS = {
    "assigned_to",
    "decided_by",
    "outcome_note",
    "identity_anchor_hash",
}


def moderation(db, uid, now=NOW):
    return service.my_moderation(db, UUID(uid), now=now)["actions"]


@pytest.fixture()
def case():
    db = FakeDb()
    staff, reporter, subject, report = staff_case(db)
    row = sanction(db, staff, report)
    return db, staff, reporter, subject, report, row


class TestProjection:
    def test_subject_sees_their_sanction_with_no_staff_internals(self, case):
        db, _staff, _reporter, subject, _report, row = case
        (action,) = moderation(db, subject)
        assert action["target_type"] == "sanction"
        assert action["id"] == row["id"]
        assert action["level"] == "strike"
        assert action["reason_category"] == "harassment"
        assert not (STAFF_ONLY_KEYS & set(action)), set(action)
        assert action["appeal"]["state"] == "eligible"
        assert action["appeal"]["can_file"] is True
        assert action["appeal"]["appeals_max"] == 2

    def test_reporter_and_others_see_nothing_of_it(self, case):
        db, staff, reporter, _subject, _report, _row = case
        assert moderation(db, reporter) == []
        assert moderation(db, staff) == []
        assert moderation(db, add_member(db)) == []

    def test_own_appeals_are_member_safe(self, case):
        db, _staff, _reporter, subject, _report, row = case
        appeal(db, subject, "sanction", row["id"])
        (action,) = moderation(db, subject)
        (mine,) = action["my_appeals"]
        assert mine["status"] == "submitted"
        assert mine["statement"] == "please review"
        assert not (APPEAL_STAFF_KEYS & set(mine))

    def test_every_read_is_audited(self, case):
        db, _staff, _reporter, subject, _report, _row = case
        moderation(db, subject)
        actions = [r["action"] for r in db.rows("rsn_audit_log")]
        assert "moderation.self_viewed" in actions


class TestPositionsMatchCreateAppeal:
    def test_pending_blocks_and_create_agrees(self, case):
        db, _staff, _reporter, subject, _report, row = case
        appeal(db, subject, "sanction", row["id"])
        (action,) = moderation(db, subject)
        assert action["appeal"]["state"] == "pending"
        assert action["appeal"]["can_file"] is False
        with pytest.raises(service.ConflictError):
            _file(db, subject, row["id"], when=NOW)

    def test_cooldown_carries_the_date_and_create_agrees(self, case):
        db, _staff, _reporter, subject, _report, row = case
        first = appeal(db, subject, "sanction", row["id"])
        decided_at = NOW + timedelta(hours=2)
        _decide(db, first["id"], when=decided_at)
        when = NOW + timedelta(days=1)
        (action,) = moderation(db, subject, now=when)
        assert action["appeal"]["state"] == "cooldown"
        assert action["appeal"]["next_eligible_at"].startswith(
            (decided_at + timedelta(days=30)).date().isoformat()
        )
        assert action["appeal"]["appeals_decided"] == 1
        with pytest.raises(service.ConflictError):
            _file(db, subject, row["id"], when=when)

    def test_eligible_again_after_cooldown_then_limit_reached(self, case):
        db, _staff, _reporter, subject, _report, row = case
        first = appeal(db, subject, "sanction", row["id"])
        _decide(db, first["id"], when=NOW + timedelta(hours=2))
        (action,) = moderation(db, subject, now=AFTER_COOLDOWN)
        assert action["appeal"]["state"] == "eligible"
        second = _file(db, subject, row["id"], when=AFTER_COOLDOWN)
        _decide(db, second["id"], when=AFTER_COOLDOWN + timedelta(hours=2))
        later = AFTER_COOLDOWN + timedelta(days=60)
        (action,) = moderation(db, subject, now=later)
        assert action["appeal"]["state"] == "limit_reached"
        assert action["appeal"]["appeals_decided"] == 2
        with pytest.raises(service.ConflictError):
            _file(db, subject, row["id"], when=later)

    def test_lifted_or_expired_action_is_not_appealable(self):
        db = FakeDb()
        staff, _reporter, subject, report = staff_case(db)
        row = sanction(
            db,
            staff,
            report,
            action="suspend",
            expires_at=NOW + timedelta(hours=24),
        )
        later = NOW + timedelta(days=2)
        (action,) = moderation(db, subject, now=later)
        assert action["id"] == row["id"]
        assert action["appeal"]["state"] == "not_appealable"
        assert action["appeal"]["can_file"] is False


class TestSilencedMembersCanStillRead:
    def test_suspended_member_reads_their_suspension(self):
        db = FakeDb()
        staff, _reporter, subject, report = staff_case(db)
        sanction(
            db, staff, report, action="suspend", expires_at=NOW + timedelta(hours=48)
        )
        (action,) = moderation(db, subject)
        assert action["level"] == "suspension"
        assert action["appeal"]["can_file"] is True

    def test_platform_banned_member_reads_their_ban(self):
        db = FakeDb()
        lead = add_lead(db)
        reporter = add_member(db)
        subject = add_member(db, standing="regular")
        report = file_report(db, reporter, subject)
        service.claim_report(db, UUID(lead), UUID(report["id"]), now=NOW)
        ban = service.issue_ban(
            db,
            UUID(lead),
            UUID(report["id"]),
            models.BanCreate(scope="platform", reason_category="threats", note="x"),
            now=NOW,
        )
        actions = moderation(db, subject)
        bans = [a for a in actions if a["target_type"] == "ban"]
        assert [b["id"] for b in bans] == [ban["id"]]
        assert bans[0]["scope"] == "platform"
        assert bans[0]["appeal"]["state"] == "eligible"
        assert not (STAFF_ONLY_KEYS & set(bans[0]))
