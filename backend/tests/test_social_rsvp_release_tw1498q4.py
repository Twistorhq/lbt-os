"""TW-1498 Q4 extension (founder ruling, 2026-12-01): when a
Safety Desk restriction takes effect, the restricted member's
RSVPs to events that have not yet occurred are RELEASED and each
affected host is notified once per affected event.

The merged half of TW-1498 (the reveal gate) is untouched here;
this file covers only the new side effect of issue_sanction.

Semantics pinned by these tests:
- Release happens at issue time, inside issue_sanction, only for
  level 'restriction'. A strike or a (time-boxed) suspension does
  NOT release RSVPs: the ruling names restriction, and a suspended
  member's RSVPs past the suspension window stay theirs.
- 'Future' is the service's own boundary (request_rsvp's "event
  has already started"): an event whose starts_at is at or before
  the sanction's now is past; its records stand untouched.
- Release writes the terminal status 'released' (migration
  social_v5 extends the rsn_rsvps status CHECK; the file ships
  unapplied, founder-gated, like v3 / v4). 'released' is terminal
  the way 'declined' already is: lifting or overturning the
  restriction afterwards does NOT resurrect the RSVP, and the
  member cannot re-RSVP over the released row.
- Host notification rides the TW-1496 outbox seam
  (rsn_notifications via service.enqueue_notification, kind
  'host_rsvp_released', case_ref = the sanction id): queued, never
  'sent' from this layer; the Notify delivery worker (TW-1515)
  drains it. One notification per affected event, addressed to
  the event's host; a host is never notified about their own
  restriction.
- A freed 'going' seat promotes the waitlist, mirroring
  withdraw_rsvp.
- The pass is idempotent: a second restriction (from a second
  case) finds no live RSVPs, releases nothing, notifies nobody.
- Every release and every enqueued notification writes an
  rsn_audit_log row (actor = the issuing reviewer).
"""

from __future__ import annotations

from datetime import timedelta
from uuid import UUID

import pytest
from test_social_core_loop import NOW, FakeDb, add_member, join, make_event, make_group
from test_social_core_loop import rsvp as do_rsvp
from test_social_safety_desk import file_report, sanction, staff_case

from app.social import models, service

FUTURE = NOW + timedelta(days=3)


@pytest.fixture()
def db():
    return FakeDb()


def _world(db, *, venue_type="venue", starts_at=FUTURE, capacity=None):
    """A staff case against a subject who holds an RSVP on one
    future event. Returns (staff, subject, report, host, event,
    rsvp_row)."""
    staff, _reporter, subject, report = staff_case(db)
    host = add_member(db, standing="regular")
    group = make_group(db, host)
    join(db, group, subject)
    event = make_event(
        db, host, group, starts_at=starts_at, venue_type=venue_type, capacity=capacity
    )
    row = do_rsvp(db, subject, event)
    return staff, subject, report, host, event, row


def _rsvp_row(db, rsvp_id):
    return next(r for r in db.rows("rsn_rsvps") if r["id"] == rsvp_id)


def _host_notes(db, host_id=None):
    notes = [
        n for n in db.rows("rsn_notifications") if n["kind"] == "host_rsvp_released"
    ]
    if host_id is not None:
        notes = [n for n in notes if n["user_id"] == host_id]
    return notes


def _audit(db, action):
    return [r for r in db.rows("rsn_audit_log") if r["action"] == action]


class TestReleaseOnRestriction:
    def test_future_going_rsvp_released_on_restriction(self, db):
        staff, subject, report, host, event, row = _world(db)
        assert row["status"] == "going"
        sanction(db, staff, report, action="restrict")
        assert _rsvp_row(db, row["id"])["status"] == "released"

    def test_future_requested_rsvp_released_on_restriction(self, db):
        # A home event enters 'requested' until the host decides;
        # a pending request is a live RSVP and releases too.
        staff, subject, report, host, event, row = _world(db, venue_type="home")
        assert row["status"] == "requested"
        sanction(db, staff, report, action="restrict")
        assert _rsvp_row(db, row["id"])["status"] == "released"

    def test_past_event_rsvp_untouched(self, db):
        # The RSVP is taken while the event is still ahead; the
        # restriction lands after the event has started.
        staff, subject, report, host, event, row = _world(
            db, starts_at=NOW + timedelta(hours=1)
        )
        assert row["status"] == "going"
        service.issue_sanction(
            db,
            UUID(staff),
            UUID(report["id"]),
            models.SanctionCreate(
                action="restrict", reason_category="harassment", note="case notes"
            ),
            now=NOW + timedelta(hours=2),
        )
        assert _rsvp_row(db, row["id"])["status"] == "going"
        assert _host_notes(db) == []

    def test_release_and_notify_are_audited(self, db):
        staff, subject, report, host, event, row = _world(db)
        sanction(db, staff, report, action="restrict")
        released = _audit(db, "rsvp.released")
        assert [(r["actor"], r["target"]) for r in released] == [
            (staff, f"rsvp:{row['id']}")
        ]
        notified = _audit(db, "host.notify_enqueued")
        assert [(r["actor"], r["target"]) for r in notified] == [
            (staff, f"event:{event['id']}")
        ]


