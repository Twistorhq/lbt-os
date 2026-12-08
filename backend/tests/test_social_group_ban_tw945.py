"""TW-945 item 3: group-scope bans must actually be enforced.

Before this fix a group ban was issued and presented as protection
but read by no enforcement path: the banned member kept full access
to that group. Now the ban binds for that group only: the group
disappears for the banned member, joining is refused, and the
group's events and posts are unreachable, while every other group
and the platform at large stay open. A lifted ban restores access.
"""
from __future__ import annotations

from uuid import UUID

import pytest
from test_social_core_loop import NOW, FakeDb, add_member, join, make_event, make_group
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
