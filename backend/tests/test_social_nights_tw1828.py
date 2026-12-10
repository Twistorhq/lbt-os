"""TW-1828 finish: the nights reads, fitted to the TW-1830 settlement.

GET /social/nights is a composite read model over two SIBLING event
kinds: member-hosted events (rsn_events) and ingested listings
(evt_gold_listings). These tests pin:

- every card names its kind; member events and listings never share a
  bare id namespace and are never coerced into each other;
- each kind's OWN visibility rule runs before the merge (_can_view_event
  for member events: group scope, hidden groups, band walls, group
  bans, blocks with the host, drafts; _listing_visible for listings);
- ended nights drop off the list; a direct read still resolves them;
- order is by start time across both kinds;
- who's going appears on member-event cards only, naming a member only
  if the viewer follows them, their attendance setting is on, there is
  no block, and they are not banned. On listing cards the field is
  ABSENT, never inferred;
- member-event detail goes through GET /social/events/{id}, which now
  carries the same social layer after its visibility check.

Prepared by Twistor Holdings LLC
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
    rsvp,
    seed_listing,
)

from app.social import models, service


def profile(db, uid, name, *, show_attendance=True):
    service.upsert_my_profile(
        db,
        uid,
        models.ProfileIn(
            display_name=name,
            home_metro="denver",
            show_attendance_default=show_attendance,
        ),
    )


def follow(db, follower, followee):
    service.follow_member(db, follower, models.FollowCreate(user_id=followee), now=NOW)


def nights(db, viewer, now=NOW, kind="member_event"):
    out = service.list_nights(db, UUID(viewer), now=now)
    return [c for c in out if kind is None or c["kind"] == kind]


def detail(db, viewer, event, now=NOW):
    return service.get_event(db, UUID(viewer), UUID(event["id"]), now=now)


@pytest.fixture()
def db():
    return FakeDb()


@pytest.fixture()
def host(db):
    uid = add_member(db, standing="regular")
    profile(db, uid, "Maya Torres")
    return uid


@pytest.fixture()
def group(db, host):
    return make_group(db, host)


@pytest.fixture()
def viewer(db, group):
    uid = add_member(db)
    profile(db, uid, "Sam Stranger")
    join(db, group, uid)
    return uid


@pytest.fixture()
def night(db, host, group):
    return make_event(db, host, group, title="Porch swap night")


def going_friend(db, group, night, viewer, name, **kw):
    uid = add_member(db)
    profile(db, uid, name, **kw)
    join(db, group, uid)
    rsvp(db, uid, night)
    follow(db, viewer, uid)
    return uid


class TestListAndVisibility:
    def test_member_sees_the_groups_night_with_group_and_host(self, db, viewer, night):
        out = nights(db, viewer)
        assert [n["title"] for n in out] == ["Porch swap night"]
        card = out[0]
        assert card["kind"] == "member_event"
        assert card["group_name"] == "Denver Hikers"
        assert card["host_display_name"] == "Maya Torres"
        assert card["city"] == "denver"
        assert card["viewer_rsvp_status"] is None
        assert "street_address" not in card
        assert "latitude" not in card
        assert "attribution_text" not in card
        assert "primary_source_url" not in card

    def test_non_member_does_not_see_a_group_scoped_night(self, db, night):
        outsider = add_member(db)
        assert nights(db, outsider) == []
        with pytest.raises(service.NotFoundError):
            detail(db, outsider, night)

    def test_blocked_host_hides_the_night(self, db, host, viewer, night):
        service.block_member(db, viewer, models.BlockCreate(user_id=host))
        assert nights(db, viewer) == []

    def test_group_ban_hides_the_night(self, db, viewer, group, night):
        db.seed(
            "rsn_bans",
            {
                "identity_anchor_hash": f"anchor-{viewer}",
                "scope": "group",
                "group_id": group["id"],
                "lifted_at": None,
            },
        )
        assert nights(db, viewer) == []

    def test_band_wall_hides_a_21_plus_night(self, db, host, group):
        teen_ok_group_member = add_member(db, band="age_18_20")
        join(db, group, teen_ok_group_member)
        make_event(db, host, group, min_age_band="age_21_plus", title="Late show")
        assert nights(db, teen_ok_group_member) == []

    def test_ghost_viewer_gets_no_member_events(self, db, night):
        ghost = add_member(db, tier=None, trust_row=False)
        assert nights(db, ghost) == []

    def test_banned_viewer_is_refused(self, db, viewer, night):
        for row in db.rows("vfy_identity_anchors"):
            if row["user_id"] == viewer:
                row["is_banned"] = True
        with pytest.raises(service.ForbiddenError):
            nights(db, viewer)

    def test_soonest_first_and_ended_nights_drop_off(self, db, host, group, viewer):
        make_event(db, host, group, title="Later", starts_at=NOW + timedelta(days=9))
        make_event(db, host, group, title="Sooner", starts_at=NOW + timedelta(days=2))
        old = make_event(
            db, host, group, title="Done", starts_at=NOW + timedelta(days=1)
        )
        later_now = NOW + timedelta(days=1, hours=3)
        titles = [n["title"] for n in nights(db, viewer, now=later_now)]
        assert titles == ["Sooner", "Later"]
        direct = detail(db, viewer, old, now=later_now)
        assert direct["has_ended"] is True

    def test_draft_nights_are_not_listed(self, db, viewer, night):
        for row in db.rows("rsn_events"):
            row["status"] = "draft"
        assert nights(db, viewer) == []


class TestWhosGoing:
    def test_followed_going_member_is_named(self, db, group, viewer, night):
        going_friend(db, group, night, viewer, "Priya Nair")
        out = nights(db, viewer)[0]
        assert out["friends_going"] == [
            {
                "user_id": out["friends_going"][0]["user_id"],
                "display_name": "Priya Nair",
            }
        ]
        assert out["friends_going_count"] == 1
        assert out["going_count"] == 1

    def test_not_followed_member_only_counts(self, db, group, viewer, night):
        stranger = add_member(db)
        profile(db, stranger, "Not Followed")
        join(db, group, stranger)
        rsvp(db, stranger, night)
        out = nights(db, viewer)[0]
        assert out["friends_going"] == []
        assert out["going_count"] == 1

    def test_attendance_setting_off_hides_a_followed_member(
        self, db, group, viewer, night
    ):
        going_friend(db, group, night, viewer, "Private Pat", show_attendance=False)
        out = nights(db, viewer)[0]
        assert out["friends_going"] == []
        assert out["friends_going_count"] == 0
        assert out["going_count"] == 1

    def test_blocked_pair_is_not_named(self, db, group, viewer, night):
        friend = going_friend(db, group, night, viewer, "Priya Nair")
        service.block_member(db, friend, models.BlockCreate(user_id=viewer))
        assert nights(db, viewer)[0]["friends_going"] == []

    def test_banned_member_is_not_named(self, db, group, viewer, night):
        friend = going_friend(db, group, night, viewer, "Priya Nair")
        for row in db.rows("vfy_identity_anchors"):
            if row["user_id"] == friend:
                row["is_banned"] = True
        assert nights(db, viewer)[0]["friends_going"] == []

    def test_waitlisted_or_withdrawn_is_not_going(self, db, group, viewer, night):
        friend = going_friend(db, group, night, viewer, "Priya Nair")
        row = next(r for r in db.rows("rsn_rsvps") if r["user_id"] == friend)
        service.withdraw_rsvp(db, friend, row["id"], now=NOW)
        out = nights(db, viewer)[0]
        assert out["friends_going"] == [] and out["going_count"] == 0

    def test_viewer_is_never_their_own_friend(self, db, viewer, night):
        rsvp(db, viewer, night)
        out = nights(db, viewer)[0]
        assert out["friends_going"] == []
        assert out["viewer_rsvp_status"] == "going"

    def test_names_are_capped_but_counted_and_sorted(self, db, group, viewer, night):
        for name in ["Zed", "Amy", "Bo", "Cy", "Di", "Ed", "Flo"]:
            going_friend(db, group, night, viewer, name)
        out = nights(db, viewer)[0]
        assert [p["display_name"] for p in out["friends_going"]] == [
            "Amy",
            "Bo",
            "Cy",
            "Di",
            "Ed",
        ]
        assert out["friends_going_count"] == 7
        assert set(out["friends_going"][0]) == {"user_id", "display_name"}


class TestCompositeKinds:
    def test_both_kinds_merge_sorted_by_start_with_kind_on_every_card(
        self, db, host, group, viewer
    ):
        make_event(
            db, host, group, title="Member night", starts_at=NOW + timedelta(days=3)
        )
        seed_listing(db, title="Library Story Time")  # NOW + 1 day
        out = nights(db, viewer, kind=None)
        assert [(c["kind"], c["title"]) for c in out] == [
            ("listing", "Library Story Time"),
            ("member_event", "Member night"),
        ]
        shared = {"kind", "id", "title", "starts_at", "ends_at", "venue_label", "city"}
        for card in out:
            assert shared <= set(card)

    def test_listing_cards_carry_attribution_and_no_social_proof(self, db, viewer):
        row = seed_listing(db, title="Library Story Time")
        (card,) = nights(db, viewer, kind="listing")
        assert card["id"] == row["listing_id"]
        assert card["attribution_text"]
        assert card["primary_source_url"].startswith("https://")
        for absent in (
            "friends_going",
            "friends_going_count",
            "going_count",
            "viewer_rsvp_status",
            "group_id",
        ):
            assert absent not in card, absent
        assert "street_address" not in card and "latitude" not in card

    def test_listing_band_gate_still_binds_in_the_composite(self, db, group):
        young = add_member(db, band="age_18_20")
        join(db, group, young)
        seed_listing(db, band="age_21_plus", title="Late show")
        assert nights(db, young, kind="listing") == []

    def test_ghost_viewer_keeps_band_allowed_listings_only(self, db, night):
        ghost = add_member(db, tier=None, trust_row=False)
        seed_listing(db, band="age_16_plus", title="All ages")
        seed_listing(db, band="age_21_plus", title="Late")
        out = nights(db, ghost, kind=None)
        assert [(c["kind"], c["title"]) for c in out] == [("listing", "All ages")]

    def test_listings_are_never_coerced_into_member_events(self, db, viewer):
        seed_listing(db, title="Library Story Time")
        assert db.rows("rsn_events") == []
        assert nights(db, viewer, kind="member_event") == []


class TestEventDetailSocialLayer:
    def test_detail_carries_friends_after_the_visibility_check(
        self, db, group, viewer, night
    ):
        going_friend(db, group, night, viewer, "Priya Nair")
        out = detail(db, viewer, night)
        assert out["id"] == night["id"]
        assert [p["display_name"] for p in out["friends_going"]] == ["Priya Nair"]
        assert out["friends_going_count"] == 1
        assert out["group_name"] == "Denver Hikers"
        assert out["has_ended"] is False

    def test_detail_refuses_before_computing_anything(self, db, group, night):
        outsider = add_member(db)
        with pytest.raises(service.NotFoundError):
            detail(db, outsider, night)
