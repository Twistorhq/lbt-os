"""TW-1825 Twistor Social: local demo launcher (DEMO ONLY).

The founder asked to open a localhost version and see the Social
backend and frontend working end to end over HTTP. The production
local-dev path (Supabase + Clerk + the unapplied migration stack)
is the wrong tool for a look, so this module serves the REAL
social router and service over HTTP with two demo-only swaps:

- the database dependency resolves to a seeded in-memory store
  implementing exactly the query vocabulary the service layer
  uses (the same stand-in shape the social test suites run
  against, TW-660), seeded like a living Denver metro;
- the verified-claims dependency resolves through a demo session
  header (X-Demo-Member) to one of the seeded members, so the
  member switcher in the demo page can act as different members.
  Every session-gated service path still runs: member context,
  standing, band, blocks, and group bans are all resolved from
  the seeded verify/trust tables per request, exactly as in
  production.

Hard fence: nothing here is importable into a production path.
app.main never imports this module, and build_demo_app() refuses
to construct unless SOCIAL_DEMO=1 is set in the environment. The
only entry point is backend/run_social_demo.py, launched by the
repo-root run-social-demo.sh. With the flag off, this module's
app factory raises and the demo routes do not exist anywhere.

Prepared by Twistor Holdings LLC
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from ..database import get_db
from ..limiter import limiter
from . import models, service
from . import router as social_router

DEMO_FLAG = "SOCIAL_DEMO"
DEMO_HEADER = "X-Demo-Member"
DEMO_MEDIA_DIR = Path(__file__).parent / "demo_media"
DEMO_CLIP_URL = "http://localhost:8000/demo-media/denver-night-ride.mp4"
DEMO_METRO = "denver"


def demo_enabled() -> bool:
    return os.environ.get(DEMO_FLAG) == "1"


# ---------------------------------------------------------------------------
# In-memory store: the Supabase stand-in the service layer already
# runs against in the social suites (TW-660 FakeDb vocabulary),
# plus the storage surface the media upload uses (TW-1823).
# ---------------------------------------------------------------------------


class _Result:
    def __init__(self, data):
        self.data = data


class _Query:
    def __init__(self, db: "DemoDb", table: str):
        self._db = db
        self._table = table
        self._rows = [dict(r) for r in db.tables.get(table, [])]
        self._mode = "select"
        self._payload = None

    def select(self, _cols="*"):
        return self

    def eq(self, col, value):
        self._rows = [r for r in self._rows if r.get(col) == value]
        return self

    def in_(self, col, values):
        vals = set(values)
        self._rows = [r for r in self._rows if r.get(col) in vals]
        return self

    def is_(self, col, value):
        if value == "null":
            self._rows = [r for r in self._rows if r.get(col) is None]
        elif value == "not.null":
            self._rows = [r for r in self._rows if r.get(col) is not None]
        else:  # pragma: no cover - the service never asks for this
            raise ValueError(f"unsupported is_ value {value!r}")
        return self

    def gte(self, col, value):
        self._rows = [
            r for r in self._rows if r.get(col) is not None and r.get(col) >= value
        ]
        return self

    def lte(self, col, value):
        self._rows = [
            r for r in self._rows if r.get(col) is not None and r.get(col) <= value
        ]
        return self

    def order(self, col, desc=False):
        self._rows = sorted(
            self._rows,
            key=lambda r: (r.get(col) is None, r.get(col)),
            reverse=desc,
        )
        return self

    def limit(self, n):
        self._rows = self._rows[:n]
        return self

    def insert(self, payload):
        self._mode = "insert"
        self._payload = payload
        return self

    def update(self, payload):
        self._mode = "update"
        self._payload = payload
        return self

    def delete(self):
        self._mode = "delete"
        return self

    def execute(self):
        store = self._db.tables.setdefault(self._table, [])
        if self._mode == "insert":
            row = dict(self._payload)
            row.setdefault("id", str(uuid4()))
            store.append(row)
            return _Result([row])
        if self._mode == "update":
            ids = {r["id"] for r in self._rows}
            changed = []
            for row in store:
                if row.get("id") in ids:
                    row.update(self._payload)
                    changed.append(dict(row))
            return _Result(changed)
        if self._mode == "delete":
            ids = {r["id"] for r in self._rows}
            self._db.tables[self._table] = [r for r in store if r.get("id") not in ids]
            return _Result([])
        return _Result([dict(r) for r in self._rows])


class DemoDb:
    """Seeded in-memory store for the demo app. One instance is
    the demo's whole world; restarting the launcher reseeds it."""

    def __init__(self):
        self.tables: dict[str, list[dict]] = {}
        outer = self

        class _Bucket:
            def __init__(self, name):
                self._name = name

            def upload(self, path, file, file_options=None):
                outer.uploaded.append((self._name, path))
                return {"path": path}

            def remove(self, paths):
                outer.removed.extend(paths)
                return list(paths)

        class _Storage:
            def from_(self, bucket):
                return _Bucket(bucket)

        self.uploaded: list = []
        self.removed: list = []
        self.storage = _Storage()

    def table(self, name):
        return _Query(self, name)

    def seed(self, name, row):
        row = dict(row)
        row.setdefault("id", str(uuid4()))
        self.tables.setdefault(name, []).append(row)
        return row


