"""TW-945 item 3: group-scope bans must actually be enforced.

Before this fix a group ban was issued and presented as protection
but read by no enforcement path: the banned member kept full access
to that group. Now the ban binds for that group only: the group
disappears for the banned member, joining is refused, and the
group's events and posts are unreachable, while every other group
and the platform at large stay open. A lifted ban restores access.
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
    make_series,
    rsvp,
)
from test_social_safety_desk import add_lead, ban, file_report

from app.social import models, service


def _setup(db):
    host = add_member(db, standing="regular")
    group = make_group(db, UUID(host))
    other = make_group(db, UUID(host), slug="other-group")
    subject = add_member(db)
    join(db, group, UUID(subject))
    return host, group, other, subject


def _group_ban(db, subject, group):
    lead = add_lead(db)
    reporter = add_member(db)
    report = file_report(db, reporter, subject, category="threats")
    service.claim_report(db, UUID(lead), UUID(report["id"]), now=NOW)
    return ban(db, lead, report, scope="group", group_id=UUID(group["id"]))


class TestGroupBanEnforcement:
    def test_banned_group_is_invisible_and_unjoinable(self):
        db = FakeDb()
        _host, group, other, subject = _setup(db)
        _group_ban(db, subject, group)
        ctx = service.get_member_context(db, UUID(subject))
        assert ctx.banned is False  # not a platform ban
        listed = {g["id"] for g in service.list_groups(db, UUID(subject))}
        assert group["id"] not in listed
        assert other["id"] in listed
        with pytest.raises(service.NotFoundError):
            service.get_group(db, UUID(subject), UUID(group["id"]))
        with pytest.raises(service.ForbiddenError):
            service.join_group(db, UUID(subject), UUID(group["id"]), now=NOW)

    def test_banned_member_cannot_reach_group_events_or_post(self):
        db = FakeDb()
        host, group, _other, subject = _setup(db)
        event = make_event(db, UUID(host), group)
        _group_ban(db, subject, group)
        with pytest.raises(service.NotFoundError):
            service.get_event(db, UUID(subject), UUID(event["id"]))
        with pytest.raises(service.NotFoundError):
            service.request_rsvp(
                db, UUID(subject),
                models.RsvpCreate(event_id=UUID(event["id"])), now=NOW,
            )
        with pytest.raises((service.ForbiddenError, service.NotFoundError)):
            service.create_post(
                db, UUID(subject),
                models.PostCreate(group_id=UUID(group["id"]), post_type="update",
                                  body="hello", media_refs=[], visibility="group"),
                now=NOW,
            )

    def test_other_group_stays_open_and_lift_restores(self):
        db = FakeDb()
        _host, group, other, subject = _setup(db)
        _group_ban(db, subject, group)
        joined = join(db, other, UUID(subject))
        assert joined["status"] == "active"
        assert service.get_group(db, UUID(subject), UUID(other["id"]))["id"] == other["id"]
        db.rows("rsn_bans")[0]["lifted_at"] = NOW
        assert service.get_group(db, UUID(subject), UUID(group["id"]))["id"] == group["id"]


# ---------------------------------------------------------------------------
# Fix round (Rosa HOLD, Dec 8): three hole classes probed with FakeDb.
# ---------------------------------------------------------------------------


def _location_payload():
    return models.EventLocationIn(
        venue_name="Trailhead",
        street_address="1234 Trailhead Rd, Denver, CO",
        latitude=39.7392,
        longitude=-104.9903,
        arrival_instructions="Meet at the gate.",
    )


class TestGroupBanFixRound:
    def test_banned_author_cannot_reach_own_post_in_banned_group(self):
        db = FakeDb()
        _host, group, _other, subject = _setup(db)
        post = service.create_post(
            db, UUID(subject),
            models.PostCreate(group_id=UUID(group["id"]), post_type="update",
                              body="hello", media_refs=[], visibility="group"),
            now=NOW,
        )
        _group_ban(db, subject, group)
        with pytest.raises(service.NotFoundError):
            service.get_post(db, UUID(subject), UUID(post["id"]))
        with pytest.raises(service.NotFoundError):
            service.list_comments(db, UUID(subject), UUID(post["id"]))
        with pytest.raises(service.NotFoundError):
            service.create_comment(
                db, UUID(subject), UUID(post["id"]),
                models.CommentCreate(body="still here"), now=NOW,
            )
        with pytest.raises(service.NotFoundError):
            service.add_reaction(db, UUID(subject), UUID(post["id"]), "like", now=NOW)

    def test_skeleton_banned_member_sees_no_banned_group(self):
        db = FakeDb()
        host = add_member(db, standing="regular")
        group = make_group(db, UUID(host), min_age_band="age_16_plus", slug="skel-banned")
        other = make_group(db, UUID(host), min_age_band="age_16_plus", slug="skel-open")
        subject = add_member(db, band=None)  # anchor known, no live attestation
        _group_ban(db, subject, group)
        ctx = service.get_member_context(db, UUID(subject))
        assert ctx.is_skeleton
        assert ctx.is_group_banned(group["id"])
        listed = {g["id"] for g in service.list_groups(db, UUID(subject))}
        assert group["id"] not in listed
        assert other["id"] in listed
        with pytest.raises(service.NotFoundError):
            service.get_group(db, UUID(subject), UUID(group["id"]))

    def test_host_confirm_refused_for_group_banned_subject(self):
        db = FakeDb()
        host, group, _other, subject = _setup(db)
        start = NOW + timedelta(hours=1)
        event = make_event(db, UUID(host), group, starts_at=start)
        rsvp(db, UUID(subject), event)
        _group_ban(db, subject, group)
        with pytest.raises(service.ForbiddenError):
            service.host_confirm_checkin(
                db, UUID(host), UUID(event["id"]), UUID(subject),
                now=start + timedelta(minutes=5),
            )
        assert db.rows("rsn_checkins") == []

    def test_host_confirm_refused_for_group_banned_host(self):
        db = FakeDb()
        host, group, _other, subject = _setup(db)
        start = NOW + timedelta(hours=1)
        event = make_event(db, UUID(host), group, starts_at=start)
        rsvp(db, UUID(subject), event)
        _group_ban(db, host, group)
        with pytest.raises(service.ForbiddenError):
            service.host_confirm_checkin(
                db, UUID(host), UUID(event["id"]), UUID(subject),
                now=start + timedelta(minutes=5),
            )
        assert db.rows("rsn_checkins") == []

    def test_banned_host_cannot_set_event_location_or_complete_event(self):
        db = FakeDb()
        host, group, _other, _subject = _setup(db)
        event = make_event(db, UUID(host), group)
        _group_ban(db, host, group)
        with pytest.raises(service.ForbiddenError):
            service.set_event_location(
                db, UUID(host), UUID(event["id"]), _location_payload(), now=NOW
            )
        with pytest.raises(service.ForbiddenError):
            service.complete_event(db, UUID(host), UUID(event["id"]), now=NOW)
        assert db.rows("rsn_events")[0]["status"] == "published"

    def test_banned_host_cannot_decide_rsvp(self):
        db = FakeDb()
        host, group, _other, subject = _setup(db)
        event = make_event(db, UUID(host), group, venue_type="home")
        pending = rsvp(db, UUID(subject), event)
        assert pending["status"] == "requested"
        _group_ban(db, host, group)
        with pytest.raises(service.ForbiddenError):
            service.decide_rsvp(
                db, UUID(host), UUID(pending["id"]),
                models.RsvpDecision(decision="approve"), now=NOW,
            )
        assert db.rows("rsn_rsvps")[0]["status"] == "requested"

    def test_banned_owner_cannot_set_member_role_or_decide_membership(self):
        db = FakeDb()
        host = add_member(db, standing="regular")
        group = make_group(db, UUID(host), visibility="private", slug="fixround-priv")
        member = add_member(db)
        join(db, group, UUID(member))
        _group_ban(db, host, group)
        with pytest.raises(service.ForbiddenError):
            service.decide_membership(
                db, UUID(host), UUID(group["id"]), UUID(member),
                models.MembershipDecision(decision="approve"), now=NOW,
            )
        # set_member_role on a separate public group where host is owner
        db2 = FakeDb()
        host2, group2, _o, member2 = _setup(db2)
        _group_ban(db2, host2, group2)
        with pytest.raises(service.ForbiddenError):
            service.set_member_role(
                db2, UUID(host2), UUID(group2["id"]), UUID(member2),
                models.MemberRoleUpdate(role="admin"), now=NOW,
            )

    def test_banned_host_cannot_set_series_location(self):
        db = FakeDb()
        host = add_member(db, standing="fixture")
        group = make_group(db, UUID(host))
        series = make_series(db, UUID(host), group)
        _group_ban(db, host, group)
        with pytest.raises(service.ForbiddenError):
            service.set_series_location(
                db, UUID(host), UUID(series["id"]), _location_payload(), now=NOW
            )

    def test_celebration_post_refused_into_banned_group(self):
        db = FakeDb()
        _host, group, _other, subject = _setup(db)
        _group_ban(db, subject, group)
        with pytest.raises(service.ForbiddenError):
            service.create_celebration_post(
                db, UUID(subject), "a milestone", group_id=UUID(group["id"]), now=NOW
            )
        assert db.rows("rsn_posts") == []
