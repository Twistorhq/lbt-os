"""TW-1824 contract reconciliation: TDD.

Sofia's post-merge live-path check against the merged backend
found two backend-side seams, fixed here:

- the local member directory: the client reads GET
  /social/profiles/local, but no such route existed, so the
  literal "local" segment fell into /profiles/{user_id} and
  failed UUID validation with a 422 the client could not type
  as not-live. The directory now exists, registered BEFORE the
  {user_id} route, serving the viewer's home metro in the same
  public field list and under the same restricted shell as the
  single profile read;
- the media upload response: the endpoint returned
  {media_ref, url} but the client reads response.data.ref, so
  the composer's attach threw off-contract. The response now
  carries "ref" as an alias of media_ref (additive: media_ref
  and url are unchanged).
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from test_social_core_loop import NOW, FakeDb, add_member
from test_social_member_surfaces_tw1823 import PNG_BYTES, FakeStorageDb

from app.database import get_db
from app.limiter import limiter
from app.social import models, service
from app.social import router as social_router


@pytest.fixture()
def db():
    return FakeDb()


def make_profile(db, user_id, name="Jordan Reyes", metro="denver"):
    return service.upsert_my_profile(
        db,
        user_id,
        models.ProfileIn(display_name=name, bio="Out most weekends.", home_metro=metro),
    )


def seed_banned_profile(db, user_id, name="Ghosted", metro="denver"):
    # A banned member cannot upsert through the API; seed the row
    # the way a pre-ban profile would exist (the TW-1823 pattern).
    db.seed(
        "rsn_profiles",
        {
            "user_id": user_id,
            "display_name": name,
            "bio": None,
            "avatar_ref": None,
            "home_metro": metro,
            "locale": "en",
            "created_at": NOW,
            "updated_at": NOW,
        },
    )


# ---------------------------------------------------------------------------
# The local directory, service level
# ---------------------------------------------------------------------------


class TestLocalDirectory:
    def test_lists_home_metro_members_public_fields_only(self, db):
        viewer = add_member(db)
        casey = add_member(db)
        far = add_member(db)
        make_profile(db, viewer, "Jordan Reyes")
        make_profile(db, casey, "Casey Trail")
        make_profile(db, far, "Far Away", metro="phoenix")
        out = service.list_local_profiles(db, viewer)
        assert [p.display_name for p in out] == ["Casey Trail"]
        dumped = out[0].model_dump()
        assert dumped["home_metro"] == "denver"
        assert dumped["follower_count"] == 0
        assert dumped["viewer_following"] is False
        # The member's own settings and standing never ride along.
        assert "show_attendance_default" not in dumped
        assert "locale" not in dumped

    def test_viewer_is_never_their_own_entry(self, db):
        viewer = add_member(db)
        make_profile(db, viewer)
        assert service.list_local_profiles(db, viewer) == []

    def test_follow_state_and_counts_ride_along(self, db):
        viewer = add_member(db)
        casey = add_member(db)
        make_profile(db, viewer)
        make_profile(db, casey, "Casey Trail")
        service.follow_member(db, viewer, models.FollowCreate(user_id=casey))
        out = service.list_local_profiles(db, viewer)
        assert len(out) == 1
        assert out[0].viewer_following is True
        assert out[0].follower_count == 1

    def test_blocked_pair_is_absent_both_ways(self, db):
        viewer = add_member(db)
        other = add_member(db)
        make_profile(db, viewer)
        make_profile(db, other, "Blocked One")
        service.block_member(db, viewer, models.BlockCreate(user_id=other))
        assert service.list_local_profiles(db, viewer) == []
        assert service.list_local_profiles(db, other) == []

    def test_banned_member_is_absent(self, db):
        viewer = add_member(db)
        banned = add_member(db, banned=True)
        make_profile(db, viewer)
        seed_banned_profile(db, banned)
        assert service.list_local_profiles(db, viewer) == []

    def test_viewer_without_profile_or_metro_gets_the_empty_list(self, db):
        no_profile = add_member(db)
        assert service.list_local_profiles(db, no_profile) == []
        no_metro = add_member(db)
        make_profile(db, no_metro, metro=None)
        assert service.list_local_profiles(db, no_metro) == []

    def test_ghost_viewer_is_refused(self, db):
        ghost = add_member(db, tier=None, trust_row=False)
        with pytest.raises(service.ForbiddenError):
            service.list_local_profiles(db, ghost)

    def test_banned_viewer_is_refused(self, db):
        banned = add_member(db, banned=True)
        with pytest.raises(service.ForbiddenError):
            service.list_local_profiles(db, banned)


# ---------------------------------------------------------------------------
# Route order and the live paths, router level
# ---------------------------------------------------------------------------


def _build_client(db, viewer_id):
    app = FastAPI()
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
    app.include_router(social_router.router, prefix="/api/v1")
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[social_router._verified_claims] = lambda: {
        "sub": str(viewer_id)
    }
    return TestClient(app)


class TestLocalRouteOrder:
    def test_local_is_registered_before_the_id_route(self):
        paths = [
            route.path
            for route in social_router.router.routes
            if "GET" in (getattr(route, "methods", None) or set())
        ]
        assert "/social/profiles/local" in paths
        assert paths.index("/social/profiles/local") < paths.index(
            "/social/profiles/{user_id}"
        )

    def test_local_segment_serves_the_directory_not_a_422(self, db):
        viewer = add_member(db)
        casey = add_member(db)
        make_profile(db, viewer, "Jordan Reyes")
        make_profile(db, casey, "Casey Trail")
        client = _build_client(db, viewer)
        response = client.get("/api/v1/social/profiles/local")
        assert response.status_code == 200
        body = response.json()
        assert isinstance(body, list)
        assert [m["display_name"] for m in body] == ["Casey Trail"]
        assert body[0]["user_id"] == casey

    def test_id_and_me_routes_still_resolve(self, db):
        viewer = add_member(db)
        casey = add_member(db)
        make_profile(db, viewer, "Jordan Reyes")
        make_profile(db, casey, "Casey Trail")
        client = _build_client(db, viewer)
        by_id = client.get(f"/api/v1/social/profiles/{casey}")
        assert by_id.status_code == 200
        assert by_id.json()["display_name"] == "Casey Trail"
        me = client.get("/api/v1/social/profiles/me")
        assert me.status_code == 200
        assert me.json()["display_name"] == "Jordan Reyes"
        # UUID validation on the {id} route is intact for real
        # garbage; only the literal directory segment moved.
        garbage = client.get("/api/v1/social/profiles/not-a-uuid")
        assert garbage.status_code == 422


# ---------------------------------------------------------------------------
# The media response shape
# ---------------------------------------------------------------------------


class TestMediaRefAlias:
    @pytest.fixture()
    def sdb(self):
        return FakeStorageDb()

    def test_service_response_carries_ref_as_alias(self, sdb):
        uploader = add_member(sdb, standing="regular")
        out = service.upload_social_media(
            sdb,
            uploader,
            filename="trail.png",
            file_bytes=PNG_BYTES,
            content_type="image/png",
            public_base_url="https://example.supabase.co",
        )
        assert out["ref"] == out["media_ref"] == out["url"]
        assert out["ref"].endswith(".png")

    def test_http_response_carries_ref(self, sdb):
        uploader = add_member(sdb, standing="regular")
        client = _build_client(sdb, uploader)
        response = client.post(
            "/api/v1/social/media",
            files={"file": ("trail.png", PNG_BYTES, "image/png")},
        )
        assert response.status_code == 201
        body = response.json()
        assert body["ref"] == body["media_ref"] == body["url"]