# ---------------------------------------------------------------------------
# Seed: a living Denver metro, built through the real service
# layer wherever a member path exists (groups, joins, profiles,
# follows, posts, comments, reactions, repost). The verify/trust
# rows and the gold listings are seeded as rows because that is
# what they are in production too: verify-service output and an
# ingest product, never member writes.
# ---------------------------------------------------------------------------


def _seed_member(db: DemoDb, *, standing="regular") -> str:
    user_id = str(uuid4())
    anchor = f"anchor-{user_id}"
    db.seed(
        "vfy_identity_anchors",
        {"anchor_hash": anchor, "user_id": user_id, "is_banned": False},
    )
    db.seed(
        "vfy_verification_states",
        {
            "identity_anchor_hash": anchor,
            "user_id": user_id,
            "status": "verified",
            "current_tier": 2,
        },
    )
    db.seed(
        "vfy_age_attestations",
        {
            "identity_anchor_hash": anchor,
            "band": "age_21_plus",
            "band_as_of": datetime.now(timezone.utc).date(),
            "next_band_date": None,
            "engine_version": "demo",
            "superseded_at": None,
        },
    )
    db.seed(
        "rsn_trust_scores",
        {
            "user_id": user_id,
            "score": 0,
            "band": "good_standing",
            "standing_tier": standing,
        },
    )
    return user_id


