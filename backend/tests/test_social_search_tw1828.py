"""TW-1828 Twistor Social: member search and video media.

Search (GET /social/search?q=) is the read the top-bar search field
calls. Every group in the answer is a filter over a read that
already enforces its own rules, so these tests pin that the rules
still bind on the new read:

- People: home-metro members, public field list only; blocked pairs
  (either direction) and banned members are invisible; ghost-town
  viewers get no people; the viewer is never their own result; bio
  is shown, never searched.
- Groups: hidden groups and group bans bind.
- Nights: band gates bind.
- Refusals: too short, too long, banned viewer.

Video media: the Video format posts a clip, so the upload accepts
mp4 / mov / webm by extension, declared type, and container
signature, under its own 50 MB cap; images keep the 10 MB cap.

Prepared by Twistor Holdings LLC
"""

from __future__ import annotations

from uuid import UUID

import pytest
from test_social_core_loop import (
    NOW,
    FakeDb,
    add_member,
    join,
    make_group,
    seed_listing,
)
from test_social_member_surfaces_tw1823 import FakeStorageDb

from app.social import models, service

PUBLIC_FIELDS = {
    "user_id",
    "display_name",
    "bio",
    "avatar_ref",
    "home_metro",
    "follower_count",
    "following_count",
    "viewer_following",
}


def profile(db, user_id, name, *, metro="denver", bio="Out most weekends."):
    return service.upsert_my_profile(
        db,
        user_id,
        models.ProfileIn(display_name=name, bio=bio, home_metro=metro),
    )


def search(db, viewer, q):
    return service.search_social(db, UUID(viewer), q, now=NOW)


def ban_platform(db, user_id):
    for row in db.rows("vfy_identity_anchors"):
        if row["user_id"] == user_id:
            row["is_banned"] = True


def ban_from_group(db, user_id, group_id):
    db.seed(
        "rsn_bans",
        {
            "identity_anchor_hash": f"anchor-{user_id}",
            "scope": "group",
            "group_id": group_id,
            "lifted_at": None,
        },
    )


@pytest.fixture()
def db():
    return FakeDb()


@pytest.fixture()
def viewer(db):
    uid = add_member(db, standing="regular")
    profile(db, uid, "Viewer Vega")
    return uid


@pytest.fixture()
def maya(db):
    uid = add_member(db, standing="regular")
    profile(db, uid, "Maya Torres", bio="LoHi block captain")
    return uid


class TestPeople:
    def test_finds_a_metro_member_by_name_in_public_fields_only(self, db, viewer, maya):
        out = search(db, viewer, "maya")
        assert [p["display_name"] for p in out["people"]] == ["Maya Torres"]
        assert set(out["people"][0]) == PUBLIC_FIELDS

    def test_match_is_case_insensitive_substring(self, db, viewer, maya):
        assert len(search(db, viewer, "TORR")["people"]) == 1

    def test_viewer_is_never_their_own_result(self, db, viewer):
        assert search(db, viewer, "vega")["people"] == []

    def test_bio_is_not_searched(self, db, viewer, maya):
        assert search(db, viewer, "captain")["people"] == []

    def test_other_metro_is_not_in_people(self, db, viewer):
        far = add_member(db)
        profile(db, far, "Maya Faraway", metro="boulder")
        assert search(db, viewer, "maya")["people"] == []

    def test_blocked_by_viewer_is_invisible(self, db, viewer, maya):
        service.block_member(db, viewer, models.BlockCreate(user_id=maya))
        assert search(db, viewer, "maya")["people"] == []

    def test_viewer_blocked_by_target_is_invisible(self, db, viewer, maya):
        service.block_member(db, maya, models.BlockCreate(user_id=viewer))
        assert search(db, viewer, "maya")["people"] == []

    def test_banned_member_is_invisible(self, db, viewer, maya):
        ban_platform(db, maya)
        assert search(db, viewer, "maya")["people"] == []

    def test_ghost_viewer_gets_no_people(self, db, maya):
        ghost = add_member(db, tier=None, trust_row=False)
        assert search(db, ghost, "maya")["people"] == []


