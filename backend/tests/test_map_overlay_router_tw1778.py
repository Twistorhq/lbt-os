"""TW-1778 fix round: router-level proof for Rosa's HOLD items.

Hold 1: the shared store is exercised through the actual FastAPI app
from multiple threads — the pre-fix store raised
sqlite3.ProgrammingError on every non-creating thread.
Hold 2: GET /api/v1/tradeview/geo-events serves ONE layer per call in
Sofia's envelope, from real stored fixture data (captured NWS / WZDx
payloads), with fetchedAt = last SUCCESSFUL fetch.
Nits: bbox 422 (N4), corrupt fetched_at never reads fresh (N5),
registry TTL exposed in the envelope (N6), ingest runner exists (N3).
"""

import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.auth import AuthContext, get_auth
from app.main import app
from app.map_overlay import runner, service
from app.map_overlay.store import UNKNOWN_FETCHED_AT, GeoEventStore

FIXTURES = Path(__file__).parent / "fixtures" / "map_overlay"
NOW = datetime(2026, 12, 8, 19, 0, tzinfo=timezone.utc)
NWS_PAYLOAD = json.loads((FIXTURES / "nws_alerts_live.json").read_text())
WZDx_PAYLOAD = json.loads((FIXTURES / "wzdx_kansas_live.json").read_text())
USER = "tw1778-router-user"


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


@pytest.fixture()
def client(store, monkeypatch):
    monkeypatch.setattr(service, "get_default_store", lambda: store)
    app.dependency_overrides[get_auth] = lambda: AuthContext(
        USER, "org-9", "pro", "active", "sub_test"
    )
    try:
        with TestClient(app) as c:
            yield c
    finally:
        app.dependency_overrides.clear()


def _ingest(store, now=NOW):
    service.ingest_all(store=store, fetcher=_fetcher, now=now)


# -- Hold 1: thread safety through the actual app -----------------------


def test_store_reads_from_non_creating_threads(store):
    _ingest(store)
    with ThreadPoolExecutor(max_workers=4) as pool:
        counts = list(
            pool.map(
                lambda _: len(store.events(layer_ids=["weather_alerts"])),
                range(8),
            )
        )
    assert all(c == 3 for c in counts)


def test_router_endpoints_from_multiple_threads(client, store):
    _ingest(store)

    def hit(path):
        # A fresh TestClient per thread: each request is served on a
        # different thread than the one that created the store.
        with TestClient(app) as c:
            resp = c.get(path)
        return resp.status_code

    paths = [
        "/api/v1/map-overlay/layers",
        "/api/v1/map-overlay/events",
        "/api/v1/tradeview/geo-events?layer=weather_alerts",
        "/api/v1/tradeview/geo-events?layer=road_incidents&lat=37.79&lon=-95.41",
    ]
    with ThreadPoolExecutor(max_workers=8) as pool:
        codes = list(pool.map(hit, paths * 4))
    assert codes == [200] * len(paths * 4)


def test_layers_endpoint_shape_and_ttl(client, store):
    # The layers endpoint judges freshness against the wall clock, so
    # ingest at the real current time. Ingesting at the fixed NOW made
    # this test fail once NOW was more than the 20 minute stale budget
    # in the past (TW-1863; same fix as PR #14).
    _ingest(store, now=datetime.now(timezone.utc))
    body = client.get("/api/v1/map-overlay/layers").json()
    by_id = {layer["layer_id"]: layer for layer in body["layers"]}
    assert by_id["weather_alerts"]["state"] == "live"
    # N6: registry stale budget is exposed in UI units too.
    assert by_id["weather_alerts"]["stale_after_seconds"] == 1200
    assert by_id["weather_alerts"]["ttl_ms"] == 1200_000
    assert by_id["road_events_wzdx"]["ttl_ms"] == 900_000


# -- Hold 2: Sofia's envelope --------------------------------------------


