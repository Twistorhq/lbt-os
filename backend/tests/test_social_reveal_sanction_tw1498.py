"""TW-1498 (Phase 1 finding X3): a Safety Desk restriction or
suspension binds at location-reveal time.

Before this fix, a restriction blocked new RSVPs but
reveal_event_location never read ctx.restricted, so a member
restricted after a report still received the exact address of events
they had already joined. The probe in the Phase 1 review confirmed:
new RSVP refused, reveal for the earlier RSVP returned the address.

Sanction rows are seeded directly in the shape issue_sanction
writes (rsn_sanctions, level + status active). A restriction carries
no expiry; a suspension is seeded with no expiry so it binds under
the member-context clock, which resolves sanctions at request time.

NOT in this ticket (founder's open Q4): releasing the subject's
future RSVPs and notifying hosts when a restriction lands.

Composition note (TW-1545 merge train): TW-1501's watermark gate
binds every reveal viewer, so a viewer with no profile is refused
before the sanction gate is ever reached. The going members below
therefore carry named profiles, created through the member service
the way TW-1501's own tests do, so these controls exercise the
sanction gate itself: a restricted or suspended member is refused
BY the sanction, and an unrestricted member still reveals.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID

import pytest
from test_social_core_loop import (
    FakeDb,
    add_member,
    join,
    make_event,
    make_group,
    set_location,
)
from test_social_core_loop import rsvp as do_rsvp

from app.social import models, service

NOW = datetime(2026, 10, 21, 18, 0, tzinfo=timezone.utc)


@pytest.fixture()
def db():
    return FakeDb()


@pytest.fixture()
def venue_event(db):
    host = add_member(db, standing="regular")
    group = make_group(db, host)
    event = make_event(db, host, group, starts_at=NOW + timedelta(days=2))
    set_location(db, host, event)
    return group, event


def _going_member(db, group, event):
    member = add_member(db)
    join(db, group, member)
    do_rsvp(db, member, event)
    # TW-1501's watermark gate refuses a profile-less viewer before
    # the sanction gate runs; give the viewer a named profile through
    # the member service (the TW-1501 fixture pattern) so the reveal
    # below is decided by the sanction, not by the missing profile.
    service.upsert_my_profile(
        db,
        UUID(member),
        models.ProfileIn(
            display_name="Robin Member",
            bio="Weekend hiker.",
            home_metro="denver",
        ),
    )
    return member


def _seed_sanction(db, user_id, *, level, expires_at=None):
    return db.seed(
        "rsn_sanctions",
        {
            "user_id": user_id,
            "level": level,
            "status": "active",
            "scope": "platform",
            "group_id": None,
            "reason_category": "harassment",
            "source_ref": "report:test",
            "expires_at": expires_at,
        },
    )


class TestRevealUnderSanction:
    def test_restricted_member_with_prior_rsvp_reveal_refused(self, db, venue_event):
        group, event = venue_event
        member = _going_member(db, group, event)
        _seed_sanction(db, member, level="restriction")
        ctx = service.get_member_context(db, UUID(member))
        assert ctx.restricted is True  # the sanction binds in context
        with pytest.raises(service.ForbiddenError):
            service.reveal_event_location(
                db, member, event["id"], now=NOW + timedelta(hours=1)
            )
        # A refused reveal writes no evidence row.
        assert db.rows("rsn_location_reveals") == []

    def test_suspended_member_with_prior_rsvp_reveal_refused(self, db, venue_event):
        group, event = venue_event
        member = _going_member(db, group, event)
        _seed_sanction(db, member, level="suspension")
        ctx = service.get_member_context(db, UUID(member))
        assert ctx.suspended is True
        # A suspended member has no voice, so the restricted shell
        # (NotFound) refuses even before the reveal gates; the TW-1498
        # check refuses with ForbiddenError for any suspended member
        # who does reach it. Either way the address never leaves and
        # no evidence row is written.
        with pytest.raises((service.ForbiddenError, service.NotFoundError)):
            service.reveal_event_location(
                db, member, event["id"], now=NOW + timedelta(hours=1)
            )
        assert db.rows("rsn_location_reveals") == []

    def test_unrestricted_control_still_reveals_inside_window(self, db, venue_event):
        group, event = venue_event
        member = _going_member(db, group, event)
        out = service.reveal_event_location(
            db, member, event["id"], now=NOW + timedelta(hours=1)
        )
        assert out["street_address"] == "1234 Trailhead Rd, Denver, CO"
        reveals = db.rows("rsn_location_reveals")
        assert len(reveals) == 1
        assert reveals[0]["user_id"] == member

    def test_expired_restriction_no_longer_binds(self, db, venue_event):
        group, event = venue_event
        member = _going_member(db, group, event)
        _seed_sanction(
            db,
            member,
            level="restriction",
            expires_at=datetime(2020, 1, 1, tzinfo=timezone.utc),
        )
        out = service.reveal_event_location(
            db, member, event["id"], now=NOW + timedelta(hours=1)
        )
        assert out["street_address"] == "1234 Trailhead Rd, Denver, CO"
