"""TW-1828 Twistor Social: the member journey, over HTTP.

One scripted stranger walks the whole product through the real
social router (FastAPI TestClient against app.social.router, the
same mount the production app and the demo use), with only two
swaps, exactly the demo's: the database dependency is the in-memory
store the social suites run on, and the verified-claims dependency
reads the acting member from a test header. Every service rule runs:
member context, bands, blocks, bans, the Safety Desk role gate, the
appeal limit.

Each step is one numbered assertion block. JOURNEY_STEPS names them
in order so a failure report reads as "step N: <name>", and the
browser half (frontend/scripts/social-journey-browser.mjs) walks the
same journey in light and dark at desktop and mobile widths against
the localhost demo.

Signup itself is the identity service's flow, outside Social: the
"signup-shaped session" here is a freshly verified identity with no
Social profile yet, which is exactly what a new member's first
Social request looks like.

The one named gap: a listing (evt_gold_listings, the Denver events
index) has no RSVP route. The journey RSVPs a member-hosted group
night (POST /social/events/{id}/rsvps, the RSVP that exists) and
asserts the listing gap is a 404, not a fake success.

Prepared by Twistor Holdings LLC
"""

import inspect
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from test_social_core_loop import add_member
from test_social_member_surfaces_tw1823 import FakeStorageDb
from test_social_safety_desk import add_staff

from app.social import models, service

JOURNEY_STEPS = [
    "signup-shaped session has no profile yet",
    "profile created and read back",
    "follow a local member from the directory",
    "post Quick, Update, and Video (video uploaded first)",
    "like and comment on a neighbor's post",
    "repost lands in a follower's feed with the chain",
    "notifications inbox fills and clears",
    "join a group",
    "RSVP a night (and the listing RSVP gap is named)",
    "report a post",
    "Safety Desk action on the report",
    "appeal within the limit, refusal past it",
    "block severs follows and hides the member",
]

MEMBER_HEADER = "X-Journey-Member"
MP4_BYTES = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64


def make_transport(db):
    """The HTTP client the journey drives: the real social router on
    a FastAPI app, claims read from MEMBER_HEADER. Returns a callable
    (member, method, path, **kw) -> (status, json)."""
    from fastapi import FastAPI, HTTPException, Request
    from fastapi.testclient import TestClient
    from slowapi import _rate_limit_exceeded_handler
    from slowapi.errors import RateLimitExceeded

    from app.database import get_db
    from app.limiter import limiter
    from app.social import router as social_router

    # The limiter's in-memory buckets are process-wide and keyed on the
    # TestClient's address; start each journey from empty buckets so
    # an earlier test's calls (reports are 10/hour) cannot refuse a
    # step here with a 429.
    reset = getattr(limiter, "reset", None)
    if reset is not None:
        reset()
    app = FastAPI()
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
    app.include_router(social_router.router, prefix="/api/v1")

    def claims(request: Request) -> dict:
        member = request.headers.get(MEMBER_HEADER)
        if not member:
            raise HTTPException(status_code=401, detail="missing credentials")
        return {"sub": member}

    # Fix round: this module must NOT use `from __future__ import
    # annotations`. With it, the annotation above is the string
    # "Request", FastAPI resolves it against module globals (where
    # Request is not imported), treats `request` as a required query
    # parameter, and every route answers 422 before reaching the
    # router. Pin the real class so that can never come back silently.
    assert inspect.signature(claims).parameters["request"].annotation is Request

    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[social_router._verified_claims] = claims
    client = TestClient(app, raise_server_exceptions=False)

    def call(member, method, path, *, json=None, params=None, files=None):
        resp = client.request(
            method,
            f"/api/v1/social{path}",
            json=json,
            params=params,
            files=files,
            headers={MEMBER_HEADER: str(member)} if member else {},
        )
        try:
            body = resp.json()
        except ValueError:
            body = None
        return resp.status_code, body

    return call


def _profile(db, user_id, name):
    service.upsert_my_profile(
        db, user_id, models.ProfileIn(display_name=name, home_metro="denver")
    )


