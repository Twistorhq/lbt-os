"""TW-1778 proof: OSIRIS-pattern map overlay plumbing for Trades.

Fixtures are REAL feed payloads captured live on 2026-12-08 through
the module's own fetcher (no hand-written sample data):
- nws_alerts_live.json: api.weather.gov active alerts for Florida,
  trimmed to 4 features (3 Flood Warnings with Polygon geometry,
  1 Coastal Flood Advisory with no geometry).
- wzdx_kansas_live.json: Kansas DOT WZDx v4.0 feed, trimmed to the
  first 10 of 280 live features; feed header (CC0 license, publisher,
  update stamp) intact.

Proof bar (TW-1751 standard):
(a) both layers ingest real feed data into the normalized store;
(b) a layer's events are attributable and toggleable at the data layer;
(c) a feed that stops refreshing is detectable as stale from the
    stored timestamps.
"""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.map_overlay import service
from app.map_overlay.registry import LAYERS
from app.map_overlay.store import GeoEventStore

FIXTURES = Path(__file__).parent / "fixtures" / "map_overlay"
NOW = datetime(2026, 12, 8, 19, 0, tzinfo=timezone.utc)

NWS_PAYLOAD = json.loads((FIXTURES / "nws_alerts_live.json").read_text())
WZDx_PAYLOAD = json.loads((FIXTURES / "wzdx_kansas_live.json").read_text())


def _fetcher(url: str):
    if "api.weather.gov" in url:
        return NWS_PAYLOAD
    if "carsprogram.org" in url:
        return WZDx_PAYLOAD
    raise AssertionError(f"unexpected fetch in test: {url}")


@pytest.fixture()
def store(tmp_path):
    s = GeoEventStore(tmp_path / "overlay.sqlite3")
    yield s
    s.close()


def _ingest_both(store, now=NOW):
    return {
        r.layer_id: r
        for r in service.ingest_all(store=store, fetcher=_fetcher, now=now)
    }


# (a) both layers ingest real feed data into the normalized store -------


def test_both_layers_ingest_real_feed_data(store):
    results = _ingest_both(store)
    assert results["weather_alerts"].status == "ok"
    assert results["road_events_wzdx"].status == "ok"

    nws_unique_ids = {
        (f.get("properties") or {}).get("id") or f.get("id")
        for f in NWS_PAYLOAD["features"]
    }
    assert results["weather_alerts"].event_count == len(nws_unique_ids)
    assert results["road_events_wzdx"].event_count == len(WZDx_PAYLOAD["features"])

    weather = store.events(layer_ids=["weather_alerts"], include_unlocated=True)
    roads = store.events(layer_ids=["road_events_wzdx"])
    assert {e.kind for e in weather} == {"Flood Warning", "Coastal Flood Advisory"}
    assert all(e.source.startswith("NOAA") for e in weather)
    assert all(e.fetched_at == NOW for e in weather + roads)
    assert all(e.geometry is not None for e in roads)
    assert {e.geometry["type"] for e in roads} <= {"LineString", "MultiPoint", "Point"}

    located_weather = store.events(layer_ids=["weather_alerts"])
    unlocated = [e for e in weather if e.geometry is None]
    assert len(located_weather) == 3  # the three polygon Flood Warnings
    assert len(unlocated) == 1  # zone-based advisory: stored, not placed
    assert all(e.geometry["type"] == "Polygon" for e in located_weather)


def test_snapshot_replace_drops_events_the_feed_no_longer_reports(store):
    _ingest_both(store)
    shrunk = dict(WZDx_PAYLOAD)
    shrunk["features"] = WZDx_PAYLOAD["features"][:4]
    service.ingest_layer(
        "road_events_wzdx",
        store=store,
        fetcher=lambda url: shrunk,
        now=NOW + timedelta(minutes=1),
    )
    assert len(store.events(layer_ids=["road_events_wzdx"])) == 4


# (b) attributable and toggleable at the data layer ---------------------