class TestGroupsAndNights:
    def test_public_group_matches_by_name(self, db, viewer, maya):
        make_group(db, maya)
        names = [g["name"] for g in search(db, viewer, "hikers")["groups"]]
        assert names == ["Denver Hikers"]

    def test_hidden_group_is_invisible_to_non_members(self, db, viewer, maya):
        make_group(db, maya, visibility="hidden")
        assert search(db, viewer, "hikers")["groups"] == []

    def test_hidden_group_is_visible_to_active_members(self, db, viewer, maya):
        group = make_group(db, maya, visibility="hidden")
        db.seed(
            "rsn_group_memberships",
            {
                "group_id": group["id"],
                "user_id": viewer,
                "role": "member",
                "status": "active",
            },
        )
        assert len(search(db, viewer, "hikers")["groups"]) == 1

    def test_group_ban_hides_the_group(self, db, viewer, maya):
        group = make_group(db, maya)
        join(db, group, viewer)
        ban_from_group(db, viewer, group["id"])
        assert search(db, viewer, "hikers")["groups"] == []

    def test_group_owned_by_a_blocked_member_is_invisible(self, db, viewer, maya):
        make_group(db, maya)
        service.block_member(db, viewer, models.BlockCreate(user_id=maya))
        assert search(db, viewer, "hikers")["groups"] == []

    def test_night_matches_title_and_venue_with_attribution(self, db, viewer):
        seed_listing(db, title="Library Story Time")
        by_title = search(db, viewer, "story")["nights"]
        by_venue = search(db, viewer, "public library")["nights"]
        assert [n["title"] for n in by_title] == ["Library Story Time"]
        assert by_venue == by_title
        assert by_title[0]["attribution_text"]
        assert "street_address" not in by_title[0]
        assert "latitude" not in by_title[0]

    def test_band_gate_binds_on_nights(self, db):
        teen = add_member(db, band="age_16_17")
        profile(db, teen, "Teen Member")
        seed_listing(db, band="age_21_plus", title="Late Show")
        assert search(db, teen, "late show")["nights"] == []


class TestRefusals:
    def test_too_short_is_a_validation_error(self, db, viewer):
        with pytest.raises(service.ValidationError):
            search(db, viewer, " a ")

    def test_too_long_is_a_validation_error(self, db, viewer):
        with pytest.raises(service.ValidationError):
            search(db, viewer, "x" * (service.SEARCH_MAX_CHARS + 1))

    def test_banned_viewer_is_refused(self, db, viewer, maya):
        ban_platform(db, viewer)
        with pytest.raises(service.ForbiddenError):
            search(db, viewer, "maya")

    def test_empty_result_is_three_empty_lists(self, db, viewer):
        out = search(db, viewer, "zzzz")
        assert out["people"] == [] and out["groups"] == [] and out["nights"] == []


# ---------------------------------------------------------------------------
# Video media uploads
# ---------------------------------------------------------------------------

MP4_BYTES = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64
WEBM_BYTES = b"\x1a\x45\xdf\xa3" + b"\x00" * 64


@pytest.fixture()
def sdb():
    return FakeStorageDb()


def upload(sdb, uid, name, data, ctype):
    return service.upload_social_media(
        sdb,
        UUID(uid),
        filename=name,
        file_bytes=data,
        content_type=ctype,
        public_base_url="https://media.invalid",
        now=NOW,
    )