@pytest.fixture()
def world():
    db = FakeStorageDb()
    now = datetime.now(timezone.utc)
    maya = add_member(db, standing="regular")
    priya = add_member(db)
    deshawn = add_member(db, standing="regular")
    staff = add_staff(db)
    _profile(db, maya, "Maya Torres")
    _profile(db, priya, "Priya Nair")
    _profile(db, deshawn, "Deshawn Carter")
    group = service.create_group(
        db,
        maya,
        models.GroupCreate(
            name="LoHi Neighbors",
            slug=f"lohi-{uuid4().hex[:8]}",
            description="Block life and night outs.",
            category="neighborhood",
            metro="denver",
            visibility="public",
            min_age_band="age_18_plus",
        ),
        now=now,
    )
    night = service.create_event(
        db,
        maya,
        models.EventCreate(
            group_id=group["id"],
            title="Porch swap night",
            description="Bring starts, take starts.",
            starts_at=now + timedelta(days=7),
            ends_at=now + timedelta(days=7, hours=2),
            min_tier_view="verified",
            min_tier_rsvp="verified",
            min_age_band="age_18_plus",
            venue_type="venue",
            audience_scope="group",
        ),
        now=now,
    )
    db.seed(
        "evt_gold_listings",
        {
            "listing_id": "journey-nye-lights",
            "title": "Lights Walk, LoHi",
            "starts_at": now + timedelta(days=1),
            "ends_at": now + timedelta(days=1, hours=3),
            "venue_name": "Highland Square",
            "city": "Denver",
            "neighborhood": "LoHi",
            "category": "outdoors",
            "min_age_band": "age_18_plus",
            "attribution_text": "Listed from the Denver events index",
            "primary_source_url": "https://www.denvergov.org/events/lights",
        },
    )
    stranger = add_member(db)  # verified identity, no Social profile yet
    return {
        "db": db,
        "maya": maya,
        "priya": priya,
        "deshawn": deshawn,
        "staff": staff,
        "group": group,
        "night": night,
        "stranger": stranger,
    }


