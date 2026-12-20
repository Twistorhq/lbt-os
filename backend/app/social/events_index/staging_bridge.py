"""TW-1830: the staging bridge connector (TW-1401 -> TW-651).

The launch event set does not originate in a TW-651 feed. It is
pulled, terms-checked per source, and kept current by the TW-1401
ingest lane in its own SQLite staging store (sources, pulls, events;
the registry is that lane's sources.json, mirrored into its sources
table). This connector is the load between the two stores: it reads
staging rows and hands them to the standing IngestPipeline as
ExtractedEvents, so silver merge, fingerprint dedupe, cancellation
propagation, and the fail-closed publish gate all behave exactly as
they do for a native feed. Nothing here writes gold directly; the
publish step owns gold, same as every other pipe.

Eligibility, decided at convert time (the localist deadline-noise
pattern: an ineligible item converts to nothing, it is not an error):

- status='active' AND quality_flag IS NULL loads as an active event.
  The flag is the staging lane's own quality mark (today:
  'suspect_internal', internal room bookings a library calendar
  mixes into its public feed). Flagged rows never load.
- status='cancelled' AND quality_flag IS NULL loads as a cancelled
  event, so a re-run propagates a source cancellation into silver
  and out of gold. A flagged-then-cancelled row never existed
  publicly and never loads at all.
- Sources load only when the staging registry says terms_status
  'accepted'. 'held' and 'rejected' sources are not registered here
  at all. An accepted source whose staging row is disabled (today:
  Ticketmaster, dark until the founder's Consumer Key lands)
  registers INACTIVE: the plumbing exists, the pipeline skips it,
  and the load re-run that follows its staging activation carries
  its rows with no code change. The mirror runs in reverse too: a
  source that leaves the accepted set (terms revoked) or is
  disabled after loading is deactivated here, and gold carried
  only by inactive sources is withdrawn in the same run.

Never-store discipline (spec 10.6) is by construction: the convert
step reads only fact columns (title, times, venue name, city,
neighborhood, category, source URL, status) and the bronze payload
it builds carries those same facts. Staging descriptions, images,
and cost text never cross into this layer.

Age bands: staging carries no minimum-age data. Its audience field
is target-audience text ("Kids (5-12)", "Early Learners (0-5)"),
not an attendance minimum, and the set contains no 18+/21+
restrictions to map. Extracted events therefore arrive unrated
(min_age_band stays None), the layer's designed posture for indexed
events (spec 5.9): unrated listings fail closed for members below
the top band until a rating pass rates them. This connector does
not invent ratings.

Source identity: the staging (source, source_event_id) pair is the
identity the load dedupes on, carried as the pipeline's
source_item_key; the staging raw_hash rides as the bronze
payload_hash, so an unchanged staging row is an unchanged item and
re-runs are idempotent by the pipeline's own hash check. The
evt_sources id for a staging source is a deterministic UUIDv5 of
its slug, so every load run, in every store, agrees on the row.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path
from typing import Callable

from .models import ExtractedEvent, SourceConfig, VenueFacts

CONNECTOR = "staging_bridge"
KIND = "api"
POLL_INTERVAL_SECONDS = 86_400  # the staging lane refreshes daily
_ID_NAMESPACE = uuid.UUID("7a1c1830-6510-4001-9000-000000000000")

_EVENT_COLUMNS = (
    "source_event_id, title, start_local, end_local, venue_name, city,"
    " neighborhood, category, status, quality_flag, source_url, raw_hash"
)


def source_id_for_slug(slug: str) -> str:
    """The deterministic evt_sources id for a staging source slug."""
    return str(uuid.uuid5(_ID_NAMESPACE, f"twistor-social-staging:{slug}"))


# ----------------------------------------------------------------------
# Staging reads (read-only; the staging lane owns its store)
# ----------------------------------------------------------------------


def _connect(staging_db: str | Path) -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{staging_db}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def read_staging_sources(staging_db: str | Path) -> list[dict]:
    """The staging registry rows the bridge may register: accepted only."""
    with _connect(staging_db) as conn:
        rows = conn.execute(
            "SELECT slug, name, attribution, homepage_url, terms_status, enabled"
            " FROM sources WHERE terms_status = 'accepted' ORDER BY id"
        ).fetchall()
    return [dict(r) for r in rows]


def read_staging_events(staging_db: str | Path, slug: str) -> list[dict]:
    """Every staging event row for one source, cancelled included.

    The pipeline's full-sync vanish sweep and the cancellation path
    both need the source's whole current set, not a date window;
    ended events are the publish gate's business, not the fetch's.
    """
    with _connect(staging_db) as conn:
        rows = conn.execute(
            f"SELECT {_EVENT_COLUMNS} FROM events"
            " WHERE source_id = (SELECT id FROM sources WHERE slug = ?)"
            " ORDER BY start_local",
            (slug,),
        ).fetchall()
    return [dict(r) for r in rows]


# ----------------------------------------------------------------------
# Connector surface (the pipeline's JSON-connector registry contract)
# ----------------------------------------------------------------------


def make_fetcher(staging_db: str | Path) -> Callable[[SourceConfig], str]:
    """The pipeline fetcher for every bridge source.

    One fetcher serves all bridge sources: the pipeline hands it the
    SourceConfig, whose config carries the staging slug to read.
    """

    def fetch(source: SourceConfig) -> str:
        slug = source.config.get("staging_slug")
        if not slug:
            raise ValueError(f"bridge source {source.id} has no staging_slug")
        return json.dumps({"events": read_staging_events(staging_db, slug)})

    return fetch


def feed_items(payload: dict) -> list[dict]:
    return list(payload.get("events", []))


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        # A naive staging timestamp is a broken row, not a UTC row:
        # assuming a zone would silently shift the event by hours.
        # Fail (None) and let the caller treat the row as unloadable.
        return None
    return dt


def convert_item(
    row: dict, source: SourceConfig, now: datetime
) -> list[ExtractedEvent]:
    """Convert one staging row; [] when the row is not loadable."""
    if row.get("quality_flag"):
        return []
    title = str(row.get("title") or "").strip()
    starts_at = _parse_dt(row.get("start_local"))
    if not title or starts_at is None:
        raise ValueError(
            f"staging event {row.get('source_event_id')!r} missing title/start"
        )
    ends_at = _parse_dt(row.get("end_local"))
    if ends_at is not None and ends_at < starts_at:
        ends_at = None  # a bad source range never blocks the listing
    raw_status = row.get("status")
    if raw_status == "cancelled":
        status = "cancelled"
    elif raw_status == "active":
        status = "active"
    else:
        # Fail closed on a status this layer does not know: an
        # unrecognized staging status is not loadable, never a
        # silent 'active'.
        return []
    facts = {
        "title": title,
        "start_local": row.get("start_local"),
        "end_local": row.get("end_local"),
        "venue_name": row.get("venue_name"),
        "city": row.get("city"),
        "neighborhood": row.get("neighborhood"),
        "category": row.get("category"),
        "source_url": row.get("source_url"),
        "status": status,
    }
    return [
        ExtractedEvent(
            source_item_key=str(row["source_event_id"]),
            title=title,
            starts_at=starts_at,
            ends_at=ends_at,
            venue=VenueFacts(
                name=row.get("venue_name"),
                city=row.get("city"),
                neighborhood=row.get("neighborhood"),
            ),
            category=row.get("category"),
            source_url=row.get("source_url"),
            status=status,
            payload_hash=str(row.get("raw_hash") or ""),
            bronze_payload=facts,
        )
    ]


# ----------------------------------------------------------------------
# Source sync and the load itself
# ----------------------------------------------------------------------


def sync_sources(store, staging_db: str | Path) -> list[SourceConfig]:
    """Register the staging registry's accepted sources in the store.

    Idempotent: the deterministic id means a re-run finds the same
    row, never a duplicate. First registration writes the full row;
    on later runs the field that syncs is the active flag, which
    mirrors the staging enabled flag (that mirror is the whole
    point: it is how a staging-side activation, Ticketmaster's,
    reaches this layer with no code change). Other registry fields
    are registration-time facts; changing one in the staging
    registry is an ops row update here, not a sync behavior.

    The mirror runs in reverse as well: a bridge source that is no
    longer in the staging accepted set (terms revoked, or the row
    removed from the registry) is deactivated here, so a revocation
    in the staging lane stops this layer loading it on the same
    re-run that would have carried an activation. Its published
    listings are withdrawn by run_load's withdrawal step.
    Returns the synced configs, active and inactive.
    """
    synced: list[SourceConfig] = []
    for row in read_staging_sources(staging_db):
        config = SourceConfig(
            id=source_id_for_slug(row["slug"]),
            name=row["name"],
            kind=KIND,
            connector=CONNECTOR,
            terms_posture="index_facts",
            attribution_label=row["attribution"],
            feed_url=row.get("homepage_url"),
            config={"full_sync": True, "staging_slug": row["slug"]},
            poll_interval_seconds=POLL_INTERVAL_SECONDS,
            active=bool(row["enabled"]),
        )
        existing = store.get_source(config.id)
        if existing is None:
            store.add_source(config)
        else:
            existing.name = config.name
            existing.kind = config.kind
            existing.connector = config.connector
            existing.terms_posture = config.terms_posture
            existing.attribution_label = config.attribution_label
            existing.feed_url = config.feed_url
            existing.config = config.config
            existing.poll_interval_seconds = config.poll_interval_seconds
            existing.active = config.active
            store.save_source(existing)
            config = existing
        synced.append(config)
    accepted_ids = {s.id for s in synced}
    for stored in store.all_sources():
        if (
            stored.connector == CONNECTOR
            and stored.id not in accepted_ids
            and stored.active
        ):
            stored.active = False
            store.save_source(stored)
    return synced


def _withdraw_inactive_gold(store) -> int:
    """Backstop: remove gold for listings no active source carries.

    The publish gate excludes inactive sources from its indexable
    set, so publish itself removes gold that only inactive sources
    carry, and rebuilds surviving merged gold from the active
    sources only. This step is the bridge's own guarantee on top
    of that, run after publish: any gold row still present for a
    listing whose sources are ALL inactive bridge sources is
    removed. A listing co-carried by any other source (an active
    bridge source, or a native source of any state) is not this
    step's to withdraw; the gate's indexable rule governs those.
    Returns the number withdrawn.
    """
    inactive = {
        s.id for s in store.all_sources() if s.connector == CONNECTOR and not s.active
    }
    if not inactive:
        return 0
    withdrawn = 0
    for listing in store.all_listings():
        if not listing.sources:
            continue
        if all(src.source_id in inactive for src in listing.sources):
            if store.gold_get(listing.id) is not None:
                store.gold_remove(listing.id)
                store.add_publish_log(listing.id, "removed", "source_inactive")
                withdrawn += 1
    return withdrawn


def run_load(store, staging_db: str | Path, now: datetime) -> dict:
    """One full load: sync sources, run each active source, publish.

    Repeatable and safe to re-run (the final pre-launch refresh is
    just another run): unchanged staging rows hash-match in bronze
    and come back 'unchanged', cancellations propagate, and publish
    rebuilds gold from silver through the gate every time. After
    publish, gold carried only by sources that have gone inactive
    is withdrawn (see _withdraw_inactive_gold).
    """
    from .pipeline import IngestPipeline  # lazy: pipeline imports us

    sources = sync_sources(store, staging_db)
    pipeline = IngestPipeline(store, fetchers={CONNECTOR: make_fetcher(staging_db)})
    reports: dict[str, dict] = {}
    for source in sources:
        if not source.active:
            reports[source.config["staging_slug"]] = {"status": "inactive"}
            continue
        report = pipeline.run_source(source.id, now)
        reports[source.config["staging_slug"]] = {
            "status": report.status,
            "fetched": report.fetched,
            "created": report.created,
            "updated": report.updated,
            "unchanged": report.unchanged,
            "cancelled": report.cancelled,
            "dead_lettered": report.dead_lettered,
        }
    publish = pipeline.publish(now)
    withdrawn = _withdraw_inactive_gold(store)
    return {"sources": reports, "publish": publish, "withdrawn": withdrawn}