class TestVideoUploads:
    def test_mp4_mints_a_video_ref(self, sdb):
        uid = add_member(sdb)
        out = upload(sdb, uid, "ride.mp4", MP4_BYTES, "video/mp4")
        assert out["content_type"] == "video/mp4"
        assert out["ref"].endswith(".mp4")
        assert sdb.uploaded[0][3]["content-type"] == "video/mp4"

    def test_webm_and_mov_are_accepted(self, sdb):
        uid = add_member(sdb)
        assert upload(sdb, uid, "a.webm", WEBM_BYTES, "video/webm")["ref"]
        assert upload(sdb, uid, "b.mov", MP4_BYTES, "video/quicktime")["ref"]

    def test_bad_video_signature_is_refused(self, sdb):
        uid = add_member(sdb)
        with pytest.raises(service.ValidationError, match="video signature"):
            upload(sdb, uid, "fake.mp4", b"not a video at all" * 4, "video/mp4")
        assert sdb.uploaded == []

    def test_video_type_mismatch_is_refused(self, sdb):
        uid = add_member(sdb)
        with pytest.raises(service.ValidationError):
            upload(sdb, uid, "ride.mp4", MP4_BYTES, "image/png")

    def test_video_over_cap_is_refused(self, sdb):
        uid = add_member(sdb)
        big = MP4_BYTES + b"\x00" * service.SOCIAL_VIDEO_MAX_BYTES
        with pytest.raises(service.ValidationError, match="50 MB"):
            upload(sdb, uid, "big.mp4", big, "video/mp4")

    def test_image_cap_is_unchanged(self, sdb):
        uid = add_member(sdb)
        big = b"\x89PNG\r\n\x1a\n" + b"\x00" * service.SOCIAL_MEDIA_MAX_BYTES
        with pytest.raises(service.ValidationError, match="10 MB"):
            upload(sdb, uid, "big.png", big, "image/png")

    def test_read_cap_covers_the_largest_limit(self):
        assert service.SOCIAL_UPLOAD_READ_CAP == service.SOCIAL_VIDEO_MAX_BYTES + 1

    def test_ghost_cannot_upload_video(self, sdb):
        ghost = add_member(sdb, tier=None, trust_row=False)
        with pytest.raises(service.ForbiddenError):
            upload(sdb, ghost, "ride.mp4", MP4_BYTES, "video/mp4")

    def test_video_ref_round_trips_into_a_post(self, sdb):
        uid = add_member(sdb)
        ref = upload(sdb, uid, "ride.mp4", MP4_BYTES, "video/mp4")["ref"]
        post = service.create_post(
            sdb,
            uid,
            models.PostCreate(body="Night ride", media_refs=[ref], visibility="metro"),
            now=NOW,
        )
        assert post["media_refs"] == [ref]


class TestMigrationV9:
    def test_bucket_admits_video_and_stays_file_only(self):
        from pathlib import Path

        sql = (
            Path(__file__).resolve().parents[2] / "supabase" / "migration_social_v9.sql"
        ).read_text()
        assert "FILE ONLY" in sql
        for mime in ("video/mp4", "video/quicktime", "video/webm", "image/png"):
            assert mime in sql
        assert "52428800" in sql
        assert "DROP" not in sql.upper()


# ---------------------------------------------------------------------------
# Listings readiness: ended nights drop off, soonest first
# ---------------------------------------------------------------------------


class TestListingsReadiness:
    def _seed(self, db, title, starts, ends):
        row = seed_listing(db, title=title)
        row["starts_at"] = starts
        row["ends_at"] = ends
        return row

    def test_ended_listing_drops_off_and_order_is_soonest_first(self, db, viewer):
        from datetime import timedelta

        self._seed(
            db, "Later", NOW + timedelta(days=2), NOW + timedelta(days=2, hours=2)
        )
        self._seed(db, "Over", NOW - timedelta(days=1), NOW - timedelta(hours=20))
        self._seed(db, "Soon", NOW + timedelta(hours=3), NOW + timedelta(hours=5))
        self._seed(db, "Happening", NOW - timedelta(hours=1), NOW + timedelta(hours=1))
        titles = [c["title"] for c in service.list_listings(db, viewer, now=NOW)]
        assert titles == ["Happening", "Soon", "Later"]

    def test_no_end_time_counts_as_over_after_the_default_span(self, db, viewer):
        from datetime import timedelta

        self._seed(db, "Old", NOW - timedelta(hours=7), None)
        self._seed(db, "Recent", NOW - timedelta(hours=5), None)
        titles = [c["title"] for c in service.list_listings(db, viewer, now=NOW)]
        assert titles == ["Recent"]

    def test_direct_read_still_resolves_an_ended_listing(self, db, viewer):
        from datetime import timedelta

        row = self._seed(db, "Over", NOW - timedelta(days=1), NOW - timedelta(hours=20))
        card = service.get_listing(db, viewer, row["listing_id"], now=NOW)
        assert card["title"] == "Over"
        assert card["attribution_text"]