def seed_demo_db(now: datetime | None = None) -> tuple[DemoDb, list[dict]]:
    """Build the demo world. Returns (db, members) where members
    is the switcher list in display order."""
    now = now or datetime.now(timezone.utc)
    db = DemoDb()

    maya = _seed_member(db)
    deshawn = _seed_member(db)
    priya = _seed_member(db)
    tomas = _seed_member(db)

    profiles = [
        (
            maya,
            "Maya Torres",
            "LoHi. Block captain, porch gardener, out most weekends.",
        ),
        (deshawn, "Deshawn Carter", "Five Points. Pickup runs and night rides."),
        (priya, "Priya Nair", "Wash Park. New to Denver, finding my people."),
        (tomas, "Tomás Rivera", "Capitol Hill. Hosts the alley potluck."),
    ]
    for user_id, name, bio in profiles:
        service.upsert_my_profile(
            db,
            UUID(user_id),
            models.ProfileIn(display_name=name, bio=bio, home_metro=DEMO_METRO),
        )

    group = service.create_group(
        db,
        UUID(maya),
        models.GroupCreate(
            name="LoHi Neighbors",
            slug=f"lohi-neighbors-{uuid4().hex[:8]}",
            description="LoHi block life: cleanups, swaps, night outs.",
            category="neighborhood",
            metro=DEMO_METRO,
            visibility="public",
            meetup_min_tier="verified",
            min_age_band="age_18_plus",
        ),
        now=now - timedelta(days=30),
    )
    for uid in (deshawn, priya):
        service.join_group(
            db, UUID(uid), UUID(group["id"]), now=now - timedelta(days=29)
        )

    def follow(follower, followee, when):
        return service.follow_member(
            db, UUID(follower), models.FollowCreate(user_id=UUID(followee)), now=when
        )

    follow(priya, deshawn, now - timedelta(days=2))
    follow(maya, priya, now - timedelta(days=2))
    follow(maya, deshawn, now - timedelta(days=2))
    follow(tomas, maya, now - timedelta(days=1))

    def post(author, when, **kwargs):
        return service.create_post(
            db, UUID(author), models.PostCreate(**kwargs), now=when
        )

    quick = post(
        deshawn,
        now - timedelta(hours=3),
        body="Coffee line at the Highlands Square spot is short right now. Get over here.",
        visibility="metro",
    )
    update = post(
        maya,
        now - timedelta(hours=2),
        group_id=UUID(group["id"]),
        body=(
            "Block update: the alley cleanup is DONE. Fourteen bags, two couches, "
            "one very mysterious traffic cone. Thank you to everyone who showed up "
            "with gloves and coffee. Next one is the porch swap, first Saturday of "
            "the month, and Deshawn is bringing the folding tables this time. If "
            "you have tomato starts or extra herbs, bring them by the gate."
        ),
    )
    video = post(
        deshawn,
        now - timedelta(hours=1),
        body="Last night's ride down the Cherry Creek path, city lit up the whole way.",
        media_refs=[DEMO_CLIP_URL],
        visibility="metro",
    )
    post(
        priya,
        now - timedelta(minutes=40),
        group_id=UUID(group["id"]),
        body="Porch garden swap this Saturday: I have basil and pepper starts to trade.",
    )

    service.create_comment(
        db,
        UUID(maya),
        UUID(quick["id"]),
        models.CommentCreate(body="On my way, save me a seat."),
        now=now - timedelta(hours=2, minutes=30),
    )
    service.create_comment(
        db,
        UUID(priya),
        UUID(update["id"]),
        models.CommentCreate(body="The cone stays. It is a landmark now."),
        now=now - timedelta(hours=1, minutes=30),
    )
    service.add_reaction(
        db,
        UUID(maya),
        UUID(quick["id"]),
        "like",
        now=now - timedelta(hours=2, minutes=45),
    )
    service.add_reaction(
        db, UUID(priya), UUID(video["id"]), "like", now=now - timedelta(minutes=50)
    )
    service.add_reaction(
        db, UUID(tomas), UUID(video["id"]), "celebrate", now=now - timedelta(minutes=20)
    )

    # The seeded repost: Priya reposts Deshawn's metro post, so it
    # sits on Maya's timeline through her follow of Priya.
    service.repost_post(
        db, UUID(priya), UUID(quick["id"]), now=now - timedelta(minutes=25)
    )
    # TW-1828 finish: a seeded VIDEO repost. Maya reposts Deshawn's
    # clip, so Tomas (who follows Maya) gets both the original and the
    # fan-out entry in his local video feed: two entries, one post id.
    # That is the case per-entry playback identity has to get right.
    service.repost_post(
        db, UUID(maya), UUID(video["id"]), now=now - timedelta(minutes=15)
    )

    # A member-hosted night in the group (TW-1828 follow-up), so the
    # night page has a real event to show: Maya hosts, Deshawn and
    # Priya are going. Non-members see it once they join the group.
    porch = service.create_event(
        db,
        UUID(maya),
        models.EventCreate(
            group_id=UUID(group["id"]),
            title="Porch swap night",
            description="Bring starts, cuttings, or extra jars. Take what you need.",
            starts_at=now + timedelta(days=2, hours=1),
            ends_at=now + timedelta(days=2, hours=3),
            min_tier_view="verified",
            min_tier_rsvp="verified",
            min_age_band="age_18_plus",
            venue_type="venue",
            audience_scope="group",
        ),
        now=now - timedelta(days=1),
    )
    service.set_event_location(
        db,
        UUID(maya),
        UUID(porch["id"]),
        models.EventLocationIn(
            venue_name="Highland Square gazebo",
            street_address="3200 W 32nd Ave, Denver, CO",
            latitude=39.7621,
            longitude=-105.0295,
            arrival_instructions="Look for the green folding tables.",
        ),
        now=now - timedelta(days=1),
    )
    for uid in (deshawn, priya):
        service.request_rsvp(
            db,
            UUID(uid),
            models.RsvpCreate(event_id=UUID(porch["id"])),
            now=now - timedelta(hours=20),
        )

    # TW-1828 finish: one moderation action, so the appeal screen has
    # something real to show. A desk staff identity (seeded here, NOT in
    # the member switcher) works a demo report against Deshawn and issues
    # a strike through the real Safety Desk service path. Demo data only.
    desk = _seed_member(db)
    db.seed("rsn_safety_staff", {"user_id": desk, "role": "staff", "status": "active"})
    demo_report = service.create_report(
        db,
        UUID(maya),
        models.ReportCreate(
            target_type="post",
            target_id=UUID(quick["id"]),
            subject_user_id=UUID(deshawn),
            category="harassment",
            description="Demo report for the appeal screen (demo data).",
        ),
        now=now - timedelta(hours=4),
    )
    service.claim_report(
        db, UUID(desk), UUID(demo_report["id"]), now=now - timedelta(hours=3)
    )
    service.issue_sanction(
        db,
        UUID(desk),
        UUID(demo_report["id"]),
        models.SanctionCreate(
            action="strike", reason_category="harassment", note="Demo strike."
        ),
        now=now - timedelta(hours=3),
    )

    nye = datetime(2026, 12, 31, 20, 0, tzinfo=timezone.utc)
    db.seed(
        "evt_gold_listings",
        {
            "listing_id": "demo-nye-lights",
            "title": "New Year's Eve Lights Walk, LoHi (demo listing)",
            "starts_at": nye,
            "ends_at": nye + timedelta(hours=3),
            "venue_name": "Highland Square",
            "city": "Denver",
            "neighborhood": "LoHi",
            "category": "outdoors",
            "min_age_band": "age_18_plus",
            "attribution_text": "Demo data · Source: Denver demo events feed",
            "primary_source_url": "https://example.invalid/demo/nye-lights",
        },
    )
    db.seed(
        "evt_gold_listings",
        {
            "listing_id": "demo-nye-countdown",
            "title": "Midnight Countdown at the Square (demo listing)",
            "starts_at": nye + timedelta(hours=4),
            "ends_at": nye + timedelta(hours=6),
            "venue_name": "Highland Square",
            "city": "Denver",
            "neighborhood": "LoHi",
            "category": "night_out",
            "min_age_band": "age_21_plus",
            "attribution_text": "Demo data · Source: Denver demo events feed",
            "primary_source_url": "https://example.invalid/demo/nye-countdown",
        },
    )

    members = [
        {"user_id": maya, "display_name": "Maya Torres", "home_metro": DEMO_METRO},
        {
            "user_id": deshawn,
            "display_name": "Deshawn Carter",
            "home_metro": DEMO_METRO,
        },
        {"user_id": priya, "display_name": "Priya Nair", "home_metro": DEMO_METRO},
        {"user_id": tomas, "display_name": "Tomás Rivera", "home_metro": DEMO_METRO},
    ]
    return db, members


