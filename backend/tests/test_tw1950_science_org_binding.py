# Prepared by Twistor Holdings LLC
"""TW-1950 (Rex TW-1937 finding 2): science paywall must not trust X-Org-Id.

RED-first contract:
- A paywalled read (carbon / subseasonal / crop_climate) requires a science
  API key bound to an organization (sci_api_keys.org_id). The org that is
  subscription-gated and toll-metered comes from the credential, never from
  the unauthenticated X-Org-Id header.
- X-Org-Id alone (victim org UUID, no credential) -> 401, nothing served.
- Valid key for org-1 + X-Org-Id: org-2 (victim) -> 403, nothing served,
  no toll metered to the victim.
- Key with no org binding -> 403 (fail closed, never "unscoped" serving).
- Read scope science:{lane}:read, write scope, and wildcards all read;
  a key scoped to another lane -> 403.
- Mutations keep requiring the write key; their toll org likewise comes
  from the key binding, never the header.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.data_layer.science import paywall
from app.data_layer.science.auth import hash_key, require_science_read_key
from app.data_layer.science.carbon import router as carbon_router
from app.data_layer.science.subseasonal import router as subseasonal_router

VICTIM = "org-victim"
OWNER = "org-1"


# ------------------------------------------------------------------ fakes
class FakeResponse:
    def __init__(self, data):
        self.data = data
        self.count = None


class FakeQuery:
    def __init__(self, rows):
        self._rows = list(rows)

    def select(self, *a, **k):
        return self

    def eq(self, col, val):
        self._rows = [r for r in self._rows if str(r.get(col)) == str(val)]
        return self

    def gte(self, col, val):
        self._rows = [r for r in self._rows if str(r.get(col) or "") >= str(val)]
        return self

    def order(self, *a, **k):
        return self

    def limit(self, n):
        self._rows = self._rows[:n]
        return self

    def single(self):
        return self

    def insert(self, payload):
        self._rows.append(payload)
        return self

    def execute(self):
        return FakeResponse(self._rows)


class FakeDB:
    def __init__(self, tables):
        self._tables = {k: list(v) for k, v in tables.items()}

    def table(self, name):
        return FakeQuery(self._tables.get(name, []))


def _key(
    raw="owner-key",
    org_id=OWNER,
    scopes=("science:carbon:read",),
    is_active=True,
    key_id="key-1",
):
    return {
        "id": key_id,
        "key_hash": hash_key(raw),
        "key_prefix": raw[:8],
        "label": "test key",
        "lab_id": None,
        "org_id": org_id,
        "scopes": list(scopes),
        "rate_limit_per_min": 600,
        "is_active": is_active,
    }


def _orgs():
    return [
        {"id": OWNER, "subscription_status": "active"},
        {"id": VICTIM, "subscription_status": "active"},
    ]


def _version(lane):
    import uuid

    return {
        "id": str(uuid.uuid5(uuid.NAMESPACE_DNS, f"tw1950.{lane}")),
        "lane": lane,
        "dataset_name": f"{lane}-trust",
        "semver": "1.0.0",
        "row_count": 10,
        "content_root_hash": "root0",
        "benchmark_pin": None,
        "doi": None,
        "supersedes_id": None,
        "released_at": "2026-10-18T00:00:00+00:00",
        "release_notes": "test",
        "price_floor_cents": 1,
    }


# ------------------------------------------------------- unit: read key
def test_read_key_resolves_org_from_credential_not_header():
    db = FakeDB({"sci_api_keys": [_key()]})
    key, org_id = require_science_read_key("owner-key", db, "carbon")
    assert org_id == OWNER
    assert key["id"] == "key-1"


def test_read_key_missing_or_unknown_is_401():
    db = FakeDB({"sci_api_keys": [_key()]})
    for raw in (None, "", "not-a-key"):
        with pytest.raises(HTTPException) as exc:
            require_science_read_key(raw, db, "carbon")
        assert exc.value.status_code == 401


def test_read_key_revoked_is_401():
    db = FakeDB({"sci_api_keys": [_key(is_active=False)]})
    with pytest.raises(HTTPException) as exc:
        require_science_read_key("owner-key", db, "carbon")
    assert exc.value.status_code == 401


def test_read_key_unbound_org_fails_closed_403():
    db = FakeDB({"sci_api_keys": [_key(org_id=None)]})
    with pytest.raises(HTTPException) as exc:
        require_science_read_key("owner-key", db, "carbon")
    assert exc.value.status_code == 403


def test_read_key_header_mismatch_is_403():
    db = FakeDB({"sci_api_keys": [_key()]})
    with pytest.raises(HTTPException) as exc:
        require_science_read_key("owner-key", db, "carbon", x_org_id=VICTIM)
    assert exc.value.status_code == 403
    # matching header is fine (advisory only)
    _, org_id = require_science_read_key("owner-key", db, "carbon", x_org_id=OWNER)
    assert org_id == OWNER


@pytest.mark.parametrize(
    "scopes",
    [
        ("science:carbon:read",),
        ("science:carbon:write",),  # write implies read
        ("science:*:read",),
        ("science:*:write",),
    ],
)
def test_read_key_accepted_scopes(scopes):
    db = FakeDB({"sci_api_keys": [_key(scopes=scopes)]})
    _, org_id = require_science_read_key("owner-key", db, "carbon")
    assert org_id == OWNER


def test_read_key_wrong_lane_scope_is_403():
    db = FakeDB({"sci_api_keys": [_key(scopes=("science:pfas:read",))]})
    with pytest.raises(HTTPException) as exc:
        require_science_read_key("owner-key", db, "carbon")
    assert exc.value.status_code == 403


# ------------------------------------------------------- HTTP: carbon
def _carbon_client(monkeypatch, db, toll_orgs):
    monkeypatch.setattr(carbon_router, "_db", lambda: db)
    monkeypatch.setattr(
        paywall,
        "metered_toll",
        lambda db_, org_id, *a, **k: toll_orgs.append(org_id) or {"ok": True},
    )
    monkeypatch.setattr(
        paywall,
        "emit_neutral_data_toll",
        lambda db_, org_id, *a, **k: toll_orgs.append(org_id) or {"ok": True},
    )
    app = FastAPI()
    app.include_router(carbon_router.router)
    return TestClient(app, raise_server_exceptions=False)


def _carbon_db(keys):
    return FakeDB(
        {
            "organizations": _orgs(),
            "sci_api_keys": keys,
            "sci_dataset_versions": [_version("carbon")],
            "toll_events": [],
        }
    )


def test_carbon_x_org_id_alone_serves_nothing(monkeypatch):
    toll_orgs: list = []
    client = _carbon_client(monkeypatch, _carbon_db([_key()]), toll_orgs)
    r = client.get("/data/v1/science/carbon/datasets", headers={"X-Org-Id": VICTIM})
    assert r.status_code == 401
    assert VICTIM not in toll_orgs


def test_carbon_valid_key_victim_header_is_403(monkeypatch):
    toll_orgs: list = []
    client = _carbon_client(monkeypatch, _carbon_db([_key()]), toll_orgs)
    r = client.get(
        "/data/v1/science/carbon/datasets",
        headers={"X-API-Key": "owner-key", "X-Org-Id": VICTIM},
    )
    assert r.status_code == 403
    assert VICTIM not in toll_orgs


def test_carbon_valid_key_serves_and_tolls_owner(monkeypatch):
    toll_orgs: list = []
    client = _carbon_client(monkeypatch, _carbon_db([_key()]), toll_orgs)
    r = client.get(
        "/data/v1/science/carbon/datasets", headers={"X-API-Key": "owner-key"}
    )
    assert r.status_code == 200
    assert toll_orgs and set(toll_orgs) == {OWNER}


def test_carbon_unbound_key_serves_nothing(monkeypatch):
    toll_orgs: list = []
    client = _carbon_client(monkeypatch, _carbon_db([_key(org_id=None)]), toll_orgs)
    r = client.get(
        "/data/v1/science/carbon/datasets",
        headers={"X-API-Key": "owner-key", "X-Org-Id": VICTIM},
    )
    assert r.status_code == 403
    assert VICTIM not in toll_orgs


def test_carbon_download_requires_credential(monkeypatch):
    toll_orgs: list = []
    client = _carbon_client(monkeypatch, _carbon_db([_key()]), toll_orgs)
    r = client.get(
        "/data/v1/science/carbon/datasets/1.0.0/download", headers={"X-Org-Id": VICTIM}
    )
    assert r.status_code == 401


# --------------------------------------------------- HTTP: subseasonal
def _subseasonal_client(monkeypatch, db, toll_orgs):
    monkeypatch.setattr(subseasonal_router, "_db", lambda: db)
    monkeypatch.setattr(
        paywall,
        "metered_toll",
        lambda db_, org_id, *a, **k: toll_orgs.append(org_id) or {"ok": True},
    )
    monkeypatch.setattr(
        paywall,
        "emit_neutral_data_toll",
        lambda db_, org_id, *a, **k: toll_orgs.append(org_id) or {"ok": True},
    )
    app = FastAPI()
    app.include_router(subseasonal_router.router)
    return TestClient(app, raise_server_exceptions=False)


def _subseasonal_db(keys):
    return FakeDB(
        {
            "organizations": _orgs(),
            "sci_api_keys": keys,
            "sci_dataset_versions": [_version("subseasonal")],
            "sci_subseasonal_gold": [],
            "toll_events": [],
        }
    )


def test_subseasonal_x_org_id_alone_serves_nothing(monkeypatch):
    toll_orgs: list = []
    keys = [_key(scopes=("science:subseasonal:read",))]
    client = _subseasonal_client(monkeypatch, _subseasonal_db(keys), toll_orgs)
    r = client.get("/data/v1/science/subseasonal/query", headers={"X-Org-Id": VICTIM})
    assert r.status_code == 401
    assert VICTIM not in toll_orgs


def test_subseasonal_valid_key_victim_header_is_403(monkeypatch):
    toll_orgs: list = []
    keys = [_key(scopes=("science:subseasonal:read",))]
    client = _subseasonal_client(monkeypatch, _subseasonal_db(keys), toll_orgs)
    r = client.get(
        "/data/v1/science/subseasonal/query",
        headers={"X-API-Key": "owner-key", "X-Org-Id": VICTIM},
    )
    assert r.status_code == 403
    assert VICTIM not in toll_orgs


def test_subseasonal_valid_key_serves(monkeypatch):
    toll_orgs: list = []
    keys = [_key(scopes=("science:subseasonal:read",))]
    client = _subseasonal_client(monkeypatch, _subseasonal_db(keys), toll_orgs)
    r = client.get(
        "/data/v1/science/subseasonal/query", headers={"X-API-Key": "owner-key"}
    )
    assert r.status_code == 200
    assert VICTIM not in toll_orgs


# --------------------------------------------------- HTTP: crop_climate
def _crop_client():
    from app.data_layer.science.crop_climate import models, router, seed

    store = models.CropClimateStore()
    lab = store.register_lab(
        name="Lab", kind="independent", verification_status="verified"
    )
    store.api_keys = [_key(raw="crop-key", scopes=("science:crop_climate:write",))]
    store.organizations = _orgs()
    artifact = store.register_artifact(
        lab_id=lab.id,
        storage_path="s3://test/seed.csv",
        content_hash="sha256:test",
        collector_signature="sig:test",
        schema_version=1,
    )
    calibration = store.register_calibration(
        lab_id=lab.id,
        instrument_id="WS-01",
        instrument_kind="weather_station",
        calibrated_at="2024-01-15T00:00:00+00:00",
        standard_ref="test",
        valid_until=None,
    )
    for record in seed.seed_hemp_records() + seed.seed_records():
        store.add_measurement(
            artifact_id=artifact.id,
            lab_id=lab.id,
            calibration_id=calibration.id,
            **record,
        )
    store.publish_version(
        dataset_name="climateshift-1",
        semver="1.0.0",
        release_notes="test",
        benchmark_pin="climateshift-1",
    )
    app = FastAPI()
    app.include_router(router.router)
    app.dependency_overrides[router.get_store] = lambda: store
    return TestClient(app, raise_server_exceptions=False), store


def test_crop_x_org_id_alone_serves_nothing():
    client, store = _crop_client()
    r = client.get("/data/v1/science/crop_climate/query", headers={"X-Org-Id": VICTIM})
    assert r.status_code == 401
    assert all(t.get("org_id") != VICTIM for t in store.toll_events)


def test_crop_valid_key_victim_header_is_403():
    client, store = _crop_client()
    r = client.get(
        "/data/v1/science/crop_climate/query",
        headers={"X-API-Key": "crop-key", "X-Org-Id": VICTIM},
    )
    assert r.status_code == 403
    assert all(t.get("org_id") != VICTIM for t in store.toll_events)


def test_crop_valid_key_serves():
    client, _store = _crop_client()
    r = client.get(
        "/data/v1/science/crop_climate/query", headers={"X-API-Key": "crop-key"}
    )
    assert r.status_code == 200
    assert r.json()["data"]