def test_member_journey_end_to_end(world):
    db = world["db"]
    call = make_transport(db)
    me, maya, priya = world["stranger"], world["maya"], world["priya"]
    deshawn, staff = world["deshawn"], world["staff"]
    passed: list[str] = []

    def step(n, ok_msg):
        assert JOURNEY_STEPS[n - 1] == ok_msg
        passed.append(ok_msg)

    # 1. Signup-shaped session: authenticated, no Social profile yet.
    status, _ = call(me, "GET", "/profiles/me")
    assert status == 404, "step 1: a new member has no profile yet"
    status, _ = call(None, "GET", "/feed")
    assert status == 401, "step 1: no session is refused"
    step(1, "signup-shaped session has no profile yet")

    # 2. Profile.
    status, body = call(
        me,
        "PUT",
        "/profiles/me",
        json={
            "display_name": "Sam Stranger",
            "home_metro": "denver",
            "bio": "New here.",
        },
    )
    assert status == 200, f"step 2: profile write {status} {body}"
    status, body = call(me, "GET", "/profiles/me")
    assert status == 200 and body["display_name"] == "Sam Stranger"
    step(2, "profile created and read back")

    # 3. Follow a local member found in the same-metro directory.
    status, directory = call(me, "GET", "/profiles/local")
    assert status == 200
    names = {p["display_name"]: p["user_id"] for p in directory}
    assert "Maya Torres" in names, "step 3: Maya is in the Denver directory"
    status, _ = call(me, "POST", "/follows", json={"user_id": maya})
    assert status == 201, "step 3: follow"
    status, following = call(me, "GET", "/follows/following")
    assert maya in {p["user_id"] for p in following}
    # Priya follows the stranger, so the stranger's repost fans out to her.
    status, _ = call(priya, "POST", "/follows", json={"user_id": me})
    assert status == 201
    step(3, "follow a local member from the directory")

    # 4. Post Quick, Update, and Video.
    quick_body = "Coffee line at Highlands Square is short right now."
    update_body = "Moved in last week. " * 20
    status, quick = call(
        me, "POST", "/posts", json={"body": quick_body, "visibility": "metro"}
    )
    assert status == 201 and len(quick["body"]) <= 280, "step 4: quick post"
    status, update = call(
        me, "POST", "/posts", json={"body": update_body.strip(), "visibility": "metro"}
    )
    assert status == 201 and len(update["body"]) > 280, "step 4: update post"
    status, media = call(
        me, "POST", "/media", files={"file": ("ride.mp4", MP4_BYTES, "video/mp4")}
    )
    assert status == 201 and media["ref"].endswith(".mp4"), f"step 4: upload {media}"
    status, video = call(
        me,
        "POST",
        "/posts",
        json={
            "body": "Night ride.",
            "visibility": "metro",
            "media_refs": [media["ref"]],
        },
    )
    assert status == 201 and video["media_refs"] == [media["ref"]], "step 4: video"
    step(4, "post Quick, Update, and Video (video uploaded first)")

    # 5. Like and comment on Maya's post.
    status, mayas = call(
        maya,
        "POST",
        "/posts",
        json={"body": "Porch swap Saturday.", "visibility": "metro"},
    )
    assert status == 201
    status, liked = call(
        me, "POST", f"/posts/{mayas['id']}/reactions", json={"kind": "like"}
    )
    assert status == 201 and liked["reaction_counts"]["like"] == 1
    status, _ = call(me, "POST", f"/posts/{mayas['id']}/comments", json={"body": "In."})
    assert status == 201, "step 5: comment"
    status, comments = call(me, "GET", f"/posts/{mayas['id']}/comments")
    assert [c["body"] for c in comments] == ["In."]
    step(5, "like and comment on a neighbor's post")

    # 6. Repost; it lands in Priya's feed with the chain.
    status, entry = call(me, "POST", f"/posts/{mayas['id']}/repost")
    assert status == 201 and entry["reposted_by_id"] == me, "step 6: repost"
    status, priya_feed = call(priya, "GET", "/feed")
    assert status == 200
    chain = [
        p
        for p in priya_feed
        if p["id"] == mayas["id"] and p.get("reposted_by_id") == me
    ]
    assert chain, "step 6: the repost reached a follower's timeline"
    assert chain[0]["author_id"] == maya, "step 6: credited to the original author"
    status, again = call(me, "POST", f"/posts/{mayas['id']}/repost")
    assert status == 409, "step 6: a second repost is refused, not duplicated"
    step(6, "repost lands in a follower's feed with the chain")

    # 7. Maya's inbox fills (follow, like, comment, repost) and clears.
    status, inbox = call(maya, "GET", "/notifications")
    kinds = {n["kind"] for n in inbox}
    assert {"follow", "like", "comment", "repost"} <= kinds, f"step 7: {kinds}"
    assert any(not n["read"] for n in inbox)
    status, _ = call(maya, "POST", "/notifications/read-all")
    assert status == 200
    status, inbox = call(maya, "GET", "/notifications")
    assert inbox and all(n["read"] for n in inbox), "step 7: inbox clears"
    step(7, "notifications inbox fills and clears")

    # 8. Join a group.
    group_id = world["group"]["id"]
    status, _ = call(me, "POST", f"/groups/{group_id}/join")
    assert status == 201, "step 8: join"
    status, groups = call(me, "GET", "/groups")
    mine = [g for g in groups if g["id"] == group_id]
    assert mine and mine[0]["viewer_membership_status"] == "active"
    step(8, "join a group")

    # 9. RSVP a night; the listings index has no RSVP route (named gap).
    status, listings = call(me, "GET", "/listings")
    assert status == 200 and listings[0]["attribution_text"], "step 9: listings"
    status, _ = call(
        me, "POST", f"/listings/{listings[0]['listing_id']}/rsvps", json={}
    )
    assert status in (404, 405), "step 9: listing RSVP is a named gap, not a fake"
    night_id = world["night"]["id"]
    status, rsvp = call(
        me, "POST", f"/events/{night_id}/rsvps", json={"event_id": night_id}
    )
    assert status == 201 and rsvp["status"] in ("going", "requested", "waitlisted"), (
        f"step 9: rsvp {rsvp}"
    )
    step(9, "RSVP a night (and the listing RSVP gap is named)")

    # 10. Report a post (Deshawn's).
    status, bad = call(
        deshawn,
        "POST",
        "/posts",
        json={"body": "You will regret it.", "visibility": "metro"},
    )
    assert status == 201
    status, report = call(
        me,
        "POST",
        "/reports",
        json={
            "target_type": "post",
            "target_id": bad["id"],
            "subject_user_id": deshawn,
            "category": "threats",
            "description": "Threatening reply under my post.",
        },
    )
    assert status == 201, f"step 10: report {report}"
    status, _ = call(me, "GET", "/safety/reports")
    assert status == 403, "step 10: members cannot read the desk queue"
    step(10, "report a post")

    # 11. Safety Desk: staff claims the case and issues a strike.
    status, queue = call(staff, "GET", "/safety/reports")
    assert status == 200 and report["id"] in {r["id"] for r in queue}
    status, _ = call(staff, "POST", f"/safety/reports/{report['id']}/claim")
    assert status == 200, "step 11: claim"
    status, sanction = call(
        staff,
        "POST",
        f"/safety/reports/{report['id']}/sanctions",
        json={"action": "strike", "reason_category": "threats", "note": "on file"},
    )
    assert status == 201, f"step 11: sanction {sanction}"
    step(11, "Safety Desk action on the report")

    # 12. Appeal within the limit, refusal past it.
    appeal = {
        "target_type": "sanction",
        "target_id": sanction["id"],
        "statement": "Please review the context.",
    }
    status, filed = call(deshawn, "POST", "/safety/appeals", json=appeal)
    assert status == 201 and filed["status"] == "submitted", "step 12: appeal"
    status, _ = call(deshawn, "POST", "/safety/appeals", json=appeal)
    assert status == 409, "step 12: a second appeal while one is open is refused"
    status, _ = call(me, "POST", "/safety/appeals", json=appeal)
    assert status in (403, 404), "step 12: only the subject may appeal"
    step(12, "appeal within the limit, refusal past it")

    # 13. Block severs follows both ways and hides the member.
    status, _ = call(maya, "POST", "/follows", json={"user_id": me})
    assert status == 201
    status, _ = call(me, "POST", "/blocks", json={"user_id": maya})
    assert status == 201, "step 13: block"
    status, following = call(me, "GET", "/follows/following")
    assert maya not in {p["user_id"] for p in following}
    status, followers = call(me, "GET", "/follows/followers")
    assert maya not in {p["user_id"] for p in followers}
    status, _ = call(me, "GET", f"/profiles/{maya}")
    assert status == 404, "step 13: blocked profile answers like nobody"
    status, found = call(me, "GET", "/search", params={"q": "maya"})
    assert status == 200 and found["people"] == [], "step 13: search binds the block"
    status, _ = call(me, "POST", "/follows", json={"user_id": maya})
    assert status == 404, "step 13: cannot re-follow across a block"
    step(13, "block severs follows and hides the member")

    assert passed == JOURNEY_STEPS