def test_events_are_attributable_per_layer(store):
    _ingest_both(store)
    listed = service.list_events(store, now=NOW)
    by_layer = {}
    for record in listed:
        by_layer.setdefault(record["layer_id"], []).append(record)
    assert set(by_layer) == {"weather_alerts", "road_events_wzdx"}
    for layer_id, records in by_layer.items():
        assert all(r["source"] == LAYERS[layer_id].source for r in records)
        assert all(r["layer_state"] == "live" for r in records)
    # Layer filter returns exactly one layer's events.
    only_roads = service.list_events(store, layer_ids=["road_events_wzdx"], now=NOW)
    assert only_roads and all(r["layer_id"] == "road_events_wzdx" for r in only_roads)


def test_bbox_filter_uses_stored_geometry(store):
    _ingest_both(store)
    # First Kansas feature sits near lon -95.41, lat 37.79.
    inside = service.list_events(
        store, layer_ids=["road_events_wzdx"], bbox=(-96.0, 37.0, -95.0, 38.5), now=NOW
    )
    outside = service.list_events(
        store,
        layer_ids=["road_events_wzdx"],
        bbox=(-105.0, 39.0, -104.0, 40.0),
        now=NOW,
    )
    assert inside
    assert outside == []


def test_disabled_layer_never_ingests_and_never_serves(store):
    # road_events_cdot ships disabled in the registry (CDOT key fence).
    result = service.ingest_layer(
        "road_events_cdot", store=store, fetcher=_fetcher, now=NOW
    )
    assert result.status == "skipped_disabled"
    _ingest_both(store)
    listed = service.list_events(store, layer_ids=["road_events_cdot"], now=NOW)
    assert listed == []
    statuses = {s["layer_id"]: s for s in service.layer_statuses(store, now=NOW)}
    assert statuses["road_events_cdot"]["enabled"] is False
    assert "needapikey=true" in LAYERS["road_events_cdot"].license


# (c) staleness is detectable from stored timestamps ---------------------


def test_feed_that_stops_refreshing_goes_stale(store):
    _ingest_both(store, now=NOW)
    fresh = {s["layer_id"]: s for s in service.layer_statuses(store, now=NOW)}
    assert fresh["weather_alerts"]["state"] == "live"
    assert fresh["road_events_wzdx"]["state"] == "live"

    later = NOW + timedelta(hours=2)  # beyond both layers' stale_after
    aged = {s["layer_id"]: s for s in service.layer_statuses(store, now=later)}
    assert aged["weather_alerts"]["state"] == "stale"
    assert aged["road_events_wzdx"]["state"] == "stale"
    assert aged["weather_alerts"]["age_seconds"] == 7200.0
    # Events themselves carry the stale stamp at read time.
    listed = service.list_events(store, now=later)
    assert listed and all(r["layer_state"] == "stale" for r in listed)


def test_failed_fetch_keeps_last_good_events_and_ages_the_layer(store):
    _ingest_both(store, now=NOW)

    def down(url: str):
        raise OSError("feed unreachable")

    result = service.ingest_layer(
        "weather_alerts", store=store, fetcher=down, now=NOW + timedelta(minutes=5)
    )
    assert result.status == "error"
    # Last good events survive the outage...
    status = {
        s["layer_id"]: s
        for s in service.layer_statuses(store, now=NOW + timedelta(minutes=5))
    }["weather_alerts"]
    assert status["event_count"] > 0
    assert status["last_error"] == "feed unreachable"
    # ...but the staleness clock runs from the last SUCCESS, not the attempt.
    assert status["last_fetched_at"] == NOW.isoformat()
    aged = {
        s["layer_id"]: s
        for s in service.layer_statuses(store, now=NOW + timedelta(hours=2))
    }["weather_alerts"]
    assert aged["state"] == "stale"


def test_never_fetched_layer_reports_never_fetched(store):
    statuses = {s["layer_id"]: s for s in service.layer_statuses(store, now=NOW)}
    assert statuses["weather_alerts"]["state"] == "never_fetched"
    assert statuses["weather_alerts"]["event_count"] == 0
    assert statuses["weather_alerts"]["age_seconds"] is None


def test_registry_records_carry_terms_and_cadence():
    for layer_id in ("weather_alerts", "road_events_wzdx"):
        spec = LAYERS[layer_id]
        assert spec.enabled
        assert spec.license and spec.terms_url
        assert spec.terms_verified_on == "2026-12-08"
        assert 0 < spec.refresh_cadence_seconds < spec.stale_after_seconds
