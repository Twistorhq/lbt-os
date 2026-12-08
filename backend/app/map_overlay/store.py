"""Normalized geo-event store for the Trades map overlay (TW-1778).

The fusion layer: SQLite (stdlib, $0, no service) holding every
layer's events in the one normalized shape, plus a fetch log per
layer. Both feeds in part 1 are full-snapshot feeds (NWS active
alerts, WZDx work zones), so a successful ingest REPLACES the layer's
event set: an event the feed no longer reports is gone, and an event
that remains keeps the newest fetch time.

Staleness lives here, not in the UI: every fetch attempt is logged
with its timestamp and outcome, and layer_status() compares the last
SUCCESSFUL fetch against the layer's stale_after_seconds from the
registry. A feed that stops refreshing ages into "stale" on its own
stored timestamps; a failed fetch never refreshes the clock and never
deletes the last good events.

Prepared by Twistor Holdings LLC
"""

from __future__ import annotations

import json
import sqlite3
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .models import GeoEvent
from .registry import LayerSpec

# Fail-safe stamp for a stored row whose fetched_at cannot be parsed
# (TW-1778 fix round, Rosa N5): the epoch reads as maximally stale,
# never fresh. Stamping datetime.now() here made a corrupt row look
# like a just-completed fetch.
UNKNOWN_FETCHED_AT = datetime(1970, 1, 1, tzinfo=timezone.utc)


@dataclass(frozen=True)
class LayerStatus:
    layer_id: str
    state: str  # "never_fetched" | "live" | "stale"
    last_fetched_at: datetime | None  # last SUCCESSFUL fetch
    last_attempt_at: datetime | None
    last_error: str | None
    age_seconds: float | None  # now - last_fetched_at
    event_count: int
    unlocated_count: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "layer_id": self.layer_id,
            "state": self.state,
            "last_fetched_at": _iso(self.last_fetched_at),
            "last_attempt_at": _iso(self.last_attempt_at),
            "last_error": self.last_error,
            "age_seconds": self.age_seconds,
            "event_count": self.event_count,
            "unlocated_count": self.unlocated_count,
        }


