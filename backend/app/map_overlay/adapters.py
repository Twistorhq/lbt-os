"""Feed adapters for the Trades map overlay (TW-1778).

One parser per feed format. A parser takes the raw payload plus the
fetch timestamp and returns normalized GeoEvents; it never sees the
store and never decides freshness. Fetching is stdlib urllib with an
identifying User-Agent (the NWS API requires one; every feed gets one).

Feeds carry their own geometry. Nothing here geocodes an address or a
zone name into coordinates: no phone-home geocoder, by fence.

Prepared by Twistor Holdings LLC
"""

from __future__ import annotations

import json
import urllib.request
from datetime import datetime, timezone
from typing import Any, Callable

from .models import GeoEvent
from .registry import LayerSpec

USER_AGENT = "TwistorTrades-MapOverlay/1.0 (Twistor Holdings LLC)"

Fetcher = Callable[[str], dict[str, Any]]
Parser = Callable[[dict[str, Any], LayerSpec, datetime], "ParseResult"]


class ParseResult:
    """Events parsed from one payload, plus the feed's own update stamp."""

    def __init__(self, events: list[GeoEvent], feed_updated_at: datetime | None):
        self.events = events
        self.feed_updated_at = feed_updated_at


def fetch_json(url: str, timeout: float = 20.0) -> dict[str, Any]:
    """GET a public feed as JSON. Raises on HTTP or parse failure."""
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/geo+json, application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def parse_ts(value: Any) -> datetime | None:
    """Parse an ISO-8601 timestamp into an aware UTC datetime, or None."""
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


# ---------------------------------------------------------------------------
# NOAA National Weather Service active alerts (GeoJSON, public domain)
# ---------------------------------------------------------------------------


def parse_nws_alerts(
    payload: dict[str, Any], spec: LayerSpec, fetched_at: datetime
) -> ParseResult:
    events: list[GeoEvent] = []
    for feature in payload.get("features") or []:
        if not isinstance(feature, dict):
            continue
        props = feature.get("properties") or {}
        source_id = props.get("id") or feature.get("id")
        if not source_id:
            continue  # an event we cannot attribute or dedupe is not stored
        geometry = feature.get("geometry")
        if not isinstance(geometry, dict):
            geometry = None  # zone-based alert: stored unlocated, counted
        events.append(
            GeoEvent(
                layer_id=spec.layer_id,
                source=spec.source,
                source_event_id=str(source_id),
                kind=str(props.get("event") or "Weather alert"),
                title=str(
                    props.get("headline") or props.get("event") or "Weather alert"
                ),
                description=str(props.get("description") or ""),
                severity=props.get("severity"),
                geometry=geometry,
                event_start=parse_ts(props.get("onset"))
                or parse_ts(props.get("effective")),
                event_end=parse_ts(props.get("expires")) or parse_ts(props.get("ends")),
                source_updated_at=parse_ts(props.get("sent")),
                fetched_at=fetched_at,
                properties={
                    "area_desc": props.get("areaDesc"),
                    "certainty": props.get("certainty"),
                    "urgency": props.get("urgency"),
                    "instruction": props.get("instruction"),
                },
            )
        )
    return ParseResult(events, parse_ts(payload.get("updated")))


# ---------------------------------------------------------------------------
# WZDx v4 Work Zone Feed (GeoJSON, producer-declared license)
# ---------------------------------------------------------------------------

_WZDx_IMPACT_SEVERITY = {
    "all-lanes-closed": "high",
    "some-lanes-closed": "moderate",
    "some-lanes-open": "low",
    "alternating-one-way": "moderate",
}


def parse_wzdx_workzone(
    payload: dict[str, Any], spec: LayerSpec, fetched_at: datetime
) -> ParseResult:
    events: list[GeoEvent] = []
    for feature in payload.get("features") or []:
        if not isinstance(feature, dict):
            continue
        props = feature.get("properties") or {}
        core = props.get("core_details") or {}
        source_id = feature.get("id")
        if not source_id:
            continue
        geometry = feature.get("geometry")
        if not isinstance(geometry, dict):
            geometry = None
        roads = [str(r) for r in (core.get("road_names") or []) if r]
        direction = core.get("direction")
        kind = str(core.get("event_type") or "road-event")
        title = kind.replace("-", " ").title()
        if roads:
            title = f"{title} on {roads[0]}"
        if direction:
            title = f"{title} ({direction})"
        impact = props.get("vehicle_impact")
        events.append(
            GeoEvent(
                layer_id=spec.layer_id,
                source=spec.source,
                source_event_id=str(source_id),
                kind=kind,
                title=title,
                description=str(core.get("description") or ""),
                severity=_WZDx_IMPACT_SEVERITY.get(impact)
                if isinstance(impact, str)
                else None,
                geometry=geometry,
                event_start=parse_ts(props.get("start_date")),
                event_end=parse_ts(props.get("end_date")),
                source_updated_at=parse_ts(core.get("update_date")),
                fetched_at=fetched_at,
                properties={
                    "road_names": roads,
                    "direction": direction,
                    "vehicle_impact": impact,
                    "types_of_work": props.get("types_of_work") or [],
                    "restrictions": props.get("restrictions") or [],
                },
            )
        )
    info = payload.get("road_event_feed_info") or {}
    return ParseResult(events, parse_ts(info.get("update_date")))


PARSERS: dict[str, Parser] = {
    "nws_alerts": parse_nws_alerts,
    "wzdx_workzone": parse_wzdx_workzone,
}
