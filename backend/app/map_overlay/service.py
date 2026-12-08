"""Ingest + read service for the Trades map overlay (TW-1778).

ingest_layer() is the only write path: registry record -> adapter
fetch -> parse -> snapshot-replace in the store -> fetch logged with
its timestamp either way. A failed fetch is recorded and the last
good events stay; the layer then ages into stale on the stored clock
instead of silently looking live.

Reads (list_events / layer_statuses) hit ONLY the store. The map
never talks to a raw feed; that is the fusion pattern.

Prepared by Twistor Holdings LLC
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import adapters
from .registry import LAYERS, enabled_layers, get_layer
from .store import GeoEventStore


@dataclass(frozen=True)
class IngestResult:
    layer_id: str
    status: str  # "ok" | "error" | "skipped_disabled"
    event_count: int = 0
    error: str | None = None


def ingest_layer(
    layer_id: str,
    *,
    store: GeoEventStore,
    fetcher: adapters.Fetcher = adapters.fetch_json,
    now: datetime | None = None,
    area: str | None = None,
) -> IngestResult:
    """Fetch one layer's feed and land it in the normalized store."""
    spec = get_layer(layer_id)
    if not spec.enabled:
        return IngestResult(layer_id, "skipped_disabled")
    fetched_at = now or datetime.now(timezone.utc)
    url = spec.feed_url
    if "{area}" in url:
        url = url.format(area=area or spec.default_area or "")
    try:
        payload = fetcher(url)
        result = adapters.PARSERS[spec.adapter](payload, spec, fetched_at)
    except Exception as exc:  # feed down / bad payload: log, keep last good
        store.record_fetch(layer_id, fetched_at, ok=False, error=str(exc)[:500])
        return IngestResult(layer_id, "error", error=str(exc)[:500])
    store.replace_layer_events(layer_id, result.events)
    store.record_fetch(
        layer_id,
        fetched_at,
        ok=True,
        event_count=len(result.events),
        feed_updated_at=result.feed_updated_at,
    )
    return IngestResult(layer_id, "ok", event_count=len(result.events))


def ingest_all(
    *,
    store: GeoEventStore,
    fetcher: adapters.Fetcher = adapters.fetch_json,
    now: datetime | None = None,
) -> list[IngestResult]:
    return [
        ingest_layer(spec.layer_id, store=store, fetcher=fetcher, now=now)
        for spec in enabled_layers()
    ]


def list_events(
    store: GeoEventStore,
    *,
    layer_ids: list[str] | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    include_unlocated: bool = False,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Events for the map, each stamped with its layer's freshness.

    Disabled layers never serve events: toggling a layer off in the
    registry takes it off the map at the data layer, not just in UI.
    """
    now = now or datetime.now(timezone.utc)
    if layer_ids is None:
        layer_ids = [spec.layer_id for spec in enabled_layers()]
    else:
        layer_ids = [
            lid for lid in layer_ids if LAYERS.get(lid) and LAYERS[lid].enabled
        ]
    statuses = {
        spec.layer_id: store.layer_status(spec, now) for spec in enabled_layers()
    }
    out: list[dict[str, Any]] = []
    for event in store.events(
        layer_ids=layer_ids, bbox=bbox, include_unlocated=include_unlocated
    ):
        record = event.to_dict()
        status = statuses.get(event.layer_id)
        record["layer_state"] = status.state if status else "unknown"
        record["layer_age_seconds"] = status.age_seconds if status else None
        out.append(record)
    return out


def layer_statuses(
    store: GeoEventStore, *, now: datetime | None = None
) -> list[dict[str, Any]]:
    """Registry records merged with live store health, stale included."""
    now = now or datetime.now(timezone.utc)
    out: list[dict[str, Any]] = []
    for spec in LAYERS.values():
        status = store.layer_status(spec, now)
        record = status.to_dict()
        record.update(
            {
                "name": spec.name,
                "source": spec.source,
                "enabled": spec.enabled,
                "refresh_cadence_seconds": spec.refresh_cadence_seconds,
                "stale_after_seconds": spec.stale_after_seconds,
                "license": spec.license,
            }
        )
        out.append(record)
    return out


_DEFAULT_STORE: GeoEventStore | None = None


def get_default_store() -> GeoEventStore:
    """Process-wide store for the read router.

    Path from LBT_MAP_OVERLAY_DB_PATH, defaulting to a package-local
    file. Part 1 plumbing: ingest is run by worker/cron, reads serve
    whatever the store holds, including an honest empty/stale state.
    """
    global _DEFAULT_STORE
    if _DEFAULT_STORE is None:
        path = os.environ.get("LBT_MAP_OVERLAY_DB_PATH") or str(
            Path(__file__).with_name("map_overlay.sqlite3")
        )
        _DEFAULT_STORE = GeoEventStore(path)
    return _DEFAULT_STORE


__all__ = [
    "IngestResult",
    "get_default_store",
    "ingest_all",
    "ingest_layer",
    "layer_statuses",
    "list_events",
]
