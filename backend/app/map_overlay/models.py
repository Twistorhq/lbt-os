"""Normalized geo-event model for the Trades map overlay (TW-1778).

One shape for every layer, so the map renders weather alerts and road
events through the same code path. Geometry is GeoJSON (RFC 7946) or
None: an event whose feed carries no geometry is stored unlocated and
counted, never geocoded into a guessed position (TW-1737 fence).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class GeoEvent:
    """A single normalized geo-event in the fusion store."""

    layer_id: str  # registry layer this event belongs to (attribution)
    source: str  # human source name from the registry record
    source_event_id: str  # the feed's own id for this event
    kind: str  # feed-native kind, e.g. "Winter Storm Warning", "work-zone"
    title: str
    description: str
    severity: str | None
    geometry: dict[str, Any] | None  # GeoJSON geometry, or None = unlocated
    event_start: datetime | None
    event_end: datetime | None
    source_updated_at: datetime | None  # when the feed last touched it
    fetched_at: datetime  # when WE fetched it; the staleness clock
    properties: dict[str, Any] = field(default_factory=dict)  # feed extras

    @property
    def located(self) -> bool:
        return self.geometry is not None

    def to_dict(self) -> dict[str, Any]:
        return {
            "layer_id": self.layer_id,
            "source": self.source,
            "source_event_id": self.source_event_id,
            "kind": self.kind,
            "title": self.title,
            "description": self.description,
            "severity": self.severity,
            "geometry": self.geometry,
            "located": self.located,
            "event_start": _iso(self.event_start),
            "event_end": _iso(self.event_end),
            "source_updated_at": _iso(self.source_updated_at),
            "fetched_at": _iso(self.fetched_at),
            "properties": self.properties,
        }


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None
