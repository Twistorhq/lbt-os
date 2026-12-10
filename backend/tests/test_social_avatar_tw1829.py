"""TW-1829 Twistor Social profile pictures: TDD.

The founder's shape, Twitter's: members add and change a
profile picture, and setting a new one posts it — the feed
shows the member got a new profile pic.

- the set: one call takes image bytes through the media
  pipeline's validation family (extension + declared type +
  magic signature, images only, 10 MB), stores them through
  the same pipeline, and points the profile's avatar_ref at
  the new ref; the member's own read and the public profile
  read both serve the new picture;
- the announcement: first set and every change write a feed
  post of post_type 'profile_picture' in the member's name
  carrying the picture, a normal post for reactions, comments,
  and repost fan-out;
- sameness is content, not ceremony: setting the identical
  bytes again stores nothing and posts nothing; clearing the
  picture never posts;
- refusals: no profile yet, a banned or unverified member,
  and every bad-bytes case the media upload refuses.
"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from test_social_core_loop import NOW, add_member
from test_social_member_surfaces_tw1823 import FakeStorageDb

from app.social import models, service

LATER = NOW + timedelta(hours=1)
EVEN_LATER = NOW + timedelta(hours=2)

BASE = "https://example.supabase.co"
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
OTHER_PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x01" * 64
JPEG_BYTES = b"\xff\xd8\xff\xe0" + b"\x00" * 64

REPO_ROOT = Path(__file__).resolve().parents[2]
V8_SQL_PATH = REPO_ROOT / "supabase" / "migration_social_v8.sql"


@pytest.fixture()
def sdb():
    return FakeStorageDb()


@pytest.fixture()
def member(sdb):
    uid = add_member(sdb)
    service.upsert_my_profile(
        sdb, uid, models.ProfileIn(display_name="Maya Torres", home_metro="denver")
    )
    return uid


def set_avatar(sdb, uid, *, name="pic.png", data=PNG_BYTES, ctype="image/png", now=NOW):
    return service.set_profile_avatar(
        sdb,
        uid,
        filename=name,
        file_bytes=data,
        content_type=ctype,
        public_base_url=BASE,
        now=now,
    )


def avatar_posts(sdb, uid):
    return [
        row
        for row in sdb.rows("rsn_posts")
        if row["author_id"] == str(uid) and row["post_type"] == "profile_picture"
    ]


# ---------------------------------------------------------------------------
# The set: profile updated, picture served everywhere
# ---------------------------------------------------------------------------


class TestSetAvatar:
    def test_first_set_updates_profile_and_posts(self, sdb, member):
        out = set_avatar(sdb, member)
        assert out["avatar_changed"] is True
        ref = out["profile"].avatar_ref
        assert ref is not None
        assert ref.startswith(f"{BASE}/storage/v1/object/public/social-media/{member}/")
        assert out["profile"].display_name == "Maya Torres"
        post = out["announcement_post"]
        assert post is not None
        assert post["post_type"] == "profile_picture"
        assert post["author_id"] == str(member)
        assert post["media_refs"] == [ref]
        assert post["group_id"] is None
        assert post["visibility"] == "metro"

    def test_picture_stored_through_the_media_pipeline(self, sdb, member):
        set_avatar(sdb, member)
        assert len(sdb.uploaded) == 1
        bucket, path, data, _opts = sdb.uploaded[0]
        assert bucket == "social-media"
        assert data == PNG_BYTES
        uploads = sdb.rows("rsn_media_uploads")
        assert len(uploads) == 1
        assert uploads[0]["storage_path"] == path
        assert uploads[0]["content_sha256"] is not None

    def test_own_and_public_reads_serve_the_new_picture(self, sdb, member):
        viewer = add_member(sdb)
        service.upsert_my_profile(
            sdb, viewer, models.ProfileIn(display_name="Deshawn Carter")
        )
        out = set_avatar(sdb, member)
        mine = service.get_my_profile(sdb, member)
        assert mine.avatar_ref == out["profile"].avatar_ref
        public = service.get_public_profile(sdb, viewer, member)
        assert public.avatar_ref == out["profile"].avatar_ref

    def test_announcement_lands_in_feeds(self, sdb, member):
        other = add_member(sdb)
        service.upsert_my_profile(
            sdb, other, models.ProfileIn(display_name="Priya Nair")
        )
        out = set_avatar(sdb, member)
        post_id = out["announcement_post"]["id"]
        author_feed = service.list_feed(sdb, member, now=LATER)
        assert post_id in [p["id"] for p in author_feed]
        other_feed = service.list_feed(sdb, other, now=LATER)
        entry = next(p for p in other_feed if p["id"] == post_id)
        assert entry["post_type"] == "profile_picture"
        assert entry["media_refs"] == [out["profile"].avatar_ref]


# ---------------------------------------------------------------------------
# Changes, sameness, clearing
# ---------------------------------------------------------------------------


class TestChangeAndSame:
    def test_change_posts_again_and_serves_the_new_ref(self, sdb, member):
        first = set_avatar(sdb, member, now=NOW)
        second = set_avatar(
            sdb, member, name="new.jpg", data=JPEG_BYTES, ctype="image/jpeg", now=LATER
        )
        assert second["avatar_changed"] is True
        assert second["profile"].avatar_ref != first["profile"].avatar_ref
        assert second["announcement_post"]["media_refs"] == [
            second["profile"].avatar_ref
        ]
        assert len(avatar_posts(sdb, member)) == 2
        public = service.get_public_profile(sdb, member, member)
        assert public.avatar_ref == second["profile"].avatar_ref

    def test_same_picture_again_posts_nothing(self, sdb, member):
        first = set_avatar(sdb, member, now=NOW)
        again = set_avatar(sdb, member, now=LATER)
        assert again["avatar_changed"] is False
        assert again["announcement_post"] is None
        assert again["profile"].avatar_ref == first["profile"].avatar_ref
        # Nothing new was stored and no second post exists.
        assert len(sdb.uploaded) == 1
        assert len(avatar_posts(sdb, member)) == 1

    def test_same_bytes_under_a_new_name_still_posts_nothing(self, sdb, member):
        set_avatar(sdb, member, now=NOW)
        again = set_avatar(sdb, member, name="renamed.png", now=LATER)
        assert again["avatar_changed"] is False
        assert len(avatar_posts(sdb, member)) == 1

    def test_clear_removes_the_picture_and_posts_nothing(self, sdb, member):
        set_avatar(sdb, member, now=NOW)
        out = service.clear_profile_avatar(sdb, member, now=LATER)
        assert out["avatar_changed"] is True
        assert out["profile"].avatar_ref is None
        assert out["announcement_post"] is None
        assert len(avatar_posts(sdb, member)) == 1
        # Clearing again is a no-op success.
        out = service.clear_profile_avatar(sdb, member, now=EVEN_LATER)
        assert out["avatar_changed"] is False
        assert len(avatar_posts(sdb, member)) == 1

    def test_set_after_clear_posts_again(self, sdb, member):
        set_avatar(sdb, member, now=NOW)
        service.clear_profile_avatar(sdb, member, now=LATER)
        out = set_avatar(sdb, member, now=EVEN_LATER)
        assert out["avatar_changed"] is True
        assert out["announcement_post"] is not None
        assert len(avatar_posts(sdb, member)) == 2


# ---------------------------------------------------------------------------
# Dedupe edges (Rosa's TW-1829 gate nit): sameness can only be
# proven for a picture the pipeline minted for THIS member with
# a recorded hash; every other shape counts as a change.
# ---------------------------------------------------------------------------


class TestDedupeEdges:
    def test_avatar_set_outside_the_pipeline_counts_as_a_change(self, sdb, member):
        # The profile PUT accepts an avatar_ref directly; no
        # upload row stands behind it, so no hash can prove the
        # new bytes are the same picture.
        service.upsert_my_profile(
            sdb,
            member,
            models.ProfileIn(
                display_name="Maya Torres",
                avatar_ref="https://cdn.example.com/old-pic.png",
            ),
        )
        out = set_avatar(sdb, member, now=LATER)
        assert out["avatar_changed"] is True
        assert out["announcement_post"] is not None
        assert len(avatar_posts(sdb, member)) == 1

    def test_unhashed_upload_row_counts_as_a_change(self, sdb, member):
        # A ref minted before hashes were recorded: the row
        # exists, its hash is NULL, sameness is unprovable.
        path = f"{member}/legacy.png"
        sdb.seed(
            "rsn_media_uploads",
            {
                "id": str(uuid4()),
                "user_id": str(member),
                "storage_path": path,
                "content_type": "image/png",
                "file_size": len(PNG_BYTES),
                "content_sha256": None,
                "created_at": NOW,
            },
        )
        service.upsert_my_profile(
            sdb,
            member,
            models.ProfileIn(
                display_name="Maya Torres",
                avatar_ref=f"{BASE}/storage/v1/object/public/social-media/{path}",
            ),
        )
        out = set_avatar(sdb, member, now=LATER)
        assert out["avatar_changed"] is True
        assert out["announcement_post"] is not None

    def test_another_members_identical_upload_proves_nothing(self, sdb, member):
        # Cross-member isolation: the other member's upload of
        # the identical bytes carries the matching hash, but the
        # dedupe only reads the setter's own upload rows.
        other = add_member(sdb)
        theirs = service.upload_social_media(
            sdb,
            other,
            filename="pic.png",
            file_bytes=PNG_BYTES,
            content_type="image/png",
            public_base_url=BASE,
            now=NOW,
        )
        service.upsert_my_profile(
            sdb,
            member,
            models.ProfileIn(
                display_name="Maya Torres", avatar_ref=theirs["media_ref"]
            ),
        )
        out = set_avatar(sdb, member, now=LATER)
        assert out["avatar_changed"] is True
        assert out["announcement_post"] is not None


# ---------------------------------------------------------------------------
# The announcement is a normal post
# ---------------------------------------------------------------------------


class TestAnnouncementIsANormalPost:
    def test_reactions_and_comments_land_on_it(self, sdb, member):
        other = add_member(sdb)
        service.upsert_my_profile(
            sdb, other, models.ProfileIn(display_name="Tomas Rivera")
        )
        post = set_avatar(sdb, member)["announcement_post"]
        service.add_reaction(sdb, other, UUID(post["id"]), "like", now=LATER)
        service.create_comment(
            sdb,
            other,
            UUID(post["id"]),
            models.CommentCreate(body="New look suits you."),
            now=LATER,
        )
        read = service.get_post(sdb, other, UUID(post["id"]), now=LATER)
        assert read["reaction_counts"]["like"] == 1
        assert read["comment_count"] == 1

    def test_repost_fans_out_to_followers(self, sdb, member):
        follower = add_member(sdb)
        service.upsert_my_profile(
            sdb, follower, models.ProfileIn(display_name="Blair Thompson")
        )
        post = set_avatar(sdb, member)["announcement_post"]
        service.follow_member(
            sdb, follower, models.FollowCreate(user_id=member), now=LATER
        )
        service.repost_post(sdb, follower, UUID(post["id"]), now=LATER)
        feed = service.list_feed(sdb, follower, now=EVEN_LATER)
        entry = next(p for p in feed if p["id"] == post["id"])
        assert entry["repost_count"] == 1
        assert entry["viewer_reposted"] is True


# ---------------------------------------------------------------------------
# Refusals
# ---------------------------------------------------------------------------


class TestRefusals:
    def test_no_profile_yet(self, sdb):
        uid = add_member(sdb)
        with pytest.raises(service.NotFoundError):
            set_avatar(sdb, uid)
        with pytest.raises(service.NotFoundError):
            service.clear_profile_avatar(sdb, uid)

    def test_unverified_member_has_no_voice(self, sdb):
        uid = add_member(sdb, status="pending")
        with pytest.raises(service.ForbiddenError):
            set_avatar(sdb, uid)

    def test_banned_member_refused(self, sdb):
        uid = add_member(sdb, banned=True)
        with pytest.raises(service.ForbiddenError):
            set_avatar(sdb, uid)

    @pytest.mark.parametrize(
        "name,data,ctype",
        [
            ("pic.png", b"", "image/png"),
            ("pic.bmp", PNG_BYTES, "image/bmp"),
            ("pic.png", PNG_BYTES, "image/jpeg"),
            ("pic.png", JPEG_BYTES, "image/png"),
            ("pic.mp4", PNG_BYTES, "video/mp4"),
        ],
    )
    def test_bad_bytes_refused_like_the_media_upload(
        self, sdb, member, name, data, ctype
    ):
        with pytest.raises(service.ValidationError):
            set_avatar(sdb, member, name=name, data=data, ctype=ctype)
        # A refused picture changes nothing and posts nothing.
        assert service.get_my_profile(sdb, member).avatar_ref is None
        assert avatar_posts(sdb, member) == []
        assert sdb.uploaded == []

    def test_oversize_refused(self, sdb, member):
        big = PNG_BYTES + b"\x00" * service.SOCIAL_MEDIA_MAX_BYTES
        with pytest.raises(service.ValidationError):
            set_avatar(sdb, member, data=big)

    def test_storage_outage_is_a_server_fault(self, sdb, member):
        sdb.fail_upload = True
        with pytest.raises(service.SocialError) as excinfo:
            set_avatar(sdb, member)
        assert not isinstance(
            excinfo.value,
            (
                service.ValidationError,
                service.ForbiddenError,
                service.NotFoundError,
                service.ConflictError,
            ),
        )
        assert service.get_my_profile(sdb, member).avatar_ref is None
        assert avatar_posts(sdb, member) == []

    def test_member_cannot_mint_the_type_directly(self, sdb, member):
        with pytest.raises(service.ForbiddenError):
            service.create_post(
                sdb,
                member,
                models.PostCreate(
                    body="New profile picture",
                    post_type="profile_picture",
                    visibility="metro",
                ),
                now=NOW,
            )


# ---------------------------------------------------------------------------
# The pipeline regression and the migration file
# ---------------------------------------------------------------------------


class TestPipelineAndMigration:
    def test_media_upload_shape_unchanged_and_hash_recorded(self, sdb, member):
        out = service.upload_social_media(
            sdb,
            member,
            filename="pic.png",
            file_bytes=PNG_BYTES,
            content_type="image/png",
            public_base_url=BASE,
            now=NOW,
        )
        assert set(out) == {
            "id",
            "ref",
            "media_ref",
            "url",
            "content_type",
            "file_size",
        }
        assert out["ref"] == out["media_ref"] == out["url"]
        uploads = sdb.rows("rsn_media_uploads")
        assert len(uploads) == 1
        assert uploads[0]["content_sha256"] is not None

    def test_v8_widens_post_type_and_adds_the_hash_column(self):
        assert V8_SQL_PATH.exists(), "supabase/migration_social_v8.sql missing"
        sql = V8_SQL_PATH.read_text()
        assert "'profile_picture'" in sql
        assert "rsn_posts_post_type_check" in sql
        assert "content_sha256" in sql
        assert "FILE ONLY" in sql