def test_geo_events_road_alias_envelope_from_real_stored_data(client, store):
    _ingest(store)
    resp = client.get(
        "/api/v1/tradeview/geo-events",
        params={"layer": "road_incidents", "lat": 37.79, "lon": -95.41},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["layer"] == "road_incidents"
    assert body["source"]["name"]
    assert body["source"]["url"].startswith("https://")
    # fetchedAt = last SUCCESSFUL fetch (the ingest time), never "now".
    assert body["fetchedAt"] == NOW.isoformat()
    assert body["ttlMs"] == 900_000
    assert body["events"], "stored WZDx events must survive the envelope"
    for event in body["events"]:
        assert event["id"]  # non-empty: her normalizer drops id=''
        assert event["layer"] == "road_incidents"
        assert "detail" in event and "title" in event
        assert "startsAt" in event and "endsAt" in event
        assert event["source"] == body["source"]
        assert event["fetchedAt"] == NOW.isoformat()
        assert isinstance(event["lat"], float)
        assert isinstance(event["lon"], float)
    first = body["events"][0]
    src_first = WZDx_PAYLOAD["features"][0]
    assert first["id"] == src_first["id"]
    assert first["detail"] == src_first["properties"]["core_details"]["description"]
    assert first["lon"] == pytest.approx(src_first["geometry"]["coordinates"][0][0])
    assert first["lat"] == pytest.approx(src_first["geometry"]["coordinates"][0][1])


def test_geo_events_weather_envelope_and_dropped_unlocated(client, store):
    _ingest(store)
    body = client.get(
        "/api/v1/tradeview/geo-events", params={"layer": "weather_alerts"}
    ).json()
    assert body["layer"] == "weather_alerts"
    assert body["fetchedAt"] == NOW.isoformat()
    assert body["ttlMs"] == 1200_000
    assert len(body["events"]) == 3  # the three polygon Flood Warnings
    assert body["droppedCount"] == 1  # geometry-less advisory: counted
    for event in body["events"]:
        assert event["id"]
        assert event["geometry"]["type"] == "Polygon"
        ring0 = event["geometry"]["coordinates"][0][0]
        assert event["lon"] == pytest.approx(ring0[0])
        assert event["lat"] == pytest.approx(ring0[1])


def test_geo_events_fetched_at_stays_last_success_after_failed_fetch(client, store):
    _ingest(store)

    def down(url: str):
        raise OSError("feed unreachable")

    service.ingest_layer(
        "weather_alerts",
        store=store,
        fetcher=down,
        now=NOW + timedelta(minutes=30),
    )
    body = client.get(
        "/api/v1/tradeview/geo-events", params={"layer": "weather_alerts"}
    ).json()
    assert body["fetchedAt"] == NOW.isoformat()  # not the failed attempt


def test_geo_events_validation_errors(client, store):
    _ingest(store)
    base = "/api/v1/tradeview/geo-events"
    assert client.get(base, params={"layer": "nope"}).status_code == 422
    assert (
        client.get(base, params={"layer": "weather_alerts", "lat": 91}).status_code
        == 422
    )
    assert (
        client.get(base, params={"layer": "weather_alerts", "lat": 39}).status_code
        == 422  # lat without lon
    )
    assert (
        client.get(
            base, params={"layer": "weather_alerts", "lat": 39, "lon": -181}
        ).status_code
        == 422
    )


# -- N4: bbox validation on the native endpoint ---------------------------


def test_events_bbox_inverted_or_out_of_range_is_422(client, store):
    _ingest(store)
    url = "/api/v1/map-overlay/events"
    inverted = client.get(url, params={"bbox": "-95,38,-96,37"})
    assert inverted.status_code == 422
    out_of_range = client.get(url, params={"bbox": "-200,0,0,10"})
    assert out_of_range.status_code == 422
    ok = client.get(url, params={"bbox": "-96,37,-95,38.5"})
    assert ok.status_code == 200 and ok.json()["count"] > 0


# -- N5: corrupt fetched_at never reads fresh -----------------------------


def test_corrupt_fetched_at_row_reads_stale_never_fresh(store):
    _ingest(store)
    conn = sqlite3.connect(store._conn.execute("PRAGMA database_list").fetchone()[2])
    conn.execute(
        "UPDATE geo_events SET fetched_at = 'not-a-date'"
        " WHERE layer_id = 'weather_alerts'"
    )
    conn.commit()
    conn.close()
    events = store.events(layer_ids=["weather_alerts"])
    assert events and all(e.fetched_at == UNKNOWN_FETCHED_AT for e in events)
    payload = service.tradeview_payload(store, "weather_alerts", now=NOW)
    assert all(e["fetchedAt"] is None for e in payload["events"])


# -- N3: ingest runner entry point ----------------------------------------


def test_runner_run_once_ingests_all_enabled_layers(store):
    results = runner.run_once(store, fetcher=_fetcher)
    by_layer = {r.layer_id: r for r in results}
    assert by_layer["weather_alerts"].status == "ok"
    assert by_layer["road_events_wzdx"].status == "ok"
    assert by_layer["road_events_wzdx"].event_count == len(WZDx_PAYLOAD["features"])
    single = runner.run_once(store, layer_id="weather_alerts", fetcher=_fetcher)
    assert [r.layer_id for r in single] == ["weather_alerts"]
