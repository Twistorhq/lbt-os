#!/usr/bin/env python
"""TW-1830: load the TW-1401 staging event set into the TW-651 store.

Reads the staging lane's SQLite store (read-only) and runs the
staging bridge (app.social.events_index.staging_bridge) against the
chosen EventsStore: the pipeline merges staging rows into silver
with provenance, and the publish step promotes them to gold through
the provenance gate. The member API reads gold, so a completed run
is the launch-build load.

Repeatable by design: re-running is the final pre-launch refresh.
Unchanged staging rows hash-match and come back unchanged;
cancellations propagate; nothing duplicates.

Stores:
  --store memory    MemoryStore (local proof; nothing persists)
  --store supabase  SupabaseStore over app.database.get_db() (the
                    production run; requires the events migrations
                    applied and the service-role env configured)

The verification section compares the loaded gold set against the
staging set for a date window (default: the launch window,
2026-12-26 to 2027-01-04) through silver provenance, so a staging
event carried by a merged listing still counts as represented.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.social.events_index import staging_bridge  # noqa: E402
from app.social.events_index.store import MemoryStore, SupabaseStore  # noqa: E402

DENVER = ZoneInfo("America/Denver")


def _window_bounds(start: str, end: str) -> tuple[datetime, datetime]:
    start_dt = datetime.combine(
        datetime.fromisoformat(start).date(), time.min, tzinfo=DENVER
    )
    end_dt = datetime.combine(
        datetime.fromisoformat(end).date() + timedelta(days=1),
        time.min,
        tzinfo=DENVER,
    )
    return start_dt, end_dt


def verify_window(store, staging_db: str, start: str, end: str, now: datetime) -> dict:
    """Exact completeness check for one window, through provenance.

    Expected: staging rows in the window that are active, unflagged,
    and not ended at the load instant (the gate's own rule).
    Represented: those whose (source, source_event_id) appears among
    the sources of a gold listing.
    """
    from app.social.events_index.staging_bridge import (
        read_staging_events,
        read_staging_sources,
        source_id_for_slug,
    )

    lo, hi = _window_bounds(start, end)
    represented: set[tuple[str, str]] = set()
    for listing in store.all_listings():
        if store.gold_get(listing.id) is None:
            continue
        for src in listing.sources:
            represented.add((src.source_id, src.source_item_key))
    expected: list[tuple[str, str, str]] = []
    missing: list[dict] = []
    for source in read_staging_sources(staging_db):
        if not source["enabled"]:
            continue
        sid = source_id_for_slug(source["slug"])
        for row in read_staging_events(staging_db, source["slug"]):
            if row["status"] != "active" or row["quality_flag"]:
                continue
            starts = datetime.fromisoformat(row["start_local"])
            if starts.tzinfo is None:
                starts = starts.replace(tzinfo=DENVER)
            ends = (
                datetime.fromisoformat(row["end_local"]) if row["end_local"] else starts
            )
            if ends.tzinfo is None:
                ends = ends.replace(tzinfo=DENVER)
            if not (lo <= starts < hi) or ends < now:
                continue
            key = (source["slug"], str(row["source_event_id"]))
            expected.append(key)
            if (sid, str(row["source_event_id"])) not in represented:
                missing.append(
                    {
                        "source": source["slug"],
                        "title": row["title"],
                        "start_local": row["start_local"],
                    }
                )
    return {
        "window": f"{start}..{end}",
        "expected": len(expected),
        "represented": len(expected) - len(missing),
        "missing": missing,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Load the TW-1401 staging event set into the TW-651 store."
    )
    parser.add_argument(
        "--staging-db",
        default=os.environ.get("TWISTOR_EVENTS_STAGING_DB"),
        help="Path to the staging SQLite store (or TWISTOR_EVENTS_STAGING_DB).",
    )
    parser.add_argument(
        "--store",
        choices=("memory", "supabase"),
        default="memory",
        help="Target store (default: memory, the safe local proof).",
    )
    parser.add_argument(
        "--now",
        help="Load instant, ISO 8601 (default: now, UTC). Pin it for proofs.",
    )
    parser.add_argument("--window-start", default="2026-12-26")
    parser.add_argument("--window-end", default="2027-01-04")
    parser.add_argument("--json", action="store_true", help="Machine-readable report.")
    args = parser.parse_args()

    if not args.staging_db:
        raise SystemExit("--staging-db (or TWISTOR_EVENTS_STAGING_DB) is required")
    if not Path(args.staging_db).exists():
        raise SystemExit(f"staging store not found: {args.staging_db}")

    now = (
        datetime.fromisoformat(args.now.replace("Z", "+00:00"))
        if args.now
        else datetime.now(timezone.utc)
    )
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)

    if args.store == "supabase":
        from app.database import get_db

        store = SupabaseStore(get_db())
    else:
        store = MemoryStore()

    result = staging_bridge.run_load(store, args.staging_db, now)
    verification = verify_window(
        store, args.staging_db, args.window_start, args.window_end, now
    )
    report = {
        "store": args.store,
        "now": now.isoformat(),
        "gold_total": len(store.gold_rows()),
        **result,
        "verification": verification,
    }
    if args.json:
        print(json.dumps(report, indent=2, default=str))
    else:
        print(f"TW-1830 staging load -> {args.store} store at {report['now']}")
        for slug, rep in result["sources"].items():
            print(f"  {slug}: {rep}")
        print(f"  publish: {result['publish']}")
        print(f"  withdrawn (inactive sources): {result['withdrawn']}")
        print(f"  gold rows total: {report['gold_total']}")
        v = verification
        print(
            f"  window {v['window']}: expected {v['expected']},"
            f" represented {v['represented']}, missing {len(v['missing'])}"
        )
        for item in v["missing"][:10]:
            print(f"    MISSING: {item}")
    return 0 if not verification["missing"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
