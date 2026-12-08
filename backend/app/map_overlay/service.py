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
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import adapters
from .registry import LAYERS, enabled_layers, get_layer, resolve_layer_id
from .store import UNKNOWN_FETCHED_AT, GeoEventStore, _walk_coords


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
                # N6 (fix round): the registry stale budget is the single
                # source of truth for freshness; ttl_ms is the same value
                # in the UI's units so Sofia's layerFreshness can consume
                # it instead of her hardcoded 5-minute TTL.
                "ttl_ms": spec.stale_after_seconds * 1000,
                "license": spec.license,
            }
        )
        out.append(record)
    return out


def validate_bbox(
    bbox: tuple[float, float, float, float],
) -> tuple[float, float, float, float]:
    """Reject inverted / out-of-range boxes with ValueError (router: 422).

    TW-1778 fix round, Rosa N4: an inverted or out-of-range bbox used to
    silently return an empty event list, indistinguishable from "no
    events here". bbox is (min_lon, min_lat, max_lon, max_lat).
    """
    min_lon, min_lat, max_lon, max_lat = bbox
    if not (-180.0 <= min_lon <= 180.0 and -180.0 <= max_lon <= 180.0):
        raise ValueError("bbox longitudes must be within [-180, 180]")
    if not (-90.0 <= min_lat <= 90.0 and -90.0 <= max_lat <= 90.0):
        raise ValueError("bbox latitudes must be within [-90, 90]")
    if min_lon >= max_lon or min_lat >= max_lat:
        raise ValueError("bbox minimums must be below maximums (not inverted)")
    return bbox


def first_coordinate(geometry: dict[str, Any] | None) -> tuple[float, float] | None:
    """First (lat, lon) carried by a GeoJSON geometry, or None.

    Deriving a point from the feed's own carried geometry is NOT
    geocoding: no address or zone name is ever resolved to coordinates.
    """
    if not geometry:
        return None
    for lon, lat in _walk_coords(geometry.get("coordinates")):
        return lat, lon
    return None


def tradeview_payload(
    store: GeoEventStore,
    requested_layer_id: str,
    *,
    lat: float | None = None,
    lon: float | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """One layer in Sofia's frontend envelope (TW-1778 fix round, Hold 2).

    Shape: {layer, source:{name,url}, fetchedAt, staleAfterSeconds,
    ttlMs, events:[{id, layer, title, detail, severity, lat, lon,
    geometry, startsAt, endsAt, source:{name,url}, fetchedAt}],
    droppedCount}.

    - `layer` (envelope and per-event) echoes the id the CALLER asked
      for, alias included: her normalizer drops events whose layer
      differs from the requested one.
    - Envelope fetchedAt is the layer's last SUCCESSFUL fetch from the
      fetch log, never request time, so a dead feed ages honestly.
    - lat/lon translate to an internal bbox around the point; with no
      point, the layer's full stored set is served (the map clips).
    - Events with no carried geometry cannot be placed; they are not
      served as pins and are counted in droppedCount.
    """
    now = now or datetime.now(timezone.utc)
    canonical_id = resolve_layer_id(requested_layer_id)
    spec = get_layer(canonical_id)  # KeyError on unknown layer -> 422
    status = store.layer_status(spec, now)
    source = {"name": spec.source, "url": spec.terms_url}
    bbox: tuple[float, float, float, float] | None = None
    if lat is not None and lon is not None:
        bbox = validate_bbox(
            (
                max(-180.0, lon - 0.75),
                max(-90.0, lat - 0.5),
                min(180.0, lon + 0.75),
                min(90.0, lat + 0.5),
            )
        )
    events: list[dict[str, Any]] = []
    dropped = 0
    if spec.enabled:
        for event in store.events(
            layer_ids=[canonical_id], bbox=bbox, include_unlocated=True
        ):
            point = first_coordinate(event.geometry)
            if point is None:
                dropped += 1
                continue
            ev_lat, ev_lon = point
            events.append(
                {
                    "id": event.source_event_id,
                    "layer": requested_layer_id,
                    "title": event.title,
                    "detail": event.description,
                    "severity": event.severity or "",
                    "lat": ev_lat,
                    "lon": ev_lon,
                    "geometry": event.geometry,
                    "startsAt": _iso(event.event_start),
                    "endsAt": _iso(event.event_end),
                    "source": source,
                    "fetchedAt": (
                        None
                        if event.fetched_at == UNKNOWN_FETCHED_AT
                        else event.fetched_at.isoformat()
                    ),
                }
            )
    return {
        "layer": requested_layer_id,
        "source": source,
        "fetchedAt": _iso(status.last_fetched_at),
        "staleAfterSeconds": spec.stale_after_seconds,
        "ttlMs": spec.stale_after_seconds * 1000,
        "events": events,
        "droppedCount": dropped,
    }


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


_DEFAULT_STORE: GeoEventStore | None = None
_DEFAULT_STORE_LOCK = threading.Lock()


def get_default_store() -> GeoEventStore:
    """Process-wide store for the read router.

    Path from LBT_MAP_OVERLAY_DB_PATH, defaulting to a package-local
    file. Part 1 plumbing: ingest is run by worker/cron, reads serve
    whatever the store holds, including an honest empty/stale state.
    """
    global _DEFAULT_STORE
    if _DEFAULT_STORE is None:
        with _DEFAULT_STORE_LOCK:  # double-checked: one creator thread
            if _DEFAULT_STORE is None:
                path = os.environ.get("LBT_MAP_OVERLAY_DB_PATH") or str(
                    Path(__file__).with_name("map_overlay.sqlite3")
                )
                _DEFAULT_STORE = GeoEventStore(path)
    return _DEFAULT_STORE


__all__ = [
    "IngestResult",
    "first_coordinate",
    "get_default_store",
    "ingest_all",
    "ingest_layer",
    "layer_statuses",
    "list_events",
    "tradeview_payload",
    "validate_bbox",
]
