"""TW-1823 / TW-1824 Twistor Social member surfaces: TDD.

The four backend gaps Sofia's TW-1823 feed audit named, plus the
TW-1824 follow graph the founder's TikTok-shape repost rides:

- the member notifications inbox (rsn_member_notifications — NOT
  the TW-1496 welfare outbox in rsn_notifications): activity on
  a member's posts and groups lands in their inbox; self-activity
  and cross-block activity never do; read state is the member's;
- the public profile read: the public field list only, with the
  restricted shell (blocked pair, banned target, no profile all
  answer like a member who is not there);
- media uploads: extension + declared type + magic signature,
  the messaging posture at social limits (images only, 10 MB),
  minting the media_refs posts already accept;
- follows: member-safe edges, refused across blocks, severed
  both ways when a block lands;
- reposts: a share row pointing at the ROOT original, fanned
  out to the reposter's followers at feed read time, credited
  to the original author with the chain visible, counts on the
  original, undo by the reposter — and fan-out never widens
  access (view access, group scope, and group bans bind at
  repost time and at read time alike).
"""

from __future__ import annotations

import re
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from test_social_core_loop import NOW, FakeDb, add_member, join, make_group

from app.social import models, service

LATER = NOW + timedelta(hours=1)
EVEN_LATER = NOW + timedelta(hours=2)

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPEG_BYTES = b"\xff\xd8\xff\xe0" + b"\x00" * 64


class FakeStorageDb(FakeDb):
    """FakeDb plus the Supabase storage surface the media upload
    uses: from_(bucket).upload(path, file, file_options)."""

    def __init__(self, tables=None):
        super().__init__(tables)
        self.uploaded = []
        self.removed = []
        self.fail_upload = False
        outer = self

        class _Bucket:
            def __init__(self, name):
                self._name = name

            def upload(self, path, file, file_options=None):
                if outer.fail_upload:
                    raise RuntimeError("storage is down")
                outer.uploaded.append((self._name, path, file, file_options))
                return {"path": path}

            def remove(self, paths):
                outer.removed.extend(paths)
                return list(paths)

        class _Storage:
            def from_(self, bucket):
                return _Bucket(bucket)

        self.storage = _Storage()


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
def member(db, group):
    uid = add_member(db)
    join(db, group, uid)
    return uid


def make_post(db, author, grp, **kwargs):
    payload = models.PostCreate(
        group_id=grp["id"] if grp else None,
        body=kwargs.pop("body", "Trail day moved to Sunday, same trailhead."),
        **kwargs,
    )
    return service.create_post(db, author, payload, now=NOW)


def make_profile(db, user_id, name="Jordan Reyes"):
    return service.upsert_my_profile(
        db, user_id, models.ProfileIn(display_name=name, bio="Out most weekends.")
    )


def follow(db, follower, followee, now=NOW):
    return service.follow_member(
        db, follower, models.FollowCreate(user_id=followee), now=now
    )


# ---------------------------------------------------------------------------
# Notifications inbox
# ---------------------------------------------------------------------------