class GeoEventStore:
    """SQLite-backed normalized store. One instance per database path."""

    def __init__(self, path: str | Path):
        # TW-1778 fix round, Rosa Hold 1: the default store is shared
        # process-wide (service.get_default_store) and the read router's
        # sync endpoints run on FastAPI's threadpool, so the single
        # connection MUST be usable from threads other than its creator.
        # check_same_thread=False plus an RLock serializing every use of
        # the connection (sqlite3 connections are not safe for concurrent
        # use even with the thread check off).
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS geo_events (
                layer_id TEXT NOT NULL,
                source_event_id TEXT NOT NULL,
                source TEXT NOT NULL,
                kind TEXT NOT NULL,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                severity TEXT,
                geometry TEXT,
                event_start TEXT,
                event_end TEXT,
                source_updated_at TEXT,
                fetched_at TEXT NOT NULL,
                properties TEXT NOT NULL DEFAULT '{}',
                PRIMARY KEY (layer_id, source_event_id)
            );
            CREATE TABLE IF NOT EXISTS layer_fetches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                layer_id TEXT NOT NULL,
                fetched_at TEXT NOT NULL,
                ok INTEGER NOT NULL,
                event_count INTEGER,
                feed_updated_at TEXT,
                error TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_geo_events_layer
                ON geo_events (layer_id);
            CREATE INDEX IF NOT EXISTS idx_layer_fetches_layer
                ON layer_fetches (layer_id, id);
            """
        )
        self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # -- writes -----------------------------------------------------------

    def record_fetch(
        self,
        layer_id: str,
        fetched_at: datetime,
        ok: bool,
        event_count: int | None = None,
        feed_updated_at: datetime | None = None,
        error: str | None = None,
    ) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO layer_fetches"
                " (layer_id, fetched_at, ok, event_count, feed_updated_at, error)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (
                    layer_id,
                    fetched_at.isoformat(),
                    1 if ok else 0,
                    event_count,
                    _iso(feed_updated_at),
                    error,
                ),
            )
            self._conn.commit()

    def replace_layer_events(self, layer_id: str, events: list[GeoEvent]) -> None:
        """Snapshot replace: the layer's stored set becomes exactly the
        events from the latest successful fetch."""
        rows = [
            (
                e.layer_id,
                e.source_event_id,
                e.source,
                e.kind,
                e.title,
                e.description,
                e.severity,
                json.dumps(e.geometry) if e.geometry is not None else None,
                _iso(e.event_start),
                _iso(e.event_end),
                _iso(e.source_updated_at),
                e.fetched_at.isoformat(),
                json.dumps(e.properties),
            )
            for e in events
            if e.layer_id == layer_id
        ]
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM geo_events WHERE layer_id = ?", (layer_id,))
            self._conn.executemany(
                "INSERT INTO geo_events (layer_id, source_event_id, source,"
                " kind, title, description, severity, geometry, event_start,"
                " event_end, source_updated_at, fetched_at, properties)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                rows,
            )

    # -- reads ------------------------------------------------------------

    def events(
        self,
        layer_ids: list[str] | None = None,
        bbox: tuple[float, float, float, float] | None = None,
        include_unlocated: bool = False,
    ) -> list[GeoEvent]:
        """Stored events, optionally filtered by layer and bbox.

        bbox is (min_lon, min_lat, max_lon, max_lat); an event matches
        when any coordinate of its geometry falls inside. Unlocated
        events are excluded unless include_unlocated is set.
        """
        sql = "SELECT * FROM geo_events"
        params: list[Any] = []
        if layer_ids is not None:
            if not layer_ids:
                return []
            sql += f" WHERE layer_id IN ({', '.join('?' for _ in layer_ids)})"
            params.extend(layer_ids)
        sql += " ORDER BY layer_id, source_event_id"
        out: list[GeoEvent] = []
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        for row in rows:
            event = _row_to_event(row)
            if event.geometry is None:
                if include_unlocated:
                    out.append(event)
                continue
            if bbox is not None and not _geometry_in_bbox(event.geometry, bbox):
                continue
            out.append(event)
        return out

    def layer_status(self, spec: LayerSpec, now: datetime) -> LayerStatus:
        with self._lock:
            return self._layer_status_locked(spec, now)

    def _layer_status_locked(self, spec: LayerSpec, now: datetime) -> LayerStatus:
        last_ok = self._conn.execute(
            "SELECT fetched_at FROM layer_fetches WHERE layer_id = ? AND ok = 1"
            " ORDER BY id DESC LIMIT 1",
            (spec.layer_id,),
        ).fetchone()
        last_attempt = self._conn.execute(
            "SELECT fetched_at, ok, error FROM layer_fetches"
            " WHERE layer_id = ? ORDER BY id DESC LIMIT 1",
            (spec.layer_id,),
        ).fetchone()
        counts = self._conn.execute(
            "SELECT COUNT(*) AS n, SUM(geometry IS NULL) AS unlocated"
            " FROM geo_events WHERE layer_id = ?",
            (spec.layer_id,),
        ).fetchone()
        last_fetched = _parse(last_ok["fetched_at"]) if last_ok else None
        age = (now - last_fetched).total_seconds() if last_fetched else None
        if last_fetched is None:
            state = "never_fetched"
        elif age is not None and age <= spec.stale_after_seconds:
            state = "live"
        else:
            state = "stale"
        return LayerStatus(
            layer_id=spec.layer_id,
            state=state,
            last_fetched_at=last_fetched,
            last_attempt_at=_parse(last_attempt["fetched_at"])
            if last_attempt
            else None,
            last_error=(
                last_attempt["error"]
                if last_attempt and not last_attempt["ok"]
                else None
            ),
            age_seconds=age,
            event_count=int(counts["n"] or 0),
            unlocated_count=int(counts["unlocated"] or 0),
        )


def _row_to_event(row: sqlite3.Row) -> GeoEvent:
    from .adapters import parse_ts  # local import: adapters never imports store

    return GeoEvent(
        layer_id=row["layer_id"],
        source=row["source"],
        source_event_id=row["source_event_id"],
        kind=row["kind"],
        title=row["title"],
        description=row["description"],
        severity=row["severity"],
        geometry=json.loads(row["geometry"]) if row["geometry"] else None,
        event_start=parse_ts(row["event_start"]),
        event_end=parse_ts(row["event_end"]),
        source_updated_at=parse_ts(row["source_updated_at"]),
        # N5 fail-safe: an unparseable fetched_at stamps the epoch
        # sentinel (maximally stale), never "now".
        fetched_at=parse_ts(row["fetched_at"]) or UNKNOWN_FETCHED_AT,
        properties=json.loads(row["properties"] or "{}"),
    )


def _geometry_in_bbox(
    geometry: dict[str, Any], bbox: tuple[float, float, float, float]
) -> bool:
    min_lon, min_lat, max_lon, max_lat = bbox
    return any(
        min_lon <= lon <= max_lon and min_lat <= lat <= max_lat
        for lon, lat in _walk_coords(geometry.get("coordinates"))
    )


def _walk_coords(node: Any):
    if isinstance(node, (list, tuple)):
        if len(node) >= 2 and all(isinstance(v, (int, float)) for v in node[:2]):
            yield float(node[0]), float(node[1])
        else:
            for child in node:
                yield from _walk_coords(child)


def _parse(value: str | None) -> datetime | None:
    from .adapters import parse_ts

    return parse_ts(value)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None