# ---------------------------------------------------------------------------
# App factory. Refuses to build without the flag; the demo session
# and the demo members route exist only inside this app.
# ---------------------------------------------------------------------------


def build_demo_app(now: datetime | None = None) -> FastAPI:
    if not demo_enabled():
        raise RuntimeError(
            f"{DEMO_FLAG}=1 is required to build the Social demo app; "
            "use run-social-demo.sh. Production never builds this app."
        )
    db, members = seed_demo_db(now)
    by_id = {m["user_id"]: m for m in members}
    default_member = members[0]["user_id"]

    def demo_claims(request: Request) -> dict:
        member_id = request.headers.get(DEMO_HEADER) or default_member
        if member_id not in by_id:
            raise HTTPException(status_code=401, detail="unknown demo member")
        return {"sub": member_id}

    app = FastAPI(title="Twistor Social — local demo (demo data)")
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(social_router.router, prefix="/api/v1")
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[social_router._verified_claims] = demo_claims

    @app.get("/health", include_in_schema=False)
    def health():
        return {"status": "ok", "demo": True}

    @app.get("/api/v1/social/demo/members", include_in_schema=False)
    def demo_members():
        return members

    if DEMO_MEDIA_DIR.is_dir():
        app.mount(
            "/demo-media",
            StaticFiles(directory=str(DEMO_MEDIA_DIR)),
            name="demo-media",
        )
    app.state.demo_members = members
    return app