class TestNotifications:
    def test_comment_lands_in_authors_inbox(self, db, host, group, member):
        post = make_post(db, host, group)
        service.create_comment(
            db, member, post["id"], models.CommentCreate(body="In."), now=LATER
        )
        inbox = service.list_member_notifications(db, host)
        comments = [n for n in inbox if n["kind"] == "comment"]
        assert len(comments) == 1
        note = comments[0]
        assert note["post_id"] == post["id"]
        assert note["read"] is False
        assert "commented on your post" in note["text"]
        assert "Denver Hikers" in note["text"]

    def test_reaction_lands_once(self, db, host, group, member):
        post = make_post(db, host, group)
        service.add_reaction(db, member, post["id"], "like", now=LATER)
        service.add_reaction(db, member, post["id"], "like", now=EVEN_LATER)
        inbox = service.list_member_notifications(db, host)
        assert [n["kind"] for n in inbox if n["kind"] == "like"] == ["like"]

    def test_self_activity_never_notifies(self, db, host, group):
        post = make_post(db, host, group)
        service.create_comment(
            db, host, post["id"], models.CommentCreate(body="note to self"), now=LATER
        )
        service.add_reaction(db, host, post["id"], "like", now=LATER)
        assert service.list_member_notifications(db, host) == []

    def test_no_notification_across_a_block(self, db, host, member):
        db.seed(
            "rsn_blocks",
            {"blocker_id": host, "blocked_id": member, "created_at": NOW},
        )
        before = len(db.rows("rsn_member_notifications"))
        out = service._notify_member(
            db, host, member, "comment", "A member commented on your post.", now=NOW
        )
        assert out is None
        assert len(db.rows("rsn_member_notifications")) == before

    def test_group_join_notifies_the_creator(self, db, host, group):
        joiner = add_member(db)
        join(db, group, joiner)
        inbox = service.list_member_notifications(db, host)
        assert [n["kind"] for n in inbox] == ["group"]
        assert "Denver Hikers" in inbox[0]["text"]

    def test_inbox_is_private_and_newest_first(self, db, host, group, member):
        post = make_post(db, host, group)
        service.create_comment(
            db, member, post["id"], models.CommentCreate(body="one"), now=LATER
        )
        service.add_reaction(db, member, post["id"], "like", now=EVEN_LATER)
        inbox = service.list_member_notifications(db, host)
        kinds = [n["kind"] for n in inbox]
        assert kinds[:2] == ["like", "comment"]  # newest first
        # The actor's own inbox stays empty: activity is not theirs.
        assert service.list_member_notifications(db, member) == []

    def test_mark_read_and_mark_all(self, db, host, group, member):
        post = make_post(db, host, group)
        service.create_comment(
            db, member, post["id"], models.CommentCreate(body="one"), now=LATER
        )
        service.add_reaction(db, member, post["id"], "like", now=EVEN_LATER)
        first = service.list_member_notifications(db, host)[0]
        out = service.mark_notification_read(db, host, first["id"], now=EVEN_LATER)
        assert out["read"] is True
        rest = service.mark_all_notifications_read(db, host, now=EVEN_LATER)
        assert all(n["read"] for n in rest)

    def test_marking_another_members_row_is_not_found(self, db, host, group, member):
        post = make_post(db, host, group)
        service.create_comment(
            db, member, post["id"], models.CommentCreate(body="one"), now=LATER
        )
        note_id = service.list_member_notifications(db, host)[0]["id"]
        with pytest.raises(service.NotFoundError):
            service.mark_notification_read(db, member, note_id)

    def test_ghost_has_no_inbox(self, db):
        ghost = add_member(db, tier=None, trust_row=False)
        with pytest.raises(service.ForbiddenError):
            service.list_member_notifications(db, ghost)


# ---------------------------------------------------------------------------
# Public profile read
# ---------------------------------------------------------------------------


class TestPublicProfile:
    def test_public_fields_only(self, db, host, member):
        make_profile(db, member, "Casey Trail")
        out = service.get_public_profile(db, host, member)
        assert out.display_name == "Casey Trail"
        assert out.bio == "Out most weekends."
        assert out.follower_count == 0
        assert out.viewer_following is False
        dumped = out.model_dump()
        # The member's own settings and standing never ride along.
        assert "show_attendance_default" not in dumped
        assert "show_standing_default" not in dumped
        assert "locale" not in dumped

    def test_blocked_pair_answers_not_found_both_ways(self, db, host, member):
        make_profile(db, member)
        make_profile(db, host)
        service.block_member(db, host, models.BlockCreate(user_id=member))
        with pytest.raises(service.NotFoundError):
            service.get_public_profile(db, host, member)
        with pytest.raises(service.NotFoundError):
            service.get_public_profile(db, member, host)

    def test_banned_target_is_not_found(self, db, host):
        banned = add_member(db, banned=True)
        # A banned member cannot upsert a profile through the API,
        # so seed the row the way a pre-ban profile would exist.
        db.seed(
            "rsn_profiles",
            {
                "user_id": banned,
                "display_name": "Ghosted",
                "bio": None,
                "avatar_ref": None,
                "home_metro": "denver",
                "locale": "en",
                "created_at": NOW,
                "updated_at": NOW,
            },
        )
        with pytest.raises(service.NotFoundError):
            service.get_public_profile(db, host, banned)

    def test_member_without_profile_is_not_found(self, db, host, member):
        with pytest.raises(service.NotFoundError):
            service.get_public_profile(db, host, member)

    def test_ghost_viewer_is_refused(self, db, member):
        make_profile(db, member)
        ghost = add_member(db, tier=None, trust_row=False)
        with pytest.raises(service.ForbiddenError):
            service.get_public_profile(db, ghost, member)