class TestHostNotification:
    def test_host_notified_once_per_affected_event(self, db):
        staff, subject, report, host, event, row = _world(db)
        # A second future event under the SAME host, and a third
        # under a different host: one notification per event, each
        # addressed to that event's host.
        group2 = make_group(db, host)
        join(db, group2, subject)
        event2 = make_event(db, host, group2, starts_at=NOW + timedelta(days=4))
        do_rsvp(db, subject, event2)
        host2 = add_member(db, standing="regular")
        group3 = make_group(db, host2)
        join(db, group3, subject)
        event3 = make_event(db, host2, group3, starts_at=NOW + timedelta(days=5))
        do_rsvp(db, subject, event3)

        issued = sanction(db, staff, report, action="restrict")
        notes = _host_notes(db)
        assert len(notes) == 3
        by_event = {n["event_id"]: n for n in notes}
        assert set(by_event) == {event["id"], event2["id"], event3["id"]}
        assert by_event[event["id"]]["user_id"] == host
        assert by_event[event2["id"]]["user_id"] == host
        assert by_event[event3["id"]]["user_id"] == host2
        for note in notes:
            # Queued intent only: this layer never claims a send.
            assert note["status"] == "queued"
            assert note["sent_at"] is None
            assert note["case_ref"] == issued["id"]

    def test_second_restriction_releases_and_notifies_nothing(self, db):
        staff, subject, report, host, event, row = _world(db)
        sanction(db, staff, report, action="restrict")
        assert len(_host_notes(db)) == 1
        # A second case against the same member, restricted again:
        # the release pass is idempotent, no duplicate notify.
        reporter2 = add_member(db)
        report2 = file_report(db, reporter2, subject)
        service.claim_report(db, UUID(staff), UUID(report2["id"]), now=NOW)
        sanction(db, staff, report2, action="restrict")
        assert _rsvp_row(db, row["id"])["status"] == "released"
        assert len(_host_notes(db)) == 1
        assert len(_audit(db, "rsvp.released")) == 1


class TestUnrestrictionDoesNotResurrect:
    def test_lifted_restriction_leaves_rsvps_released(self, db):
        staff, subject, report, host, event, row = _world(db)
        issued = sanction(db, staff, report, action="restrict")
        assert _rsvp_row(db, row["id"])["status"] == "released"
        # The appeal-overturn write shape (service decide_appeal
        # sets the sanction row's status to 'overturned').
        (
            db.table("rsn_sanctions")
            .update({"status": "overturned"})
            .eq("id", issued["id"])
            .execute()
        )
        ctx = service.get_member_context(db, UUID(subject), now=NOW)
        assert ctx.restricted is False  # the sanction no longer binds
        # ...but the released RSVP stays released, and the terminal
        # row blocks a fresh RSVP on the same event, exactly the
        # way a 'declined' row already does.
        assert _rsvp_row(db, row["id"])["status"] == "released"
        with pytest.raises(service.ConflictError):
            do_rsvp(db, subject, event)


class TestScopeGuards:
    def test_other_members_rsvps_unaffected(self, db):
        staff, subject, report, host, event, row = _world(db)
        other = add_member(db)
        group = next(g for g in db.rows("rsn_groups") if g["id"] == event["group_id"])
        join(db, group, other)
        other_row = do_rsvp(db, other, event)
        sanction(db, staff, report, action="restrict")
        assert _rsvp_row(db, other_row["id"])["status"] == "going"
        assert _rsvp_row(db, row["id"])["status"] == "released"

    def test_strike_does_not_release(self, db):
        staff, subject, report, host, event, row = _world(db)
        sanction(db, staff, report, action="strike")
        assert _rsvp_row(db, row["id"])["status"] == "going"
        assert _host_notes(db) == []

    def test_suspension_does_not_release(self, db):
        # A suspension is time-boxed (72h cap); RSVPs past the
        # window stay the member's. Only restriction releases.
        staff, subject, report, host, event, row = _world(db)
        sanction(
            db,
            staff,
            report,
            action="suspend",
            expires_at=NOW + timedelta(hours=24),
        )
        assert _rsvp_row(db, row["id"])["status"] == "going"
        assert _host_notes(db) == []

    def test_freed_seat_promotes_waitlist(self, db):
        staff, subject, report, host, event, row = _world(db, capacity=1)
        waiter = add_member(db)
        group = next(g for g in db.rows("rsn_groups") if g["id"] == event["group_id"])
        join(db, group, waiter)
        waiter_row = do_rsvp(db, waiter, event)
        assert waiter_row["status"] == "waitlist"
        sanction(db, staff, report, action="restrict")
        assert _rsvp_row(db, row["id"])["status"] == "released"
        assert _rsvp_row(db, waiter_row["id"])["status"] == "going"
