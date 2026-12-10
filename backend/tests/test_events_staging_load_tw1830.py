"""TW-1830: the staging bridge load (TW-1401 staging -> TW-651 gold).

Proven here, against fixture staging stores and both EventsStore
implementations:

- source sync registers accepted staging sources only, with the
  disabled-but-accepted source (the Ticketmaster shape) INACTIVE;
- the load publishes the eligible set (active, unflagged) to gold
  with attribution and source links carried, dedupes across sources
  through the pipeline fingerprint, and withholds ended events;
- quality-flagged rows never load, in any state;
- re-runs are idempotent, staging changes propagate (title edit,
  cancellation), and a staging-side source activation carries its
  rows on the next run with no code change;
- the loaded gold serves through the real member listings endpoints
  over HTTP, including the unrated-band posture: the set is visible
  to an age_21_plus member and withheld from a lower-band member
  until a rating pass rates it (the load does not invent ratings).
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.database import get_db
from app.limiter import limiter
from app.social import router as social_router
from app.social.events_index import staging_bridge
from app.social.events_index.store import MemoryStore, SupabaseStore

NOW = datetime(2026, 12, 20, 17, 0, tzinfo=timezone.utc)
DEN = "-07:00"

# ----------------------------------------------------------------------
# Fixture staging store (the TW-1401 schema, the columns in play)
# ----------------------------------------------------------------------

_STAGING_DDL = """
CREATE TABLE sources (
    id INTEGER PRIMARY KEY, slug TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
    attribution TEXT NOT NULL, homepage_url TEXT, access_method TEXT NOT NULL,
    endpoint TEXT, terms_status TEXT NOT NULL, terms_note TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE events (
    id INTEGER PRIMARY KEY, source_id INTEGER NOT NULL REFERENCES sources (id),
    source_event_id TEXT NOT NULL, title TEXT NOT NULL, title_raw TEXT NOT NULL,
    description TEXT, start_local TEXT NOT NULL, end_local TEXT,
    start_utc TEXT NOT NULL, all_day INTEGER NOT NULL DEFAULT 0,
    venue_name TEXT, location_detail TEXT, city TEXT, neighborhood TEXT,
    is_free INTEGER NOT NULL DEFAULT 1, cost_text TEXT, category TEXT,
    audience TEXT, online_event INTEGER NOT NULL DEFAULT 0,
    source_url TEXT NOT NULL, source_name TEXT NOT NULL, source_credit TEXT,
    image_url TEXT, image_attribution TEXT,
    free_display_only INTEGER NOT NULL DEFAULT 0,
    dedupe_key TEXT NOT NULL, raw_hash TEXT NOT NULL, quality_flag TEXT,
    status TEXT NOT NULL DEFAULT 'active',
    first_seen_at TEXT NOT NULL, last_seen_at TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    UNIQUE (source_id, source_event_id)
);
"""

_SOURCES = [
    (1, "lib-a", "Library A", "Library A", "https://a.example/", "accepted", 1),
    (2, "lib-b", "Library B", "Library B", "https://b.example/", "accepted", 1),
    (3, "tm-x", "Ticketmaster X", "Ticketmaster", "https://tm.example/", "accepted", 0),
    (4, "held-x", "Held X", "Held X", "https://h.example/", "held", 0),
]


def _event(source_id, key, title, start, end, **kw):
    return (
        source_id,
        key,
        title,
        title,
        start,
        end,
        kw.get("venue"),
        kw.get("city"),
        kw.get("category"),
        kw.get("flag"),
        kw.get("status", "active"),
        kw.get("url", f"https://a.example/{key}"),
        kw.get("hash", f"h-{key}"),
    )


_EVENTS = [
    # In the launch window, eligible.
    _event(
        1,
        "a-nye",
        "New Year Storytime",
        f"2026-12-31T10:00:00{DEN}",
        f"2026-12-31T11:00:00{DEN}",
        venue="Central Library",
        city="Denver",
        category="Storytimes",
    ),
    # Ended before the load instant: silver yes, gold no.
    _event(
        1,
        "a-past",
        "Old News",
        f"2026-12-01T10:00:00{DEN}",
        f"2026-12-01T11:00:00{DEN}",
        venue="Central Library",
        city="Denver",
    ),
    # Quality-flagged internal row: never loads.
    _event(
        1,
        "a-flag",
        "Staff Meeting (Mtg Rm B)",
        f"2026-12-28T09:00:00{DEN}",
        f"2026-12-28T10:00:00{DEN}",
        venue="Central Library",
        city="Denver",
        flag="suspect_internal",
    ),
    # The same public event carried by both libraries: one listing.
    _event(
        1,
        "a-dup",
        "Winter Concert",
        f"2026-12-29T19:00:00{DEN}",
        f"2026-12-29T20:00:00{DEN}",
        venue="Central Library",
        city="Denver",
        category="Music",
    ),
    _event(
        2,
        "b-dup",
        "Winter Concert",
        f"2026-12-29T19:00:00{DEN}",
        f"2026-12-29T20:00:00{DEN}",
        venue="Central Library",
        city="Denver",
        category="Music",
        url="https://b.example/b-dup",
    ),
    # Cancelled at source: tombstone in silver, never in gold.
    _event(
        1,
        "a-gone",
        "Gone Night",
        f"2026-12-30T19:00:00{DEN}",
        f"2026-12-30T20:00:00{DEN}",
        venue="Central Library",
        city="Denver",
        status="cancelled",
    ),
    # Flagged AND cancelled: the flag wins; the row never loads.
    _event(
        1,
        "a-flagcancel",
        "Cancelled Staff Hold",
        f"2026-12-28T12:00:00{DEN}",
        f"2026-12-28T13:00:00{DEN}",
        venue="Central Library",
        city="Denver",
        flag="suspect_internal",
        status="cancelled",
    ),
    # A status this layer does not know: fails closed, never loads.
    _event(
        2,
        "b-weird",
        "Mystery Status Night",
        f"2026-12-29T18:00:00{DEN}",
        f"2026-12-29T19:00:00{DEN}",
        venue="Branch Library",
        city="Denver",
        status="pending_review",
    ),
    # No venue (online): still loads.
    _event(
        1,
        "a-online",
        "Online Talk",
        f"2027-01-02T18:00:00{DEN}",
        f"2027-01-02T19:00:00{DEN}",
    ),
    # The dark source's row: loads only after staging activation.
    _event(
        3,
        "t-show",
        "Arena Show",
        f"2026-12-31T20:00:00{DEN}",
        f"2026-12-31T22:00:00{DEN}",
        venue="Big Arena",
        city="Denver",
        url="https://tm.example/t-show",
    ),
]


def make_staging(tmp_path):
    path = tmp_path / "events.db"
    conn = sqlite3.connect(path)
    conn.executescript(_STAGING_DDL)
    conn.executemany(
        "INSERT INTO sources (id, slug, name, attribution, homepage_url,"
        " access_method, terms_status, terms_note, enabled)"
        " VALUES (?, ?, ?, ?, ?, 'test', ?, 'fixture', ?)",
        _SOURCES,
    )
    conn.executemany(
        "INSERT INTO events (source_id, source_event_id, title, title_raw,"
        " start_local, end_local, start_utc, venue_name, city, category,"
        " quality_flag, status, source_url, source_name, dedupe_key,"
        " raw_hash, first_seen_at, last_seen_at, fetched_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'fixture', ?, ?,"
        " '2026-12-20T00:00:00+00:00', '2026-12-20T00:00:00+00:00',"
        " '2026-12-20T00:00:00+00:00')",
        [
            (s, k, t, t, st, en, st, v, c, cat, f, stat, u, f"d-{k}", h)
            for (s, k, t, _tr, st, en, v, c, cat, f, stat, u, h) in _EVENTS
        ],
    )
    conn.commit()
    conn.close()
    return path


def _staging_update(path, sql, params=()):
    conn = sqlite3.connect(path)
    conn.execute(sql, params)
    conn.commit()
    conn.close()


def _gold_by_title(store):
    return {row["title"]: row for row in store.gold_rows()}


# ----------------------------------------------------------------------
# Load behavior (MemoryStore)
# ----------------------------------------------------------------------


def test_sync_registers_accepted_only_with_dark_source_inactive(tmp_path):
    store = MemoryStore()
    staging = make_staging(tmp_path)
    synced = staging_bridge.sync_sources(store, staging)
    slugs = {s.config["staging_slug"]: s for s in synced}
    assert set(slugs) == {"lib-a", "lib-b", "tm-x"}  # held-x never registers
    assert slugs["lib-a"].active and slugs["lib-b"].active
    assert slugs["tm-x"].active is False
    assert slugs["tm-x"].terms_posture == "index_facts"
    # Deterministic ids: a second sync finds the same rows.
    again = staging_bridge.sync_sources(store, staging)
    assert {s.id for s in again} == {s.id for s in synced}
    assert len(store.all_sources()) == 3


def test_load_publishes_eligible_set_with_attribution(tmp_path):
    store = MemoryStore()
    result = staging_bridge.run_load(store, make_staging(tmp_path), NOW)
    assert result["sources"]["tm-x"] == {"status": "inactive"}
    gold = _gold_by_title(store)
    assert set(gold) == {"New Year Storytime", "Winter Concert", "Online Talk"}
    nye = gold["New Year Storytime"]
    assert nye["attribution_text"] == "Listed from Library A"
    assert nye["primary_source_url"] == "https://a.example/a-nye"
    assert nye["venue_name"] == "Central Library"
    assert nye["city"] == "Denver"
    assert nye["min_age_band"] is None  # unrated by design, not invented
    concert = gold["Winter Concert"]
    assert concert["attribution_text"] == "Listed from Library A and Library B"
    assert concert["primary_source_url"] in {
        "https://a.example/a-dup",
        "https://b.example/b-dup",
    }
    assert gold["Online Talk"]["venue_name"] is None
    # Ended and cancelled rows exist in silver, withheld from gold.
    statuses = {lst.title: lst.status for lst in store.all_listings()}
    assert statuses["Old News"] == "active"
    assert statuses["Gone Night"] == "cancelled"
    reasons = {(log["action"], log["reason"]) for log in store.publish_log}
    assert ("withheld", "ended") in reasons


def test_flagged_rows_never_load(tmp_path):
    store = MemoryStore()
    staging_bridge.run_load(store, make_staging(tmp_path), NOW)
    keys = {row.source_item_key for lst in store.all_listings() for row in lst.sources}
    assert "a-flag" not in keys
    assert all("Staff Meeting" not in t for t in _gold_by_title(store))


def test_rerun_is_idempotent(tmp_path):
    staging = make_staging(tmp_path)
    store = MemoryStore()
    staging_bridge.run_load(store, staging, NOW)
    gold_before = _gold_by_title(store)
    result = staging_bridge.run_load(store, staging, NOW)
    for slug in ("lib-a", "lib-b"):
        assert result["sources"][slug]["created"] == 0
        assert result["sources"][slug]["updated"] == 0
    assert _gold_by_title(store) == gold_before


def test_staging_changes_propagate(tmp_path):
    staging = make_staging(tmp_path)
    store = MemoryStore()
    staging_bridge.run_load(store, staging, NOW)
    _staging_update(
        staging,
        "UPDATE events SET title = 'Storytime, Rescheduled', raw_hash = 'h2'"
        " WHERE source_event_id = 'a-nye'",
    )
    _staging_update(
        staging,
        "UPDATE events SET status = 'cancelled', raw_hash = 'h3'"
        " WHERE source_event_id = 'a-online'",
    )
    staging_bridge.run_load(store, staging, NOW)
    gold = _gold_by_title(store)
    assert "Storytime, Rescheduled" in gold
    assert "Online Talk" not in gold


def test_flagged_cancelled_and_unknown_status_never_load(tmp_path):
    store = MemoryStore()
    staging_bridge.run_load(store, make_staging(tmp_path), NOW)
    keys = {row.source_item_key for lst in store.all_listings() for row in lst.sources}
    assert "a-flagcancel" not in keys
    assert "b-weird" not in keys


def test_terms_revocation_deactivates_and_withdraws(tmp_path):
    staging = make_staging(tmp_path)
    store = MemoryStore()
    staging_bridge.run_load(store, staging, NOW)
    assert "New Year Storytime" in _gold_by_title(store)
    _staging_update(
        staging,
        "UPDATE sources SET terms_status = 'rejected' WHERE slug = 'lib-a'",
    )
    result = staging_bridge.run_load(store, staging, NOW)
    lib_a = next(
        s for s in store.all_sources() if s.config.get("staging_slug") == "lib-a"
    )
    assert lib_a.active is False
    # Listings lib-a alone carried are withdrawn; the merged concert
    # stays, because lib-b still carries it.
    assert set(_gold_by_title(store)) == {"Winter Concert"}
    assert result["publish"]["removed"] == 2


def test_disable_after_load_withdraws_gold(tmp_path):
    staging = make_staging(tmp_path)
    store = MemoryStore()
    staging_bridge.run_load(store, staging, NOW)
    _staging_update(staging, "UPDATE sources SET enabled = 0 WHERE slug = 'lib-a'")
    result = staging_bridge.run_load(store, staging, NOW)
    assert result["sources"]["lib-a"] == {"status": "inactive"}
    assert set(_gold_by_title(store)) == {"Winter Concert"}
    assert result["publish"]["removed"] == 2
    # And it stays withdrawn on a further run: no resurrection.
    staging_bridge.run_load(store, staging, NOW)
    assert set(_gold_by_title(store)) == {"Winter Concert"}


def test_revoked_source_leaves_no_residue_on_merged_listing(tmp_path):
    staging = make_staging(tmp_path)
    store = MemoryStore()
    staging_bridge.run_load(store, staging, NOW)
    concert = _gold_by_title(store)["Winter Concert"]
    assert concert["attribution_text"] == "Listed from Library A and Library B"
    _staging_update(
        staging,
        "UPDATE sources SET terms_status = 'rejected' WHERE slug = 'lib-a'",
    )
    staging_bridge.run_load(store, staging, NOW)
    concert = _gold_by_title(store)["Winter Concert"]
    # The survivor is rebuilt from the active source only: the
    # revoked source's credit and link are gone, not just demoted.
    assert concert["attribution_text"] == "Listed from Library B"
    assert concert["primary_source_url"] == "https://b.example/b-dup"


def test_dark_source_rows_flow_after_staging_activation(tmp_path):
    staging = make_staging(tmp_path)
    store = MemoryStore()
    staging_bridge.run_load(store, staging, NOW)
    assert "Arena Show" not in _gold_by_title(store)
    _staging_update(staging, "UPDATE sources SET enabled = 1 WHERE slug = 'tm-x'")
    result = staging_bridge.run_load(store, staging, NOW)
    assert result["sources"]["tm-x"]["created"] == 1
    show = _gold_by_title(store)["Arena Show"]
    assert show["attribution_text"] == "Listed from Ticketmaster"
    assert show["primary_source_url"] == "https://tm.example/t-show"


# ----------------------------------------------------------------------
# The same load over the production store shape (SupabaseStore)
# ----------------------------------------------------------------------


class _Result:
    def __init__(self, data):
        self.data = data


_UPSERT_KEYS = {
    "evt_raw_items": ("source_id", "source_item_key", "payload_hash"),
    "evt_listing_sources": ("listing_id", "source_id"),
    "evt_gold_listings": ("listing_id",),
}


class _StatefulQuery:
    def __init__(self, db, table):
        self._db = db
        self._table = table
        self._filters: dict = {}
        self._mode = "select"
        self._payload = None
        self._on_conflict = None
        self._limit = None

    def select(self, _cols="*"):
        return self

    def eq(self, col, val):
        self._filters[col] = val
        return self

    def is_(self, col, val):
        self._filters[col] = None if val == "null" else val
        return self

    def order(self, *_args, **_kwargs):
        return self

    def limit(self, n):
        self._limit = n
        return self

    def insert(self, payload):
        self._mode, self._payload = "insert", payload
        return self

    def update(self, payload):
        self._mode, self._payload = "update", payload
        return self

    def upsert(self, payload, on_conflict=None):
        self._mode, self._payload = "upsert", payload
        self._on_conflict = on_conflict
        return self

    def delete(self):
        self._mode = "delete"
        return self

    def _rows(self):
        return self._db.tables.setdefault(self._table, [])

    def _matched(self):
        return [
            r
            for r in self._rows()
            if all(r.get(k) == v for k, v in self._filters.items())
        ]

    def execute(self):
        if self._mode == "insert":
            row = dict(self._payload)
            row.setdefault("id", str(uuid4()))
            self._rows().append(row)
            return _Result([dict(row)])
        if self._mode == "update":
            changed = []
            for row in self._matched():
                row.update(self._payload)
                changed.append(dict(row))
            return _Result(changed)
        if self._mode == "upsert":
            row = dict(self._payload)
            keys = (
                tuple(k.strip() for k in self._on_conflict.split(","))
                if self._on_conflict
                else _UPSERT_KEYS.get(self._table, ("id",))
            )
            for existing in self._rows():
                if all(existing.get(k) == row.get(k) for k in keys):
                    existing.update(row)
                    return _Result([dict(existing)])
            row.setdefault("id", str(uuid4()))
            self._rows().append(row)
            return _Result([dict(row)])
        if self._mode == "delete":
            ids = {id(r) for r in self._matched()}
            self._db.tables[self._table] = [r for r in self._rows() if id(r) not in ids]
            return _Result([])
        rows = [dict(r) for r in self._matched()]
        if self._limit is not None:
            rows = rows[: self._limit]
        return _Result(rows)


class StatefulFakeDb:
    """One in-memory Supabase-shaped client both stores read and write."""

    def __init__(self):
        self.tables: dict[str, list[dict]] = {}

    def table(self, name):
        return _StatefulQuery(self, name)

    def rows(self, name):
        return self.tables.get(name, [])


def test_load_over_supabase_store(tmp_path):
    db = StatefulFakeDb()
    store = SupabaseStore(db)
    staging = make_staging(tmp_path)
    staging_bridge.run_load(store, staging, NOW)
    titles = {row["title"] for row in store.gold_rows()}
    assert titles == {"New Year Storytime", "Winter Concert", "Online Talk"}
    # Production-shaped gold: timestamps are ISO strings, ids are UUIDs.
    row = next(r for r in store.gold_rows() if r["title"] == "Winter Concert")
    assert isinstance(row["starts_at"], str)
    assert row["attribution_text"] == "Listed from Library A and Library B"
    result = staging_bridge.run_load(store, staging, NOW)
    assert result["sources"]["lib-a"]["created"] == 0
    assert {r["title"] for r in store.gold_rows()} == titles


# ----------------------------------------------------------------------
# The loaded set over the real member listings endpoints (HTTP)
# ----------------------------------------------------------------------


def _seed_member(db: StatefulFakeDb, band: str) -> str:
    user_id = str(uuid4())
    anchor = f"anchor-{user_id}"
    db.tables.setdefault("vfy_identity_anchors", []).append(
        {"anchor_hash": anchor, "user_id": user_id, "is_banned": False}
    )
    db.tables.setdefault("vfy_verification_states", []).append(
        {
            "identity_anchor_hash": anchor,
            "user_id": user_id,
            "status": "verified",
            "current_tier": 2,
        }
    )
    db.tables.setdefault("vfy_age_attestations", []).append(
        {
            "identity_anchor_hash": anchor,
            "band": band,
            "band_as_of": NOW.date(),
            "next_band_date": None,
            "engine_version": "test",
            "superseded_at": None,
        }
    )
    db.tables.setdefault("rsn_trust_scores", []).append(
        {
            "user_id": user_id,
            "score": 0,
            "band": "good_standing",
            "standing_tier": "verified",
        }
    )
    return user_id


def _client(db: StatefulFakeDb, user_id: str) -> TestClient:
    app = FastAPI()
    app.state.limiter = limiter
    app.include_router(social_router.router, prefix="/api/v1")
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[social_router._verified_claims] = lambda: {"sub": user_id}
    return TestClient(app)


def test_loaded_set_serves_through_listings_endpoints(tmp_path):
    db = StatefulFakeDb()
    staging_bridge.run_load(SupabaseStore(db), make_staging(tmp_path), NOW)

    top = _client(db, _seed_member(db, "age_21_plus"))
    resp = top.get("/api/v1/social/listings")
    assert resp.status_code == 200
    cards = resp.json()
    assert {c["title"] for c in cards} == {
        "New Year Storytime",
        "Winter Concert",
        "Online Talk",
    }
    nye = next(c for c in cards if c["title"] == "New Year Storytime")
    assert nye["attribution_text"] == "Listed from Library A"
    assert nye["primary_source_url"] == "https://a.example/a-nye"
    assert nye["venue_name"] == "Central Library"
    assert nye["starts_at"].startswith("2026-12-31")

    detail = top.get(f"/api/v1/social/listings/{nye['listing_id']}")
    assert detail.status_code == 200
    assert detail.json()["listing_id"] == nye["listing_id"]
    assert top.get(f"/api/v1/social/listings/{uuid4()}").status_code == 404

    # The unrated posture, over the real endpoint: a lower-band
    # member sees none of the indexed set until a rating pass runs.
    lower = _client(db, _seed_member(db, "age_16_17"))
    assert lower.get("/api/v1/social/listings").json() == []