# ---------------------------------------------------------------------------
# Follow graph
# ---------------------------------------------------------------------------


class TestFollows:
    def test_follow_lists_and_counts(self, db, host, member):
        make_profile(db, member, "Casey Trail")
        follow(db, host, member)
        following = service.list_following(db, host)
        assert [f["user_id"] for f in following] == [member]
        assert following[0]["display_name"] == "Casey Trail"
        followers = service.list_followers(db, member)
        assert [f["user_id"] for f in followers] == [host]
        profile = service.get_public_profile(db, host, member)
        assert profile.follower_count == 1
        assert profile.viewer_following is True

    def test_follow_notifies_the_followee(self, db, host, member):
        follow(db, host, member)
        inbox = service.list_member_notifications(db, member)
        assert [n["kind"] for n in inbox] == ["follow"]

    def test_follow_is_idempotent(self, db, host, member):
        follow(db, host, member)
        follow(db, host, member, now=LATER)
        assert len(db.rows("rsn_follows")) == 1
        assert len(service.list_member_notifications(db, member)) == 1

    def test_cannot_follow_self(self, db, host):
        with pytest.raises(service.ConflictError):
            follow(db, host, host)

    def test_follow_blocked_or_missing_or_banned_is_not_found(self, db, host, member):
        banned = add_member(db, banned=True)
        with pytest.raises(service.NotFoundError):
            follow(db, host, banned)
        with pytest.raises(service.NotFoundError):
            follow(db, host, uuid4())
        service.block_member(db, host, models.BlockCreate(user_id=member))
        with pytest.raises(service.NotFoundError):
            follow(db, host, member)

    def test_unfollow_is_idempotent(self, db, host, member):
        follow(db, host, member)
        out = service.unfollow_member(db, host, member)
        assert out["following"] is False
        assert service.list_following(db, host) == []
        assert service.unfollow_member(db, host, member)["following"] is False

    def test_block_severs_follows_both_ways(self, db, host, member):
        follow(db, host, member)
        follow(db, member, host)
        service.block_member(db, host, models.BlockCreate(user_id=member))
        assert db.rows("rsn_follows") == []
        assert service.list_following(db, member) == []
        assert service.list_followers(db, member) == []

    def test_ghost_cannot_follow(self, db, member):
        ghost = add_member(db, tier=None, trust_row=False)
        with pytest.raises(service.ForbiddenError):
            follow(db, ghost, member)


# ---------------------------------------------------------------------------
# Reposts with follower fan-out
# ---------------------------------------------------------------------------


