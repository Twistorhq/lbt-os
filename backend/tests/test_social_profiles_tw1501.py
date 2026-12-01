"""TW-1501 (Phase 1 finding X6): member profiles are implemented,
and the location reveal can no longer lose its watermark silently.

Before this fix, get_my_profile and upsert_my_profile returned 501
and nothing wrote rsn_profiles, so hosts had no display name (the
public page promises named hosts) and reveal_event_location always
returned an empty watermark_display_name.

Now: profiles read and upsert against rsn_profiles with the member
resolved from the verified token, and a reveal refuses any viewer
who has no display name, so the Section 8 watermark cannot silently
disappear. The closing round extends the gate to the host path:
Rosa's gate probe showed a host with no profile revealing their own
event still shipped watermark_display_name as None, so the gate now
sits above the host/non-host split and binds the host the same way.
"""

from __future__ import annotations

from datetime import timedelta
from uuid import UUID

import pytest
from test_social_core_loop import (
    NOW,
    FakeDb,
    add_member,
    join,
    make_event,
    make_group,
    set_location,
)
from test_social_core_loop import rsvp as do_rsvp

from app.social import models, service


@pytest.fixture()
def db():
    return FakeDb()


def _payload(**overrides):
    fields = {
        "display_name": "Pat Member",
        "bio": "Weekend hiker.",
        "home_metro": "denver",
    }
    fields.update(overrides)
    return models.ProfileIn(**fields)


class TestProfiles:
    def test_get_without_profile_is_not_found(self, db):
        member = add_member(db)
        with pytest.raises(service.NotFoundError):
            service.get_my_profile(db, UUID(member))

    def test_upsert_creates_row_and_get_reads_it_back(self, db):
        member = add_member(db)
        out = service.upsert_my_profile(db, UUID(member), _payload())
        assert out.user_id == UUID(member)
        assert out.display_name == "Pat Member"
        assert out.bio == "Weekend hiker."
        assert out.locale == "en"
        rows = db.rows("rsn_profiles")
        assert len(rows) == 1
        assert rows[0]["user_id"] == member
        back = service.get_my_profile(db, UUID(member))
        assert back.display_name == "Pat Member"
        assert back.created_at == out.created_at

    def test_upsert_updates_in_place_no_second_row(self, db):
        member = add_member(db)
        service.upsert_my_profile(db, UUID(member), _payload())
        out = service.upsert_my_profile(
            db, UUID(member), _payload(display_name="Pat M.", bio=None)
        )
        assert out.display_name == "Pat M."
        assert out.bio is None
        assert len(db.rows("rsn_profiles")) == 1

    def test_profile_is_scoped_to_the_token_member(self, db):
        mine = add_member(db)
        other = add_member(db)
        service.upsert_my_profile(db, UUID(mine), _payload())
        with pytest.raises(service.NotFoundError):
            service.get_my_profile(db, UUID(other))

    def test_upsert_requires_voice(self, db):
        ghost = add_member(db, tier=None)
        with pytest.raises(service.ForbiddenError):
            service.upsert_my_profile(db, UUID(ghost), _payload())
        assert db.rows("rsn_profiles") == []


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
    return member


class TestRevealWatermarkGate:
    def test_viewer_without_profile_is_refused(self, db, venue_event):
        group, event = venue_event
        member = _going_member(db, group, event)
        with pytest.raises(service.ForbiddenError):
            service.reveal_event_location(
                db, member, event["id"], now=NOW + timedelta(hours=1)
            )
        assert db.rows("rsn_location_reveals") == []

    def test_viewer_with_blank_display_name_is_refused(self, db, venue_event):
        group, event = venue_event
        member = _going_member(db, group, event)
        db.seed("rsn_profiles", {"user_id": member, "display_name": "   "})
        with pytest.raises(service.ForbiddenError):
            service.reveal_event_location(
                db, member, event["id"], now=NOW + timedelta(hours=1)
            )
        assert db.rows("rsn_location_reveals") == []

    def test_viewer_with_profile_reveals_and_watermark_is_their_name(
        self, db, venue_event
    ):
        group, event = venue_event
        member = _going_member(db, group, event)
        service.upsert_my_profile(db, UUID(member), _payload())
        out = service.reveal_event_location(
            db, member, event["id"], now=NOW + timedelta(hours=1)
        )
        assert out["street_address"] == "1234 Trailhead Rd, Denver, CO"
        assert out["watermark_display_name"] == "Pat Member"
        assert len(db.rows("rsn_location_reveals")) == 1


class TestHostRevealWatermarkGate:
    """Rosa's closing-round probe, as tests: the host revealing their
    own event is gated exactly like a guest. Before this round the
    host path skipped the profile gate entirely and returned
    watermark_display_name as None."""

    def _host(self, db, event):
        return str(event["host_user_id"])

    def test_host_without_profile_is_refused(self, db, venue_event):
        group, event = venue_event
        host = self._host(db, event)
        with pytest.raises(service.ForbiddenError):
            service.reveal_event_location(
                db, host, event["id"], now=NOW + timedelta(hours=1)
            )
        assert db.rows("rsn_location_reveals") == []

    def test_host_with_blank_display_name_is_refused(self, db, venue_event):
        group, event = venue_event
        host = self._host(db, event)
        db.seed("rsn_profiles", {"user_id": host, "display_name": "   "})
        with pytest.raises(service.ForbiddenError):
            service.reveal_event_location(
                db, host, event["id"], now=NOW + timedelta(hours=1)
            )
        assert db.rows("rsn_location_reveals") == []

    def test_host_with_profile_reveals_and_watermark_is_their_name(
        self, db, venue_event
    ):
        group, event = venue_event
        host = self._host(db, event)
        service.upsert_my_profile(db, UUID(host), _payload(display_name="Harriet Host"))
        out = service.reveal_event_location(
            db, host, event["id"], now=NOW + timedelta(hours=1)
        )
        assert out["street_address"] == "1234 Trailhead Rd, Denver, CO"
        assert out["watermark_display_name"] == "Harriet Host"
        assert len(db.rows("rsn_location_reveals")) == 1
