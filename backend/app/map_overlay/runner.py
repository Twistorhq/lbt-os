"""Ingest runner for the Trades map overlay (TW-1778 fix round, Rosa N3).

The named entry point the deploy schedules. Before this module, nothing
in the codebase called ingest_all/ingest_layer, so a deployed store sat
at never_fetched forever.

Run it on each layer's registry refresh cadence (or simply every
minute — ingest is a snapshot replace and a failed fetch only logs):

    python -m app.map_overlay.runner                 # all enabled layers
    python -m app.map_overlay.runner --layer weather_alerts

Exit code is 0 when every enabled layer fetched ok (or was skipped as
disabled), 1 when any fetch errored — the last good events stay in the
store either way and the layer ages into stale on its stored clock.

Scheduler wiring inside the app process (APScheduler job calling
run_once) is the named follow-up on TW-1778; this CLI is the contract
that wiring (or cron / a Fly machine / systemd timer) schedules.

Prepared by Twistor Holdings LLC
"""

from __future__ import annotations

import argparse
import sys
from typing import Any

from . import adapters, service
from .store import GeoEventStore


def run_once(
    store: GeoEventStore,
    *,
    layer_id: str | None = None,
    fetcher: adapters.Fetcher = adapters.fetch_json,
) -> list[service.IngestResult]:
    """One ingest pass: a single layer, or every enabled layer."""
    if layer_id is not None:
        return [service.ingest_layer(layer_id, store=store, fetcher=fetcher)]
    return service.ingest_all(store=store, fetcher=fetcher)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="map-overlay-runner",
        description="Fetch every enabled overlay feed into the geo-event store.",
    )
    parser.add_argument("--layer", default=None, help="single registry layer id")
    args = parser.parse_args(argv)
    results = run_once(service.get_default_store(), layer_id=args.layer)
    failed = False
    for result in results:
        line: dict[str, Any] = {
            "layer": result.layer_id,
            "status": result.status,
            "events": result.event_count,
        }
        if result.error:
            line["error"] = result.error
            failed = True
        print(line)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