class TestReposts:
    def test_repost_fans_out_to_followers(self, db, host, member):
        fan = add_member(db)
        follow(db, fan, member)
        post = make_post(db, host, None, visibility="metro")
        out = service.repost_post(db, member, post["id"], now=LATER)
        assert out["author_id"] == host  # the original author is credited
        assert out["reposted_by_id"] == member  # the chain link is visible
        assert out["repost_count"] == 1
        feed = service.list_feed(db, fan)
        entries = [e for e in feed if e["id"] == post["id"]]
        assert len(entries) == 2  # the original plus the fan-out entry
        repost_entry = [e for e in entries if e["repost_id"] is not None]
        assert len(repost_entry) == 1
        assert repost_entry[0]["reposted_by_id"] == member
        # A member who does not follow the reposter gets no fan-out.
        stranger = add_member(db)
        stranger_feed = service.list_feed(db, stranger)
        assert all(e["repost_id"] is None for e in stranger_feed)

    def test_repost_counts_and_viewer_state(self, db, host, member):
        post = make_post(db, host, None, visibility="metro")
        service.repost_post(db, member, post["id"], now=LATER)
        out = service.get_post(db, member, post["id"])
        assert out["repost_count"] == 1
        assert out["viewer_reposted"] is True
        other = service.get_post(db, host, post["id"])
        assert other["viewer_reposted"] is False

    def test_duplicate_repost_conflicts(self, db, host, member):
        post = make_post(db, host, None, visibility="metro")
        service.repost_post(db, member, post["id"], now=LATER)
        with pytest.raises(service.ConflictError):
            service.repost_post(db, member, post["id"], now=EVEN_LATER)

    def test_undo_repost(self, db, host, member):
        fan = add_member(db)
        follow(db, fan, member)
        post = make_post(db, host, None, visibility="metro")
        service.repost_post(db, member, post["id"], now=LATER)
        out = service.undo_repost(db, member, post["id"], now=EVEN_LATER)
        assert out["repost_count"] == 0
        feed = service.list_feed(db, fan)
        assert all(e["repost_id"] is None for e in feed)
        with pytest.raises(service.NotFoundError):
            service.undo_repost(db, member, post["id"])

    def test_repost_of_repost_resolves_to_root(self, db, host, member):
        third = add_member(db)
        post = make_post(db, host, None, visibility="metro")
        first = service.repost_post(db, member, post["id"], now=LATER)
        second = service.repost_post(db, third, first["repost_id"], now=EVEN_LATER)
        assert second["id"] == post["id"]
        assert second["author_id"] == host
        rows = [r for r in db.rows("rsn_posts") if r.get("repost_of_id")]
        assert {r["repost_of_id"] for r in rows} == {post["id"]}

    def test_repost_notifies_the_author(self, db, host, member):
        post = make_post(db, host, None, visibility="metro")
        service.repost_post(db, member, post["id"], now=LATER)
        inbox = service.list_member_notifications(db, host)
        reposts = [n for n in inbox if n["kind"] == "repost"]
        assert len(reposts) == 1
        assert reposts[0]["post_id"] == post["id"]

    def test_group_banned_member_cannot_repost_group_post(
        self, db, host, group, member
    ):
        post = make_post(db, host, group)
        anchor = f"anchor-{member}"
        db.seed(
            "rsn_bans",
            {
                "identity_anchor_hash": anchor,
                "scope": "group",
                "group_id": group["id"],
                "lifted_at": None,
            },
        )
        # The TW-945 enforcement makes the group's content
        # invisible to the banned member, so the repost answers
        # with the restricted shell — refused either way, and no
        # repost row lands.
        with pytest.raises(service.NotFoundError):
            service.repost_post(db, member, post["id"], now=LATER)
        assert [r for r in db.rows("rsn_posts") if r.get("repost_of_id")] == []

    def test_private_group_post_does_not_fan_out_to_non_members(self, db, host):
        private = make_group(db, host, visibility="private")
        insider = add_member(db)
        join(db, private, insider)  # pending request, not a member
        post = service.create_post(
            db,
            host,
            models.PostCreate(group_id=private["id"], body="Members only."),
            now=NOW,
        )
        # The insider cannot even view it, so reposting is the shell.
        with pytest.raises(service.NotFoundError):
            service.repost_post(db, insider, post["id"], now=LATER)

    def test_block_kills_the_fanout_edge(self, db, host, member):
        fan = add_member(db)
        follow(db, fan, member)
        post = make_post(db, host, None, visibility="metro")
        service.repost_post(db, member, post["id"], now=LATER)
        service.block_member(db, fan, models.BlockCreate(user_id=member))
        feed = service.list_feed(db, fan)
        assert all(e["repost_id"] is None for e in feed)

    def test_ghost_cannot_repost(self, db, host):
        post = make_post(db, host, None, visibility="metro")
        ghost = add_member(db, tier=None, trust_row=False)
        with pytest.raises(service.ForbiddenError):
            service.repost_post(db, ghost, post["id"], now=LATER)


# ---------------------------------------------------------------------------
# Media uploads
# ---------------------------------------------------------------------------