def test_search_route_refusals_over_http(world):
    call = make_transport(world["db"])
    status, _ = call(None, "GET", "/search", params={"q": "maya"})
    assert status == 401
    status, _ = call(world["maya"], "GET", "/search", params={"q": "m"})
    assert status == 400
    for row in world["db"].rows("vfy_identity_anchors"):
        if row["user_id"] == world["deshawn"]:
            row["is_banned"] = True
    status, _ = call(world["deshawn"], "GET", "/search", params={"q": "maya"})
    assert status == 403
    status, body = call(world["priya"], "GET", "/search", params={"q": "deshawn"})
    assert status == 200 and body["people"] == [], "a banned member is invisible"


def test_harness_reaches_the_router_not_a_422(world):
    """Fix-round regression pin: the transport itself must hand
    requests to the route functions. A 422 here means the harness,
    not the product, refused the call."""
    call = make_transport(world["db"])
    status, _ = call(None, "GET", "/feed")
    assert status == 401, "no session must be the router's 401"
    status, _ = call(world["stranger"], "GET", "/profiles/me")
    assert status == 404, "a new member has no profile yet"
    status, feed = call(world["maya"], "GET", "/feed")
    assert status == 200 and isinstance(feed, list)


def test_journey_steps_are_named_once():
    assert len(JOURNEY_STEPS) == len(set(JOURNEY_STEPS)) == 13
