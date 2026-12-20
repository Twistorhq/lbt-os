"""Shop map router: org scoping and honest unavailable tables.

Needs the backend requirements (fastapi). Not run in the authoring
workspace; CI runs it.
Prepared by Twistor Holdings LLC
"""

import pytest
from fastapi.testclient import TestClient

from app.auth import AuthContext, get_auth
from app.main import app
from app.routers import shop_map as shop_map_router

ORG = "org-shop-1"


class _Query:
    def __init__(self, db, table):
        self.db, self.table, self.filters = db, table, []

    def select(self, *_a, **_k):
        return self

    def eq(self, col, val):
        self.filters.append((col, val))
        return self

    def limit(self, *_a):
        return self

    def execute(self):
        self.db.calls.append((self.table, list(self.filters)))
        if self.table in self.db.missing:
            raise Exception(f"Could not find the table 'public.{self.table}'")

        class R:
            data = [
                r
                for r in self.db.rows.get(self.table, [])
                if all(r.get(c) == v for c, v in self.filters)
            ]

        return R()


class _DB:
    def __init__(self, rows, missing=()):
        self.rows, self.missing, self.calls = rows, set(missing), []

    def table(self, name):
        return _Query(self, name)


@pytest.fixture()
def client():
    app.dependency_overrides[get_auth] = lambda: AuthContext(
        "user-1", ORG, "trades_starter", "active", "sub_test"
    )
    try:
        with TestClient(app) as c:
            yield c
    finally:
        app.dependency_overrides.clear()


def test_every_query_is_scoped_to_the_callers_org(client, monkeypatch):
    db = _DB(
        {
            "organizations": [{"id": ORG, "plan": "trades_starter"}],
            "leads": [
                {"org_id": ORG, "id": "a", "status": "new", "estimated_value": 100},
                {
                    "org_id": "other-org",
                    "id": "b",
                    "status": "new",
                    "estimated_value": 999,
                },
            ],
        }
    )
    monkeypatch.setattr(shop_map_router, "get_db", lambda: db)
    res = client.get("/api/v1/shop-map")
    assert res.status_code == 200
    assert res.json()["kpis"]["open_pipeline_value"] == 100
    for table, filters in db.calls:
        key = "id" if table == "organizations" else "org_id"
        assert (key, ORG) in filters, table


def test_missing_table_reads_empty_and_is_reported(client, monkeypatch):
    db = _DB({"organizations": [{"id": ORG, "plan": "trades_pro"}]}, missing=["jobs"])
    monkeypatch.setattr(shop_map_router, "get_db", lambda: db)
    body = client.get("/api/v1/shop-map").json()
    assert body["data_status"]["unavailable"] == ["jobs"]
    assert body["saved_job"]["status"] == "no_completed_jobs"
    assert body["empty"] is True