class TestMediaUploads:
    @pytest.fixture()
    def sdb(self):
        return FakeStorageDb()

    @pytest.fixture()
    def uploader(self, sdb):
        return add_member(sdb, standing="regular")

    def _upload(self, db, user_id, **kwargs):
        kwargs.setdefault("filename", "trail.png")
        kwargs.setdefault("file_bytes", PNG_BYTES)
        kwargs.setdefault("content_type", "image/png")
        kwargs.setdefault("public_base_url", "https://example.supabase.co")
        return service.upload_social_media(db, user_id, **kwargs)

    def test_upload_mints_a_renderable_ref(self, sdb, uploader):
        out = self._upload(sdb, uploader)
        assert out["media_ref"].startswith(
            "https://example.supabase.co/storage/v1/object/public/social-media/"
        )
        assert out["media_ref"].endswith(".png")
        assert sdb.uploaded and sdb.uploaded[0][0] == "social-media"
        rows = sdb.rows("rsn_media_uploads")
        assert len(rows) == 1 and rows[0]["user_id"] == uploader

    def test_ref_round_trips_into_a_post(self, sdb):
        author = add_member(sdb, standing="regular")
        out = self._upload(sdb, author)
        post = service.create_post(
            sdb,
            author,
            models.PostCreate(
                body="Proof.", visibility="metro", media_refs=[out["media_ref"]]
            ),
            now=NOW,
        )
        assert post["media_refs"] == [out["media_ref"]]

    def test_bad_signature_is_refused(self, sdb, uploader):
        with pytest.raises(service.ValidationError):
            self._upload(sdb, uploader, file_bytes=b"not a png at all, honestly")
        assert sdb.rows("rsn_media_uploads") == []

    def test_type_mismatch_is_refused(self, sdb, uploader):
        with pytest.raises(service.ValidationError):
            self._upload(sdb, uploader, content_type="image/jpeg")
        with pytest.raises(service.ValidationError):
            self._upload(sdb, uploader, filename="trail.bmp", content_type="image/bmp")

    def test_oversize_and_empty_are_refused(self, sdb, uploader):
        big = PNG_BYTES + b"\x00" * service.SOCIAL_MEDIA_MAX_BYTES
        with pytest.raises(service.ValidationError):
            self._upload(sdb, uploader, file_bytes=big)
        with pytest.raises(service.ValidationError):
            self._upload(sdb, uploader, file_bytes=b"")

    def test_jpeg_upload(self, sdb, uploader):
        out = self._upload(
            sdb,
            uploader,
            filename="summit.jpg",
            file_bytes=JPEG_BYTES,
            content_type="image/jpeg",
        )
        assert out["media_ref"].endswith(".jpg")

    def test_ghost_cannot_upload(self, sdb):
        ghost = add_member(sdb, tier=None, trust_row=False)
        with pytest.raises(service.ForbiddenError):
            self._upload(sdb, ghost)

    def test_storage_outage_is_a_server_fault_not_a_400(self, sdb, uploader):
        # Rosa TW-1823 finding 1: a storage failure must not be
        # dressed as a client-side validation refusal.
        sdb.fail_upload = True
        with pytest.raises(service.SocialError) as excinfo:
            self._upload(sdb, uploader)
        assert not isinstance(excinfo.value, service.ValidationError)
        assert sdb.rows("rsn_media_uploads") == []

    def test_failed_record_removes_the_orphaned_object(
        self, sdb, uploader, monkeypatch
    ):
        # Rosa TW-1823 finding 2: if the upload lands but the
        # rsn_media_uploads insert fails, the object is removed.
        real_insert = service._insert

        def failing_insert(db, table, row):
            if table == "rsn_media_uploads":
                raise RuntimeError("db is down")
            return real_insert(db, table, row)

        monkeypatch.setattr(service, "_insert", failing_insert)
        with pytest.raises(RuntimeError):
            self._upload(sdb, uploader)
        assert len(sdb.uploaded) == 1
        assert sdb.removed == [sdb.uploaded[0][1]]


# ---------------------------------------------------------------------------
# Migration contract (v7)
# ---------------------------------------------------------------------------


class TestMigrationV7:
    @pytest.fixture(scope="class")
    def sql(self):
        path = (
            Path(__file__).resolve().parents[2] / "supabase" / "migration_social_v7.sql"
        )
        assert path.exists(), "supabase/migration_social_v7.sql missing"
        return path.read_text()

    @pytest.mark.parametrize(
        "table",
        ["rsn_follows", "rsn_member_notifications", "rsn_media_uploads"],
    )
    def test_tables_exist_idempotently_with_deny_all(self, sql, table):
        assert f"CREATE TABLE IF NOT EXISTS {table}" in sql
        assert f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY" in sql
        assert f"{table}_deny_all" in sql

    def test_repost_column_and_widened_post_type(self, sql):
        assert "repost_of_id" in sql
        assert "'repost'" in sql

    def test_social_media_bucket(self, sql):
        assert "'social-media'" in sql
        assert "10485760" in sql

    def test_no_welfare_outbox_reuse(self, sql):
        # The inbox is its own table; v7 must not bolt member
        # inbox columns onto the TW-1496 outbox.
        assert not re.search(r"ALTER TABLE rsn_notifications\b", sql), (
            "v7 must not alter rsn_notifications (the welfare outbox)"
        )
