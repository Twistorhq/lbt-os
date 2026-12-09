"""TW-1825 Twistor Social local demo: the demo app contract.

- The demo app factory refuses to build without SOCIAL_DEMO=1.
- The demo routes exist only in the demo app: the production
  social router carries no demo route, and app.main never
  references the demo module.
- Over HTTP through the REAL router and service: the seeded
  Denver metro serves a feed with all three post formats,
  members switch via the demo session header, and the member
  loop (post, like, comment, follow, repost fan-out,
  notifications, listings) works end to end.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

os.environ["SOCIAL_DEMO"] = "1"

from app.social import demo as demo_mod  # noqa: E402
from app.social import router as social_router  # noqa: E402

BASE = "/api/v1/social"


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setenv("SOCIAL_DEMO", "1")
    return TestClient(demo_mod.build_demo_app())


@pytest.fixture()
def members(client):
    resp = client.get(f"{BASE}/demo/members")
    assert resp.status_code == 200
    return resp.json()


def as_member(client, member_id):
    return {"headers": {demo_mod.DEMO_HEADER: member_id}}


class TestFlagFence:
    def test_factory_refuses_without_flag(self, monkeypatch):
        monkeypatch.delenv("SOCIAL_DEMO", raising=False)
        with pytest.raises(RuntimeError):
            demo_mod.build_demo_app()

    def test_demo_route_not_on_production_router(self):
        paths = {r.path for r in social_router.router.routes}
        assert not any("demo" in p for p in paths)

    def test_main_never_imports_demo(self):
        main_src = (Path(__file__).parent.parent / "app" / "main.py").read_text()
        assert "social.demo" not in main_src
        assert "social import demo" not in main_src


class TestSeededWorld:
    def test_members_switcher_list(self, members):
        assert len(members) == 4
        assert all(m["home_metro"] == "denver" for m in members)
        assert all(m["user_id"] and m["display_name"] for m in members)

    def test_unknown_demo_member_is_401(self, client):
        resp = client.get(f"{BASE}/feed", headers={demo_mod.DEMO_HEADER: "nope"})
        assert resp.status_code == 401

    def test_feed_has_all_three_formats(self, client, members):
        feed = client.get(f"{BASE}/feed", **as_member(client, members[0]["user_id"]))
        assert feed.status_code == 200
        posts = feed.json()
        bodies = " ".join(p.get("body") or "" for p in posts)
        assert "Coffee line" in bodies  # the quick post
        assert "alley cleanup is DONE" in bodies  # the long update
        video_refs = [
            ref
            for p in posts
            for ref in (p.get("media_refs") or [])
            if ref.endswith(".mp4")
        ]
        assert video_refs, "seeded video post must carry a playable clip ref"

    def test_demo_clip_serves(self, client):
        resp = client.get("/demo-media/denver-night-ride.mp4")
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("video/")

    def test_listings_carry_attribution(self, client, members):
        resp = client.get(f"{BASE}/listings", **as_member(client, members[0]["user_id"]))
        assert resp.status_code == 200
        listings = resp.json()
        assert len(listings) >= 2
        assert all(item.get("attribution_text") for item in listings)


class TestMemberLoopOverHttp:
    def test_post_like_comment_follow_repost_notifications(self, client, members):
        maya, deshawn, priya, tomas = (m["user_id"] for m in members)

        # Post as Deshawn (metro).
        created = client.post(
            f"{BASE}/posts",
            json={"body": "Demo-night post: who is out near LoHi?", "visibility": "metro"},
            **as_member(client, deshawn),
        )
        assert created.status_code in (200, 201), created.text
        post_id = created.json()["id"]

        # Like + comment as Maya.
        like = client.post(
            f"{BASE}/posts/{post_id}/reactions",
            json={"kind": "like"},
            **as_member(client, maya),
        )
        assert like.status_code in (200, 201), like.text
        comment = client.post(
            f"{BASE}/posts/{post_id}/comments",
            json={"body": "We are, heading out at nine."},
            **as_member(client, maya),
        )
        assert comment.status_code in (200, 201), comment.text

        # Deshawn's inbox carries the activity.
        inbox = client.get(f"{BASE}/notifications", **as_member(client, deshawn))
        assert inbox.status_code == 200
        kinds = {n.get("kind") for n in inbox.json()}
        assert "like" in kinds or "reaction" in kinds
        assert "comment" in kinds

        # Tomás follows Deshawn, then Priya reposts Deshawn's post;
        # Maya already follows Priya, so the repost lands on Maya's
        # feed with the chain visible.
        follow = client.post(
            f"{BASE}/follows", json={"user_id": deshawn}, **as_member(client, tomas)
        )
        assert follow.status_code in (200, 201), follow.text

        repost = client.post(
            f"{BASE}/posts/{post_id}/repost", **as_member(client, priya)
        )
        assert repost.status_code in (200, 201), repost.text

        maya_feed = client.get(f"{BASE}/feed", **as_member(client, maya))
        assert maya_feed.status_code == 200
        entries = maya_feed.json()
        fanned = [
            e for e in entries if e.get("reposted_by_id") == priya and e.get("id") == post_id
        ]
        assert fanned, "repost must fan out to the reposter's follower's feed"

        # The video surface feed serves the seeded clip post.
        video_feed = client.get(f"{BASE}/feed", **as_member(client, tomas))
        refs = [
            ref
            for p in video_feed.json()
            for ref in (p.get("media_refs") or [])
            if ref.endswith(".mp4")
        ]
        assert refs
