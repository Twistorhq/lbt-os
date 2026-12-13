"""Lead intake router: the key picks the org, revoked keys fail,
owner key routes are org-scoped. Needs fastapi; not run in the
authoring workspace.

Prepared by Twistor Holdings LLC
"""

import pytest
from fastapi.testclient import TestClient

from app.auth import AuthContext, get_auth
from app.lead_intake import service
from app.main import app
from app.routers import lead_intake as router_mod

RAW = "twi_test_key_value"


class _Q:
    def __init__(self, db, table):
        self.db, self.table, self.filters, self.payload = db, table, [], None

    def select(self, *_a):
        return self

    def insert(self, row):
        self.payload = ("insert", row)
        return self

    def update(self, row):
        self.payload = ("update", row)
        return self

    def eq(self, c, v):
        self.filters.append((c, v))
        return self

    def limit(self, *_a):
        return self

    def execute(self):
        self.db.log.append((self.table, self.payload, list(self.filters)))
        rows = [
            r
            for r in self.db.rows.get(self.table, [])
            if all(r.get(c) == v for c, v in self.filters)
        ]
        if self.payload and self.payload[0] == "insert":
            rows = [{"id": "new-id", **self.payload[1]}]

        class R:
            data = rows

        return R()


class _DB:
    def __init__(self, rows):
        self.rows, self.log = rows, []

    def table(self, t):
        return _Q(self, t)


@pytest.fixture()
def db(monkeypatch):
    d = _DB(
        {
            "lead_intake_keys": [
                {
                    "id": "k1",
                    "org_id": "org-A",
                    "key_hash": service.hash_key(RAW),
                    "revoked_at": None,
                },
                {
                    "id": "k2",
                    "org_id": "org-A",
                    "key_hash": service.hash_key("twi_old"),
                    "revoked_at": "2026-12-01T00:00:00+00:00",
                },
            ]
        }
    )
    monkeypatch.setattr(router_mod, "get_db", lambda: d)
    return d


def test_key_decides_org_even_if_body_names_another(db):
    with TestClient(app) as c:
        r = c.post(
            "/api/v1/intake/leads",
            headers={"X-Twistor-Intake-Key": RAW},
            json={"name": "Pat", "phone": "3035550101", "org_id": "org-B"},
        )
    assert r.status_code == 202 and r.json() == {"received": True}
    inserts = [p[1] for t, p, _ in db.log if t == "leads"]
    assert inserts == [{**inserts[0], "org_id": "org-A"}]


@pytest.mark.parametrize("key", [None, "twi_old", "twi_unknown", "not-a-key"])
def test_missing_revoked_or_unknown_keys_are_401(db, key):
    headers = {"X-Twistor-Intake-Key": key} if key else {}
    with TestClient(app) as c:
        r = c.post(
            "/api/v1/intake/leads",
            headers=headers,
            json={"name": "Pat", "phone": "3035550101"},
        )
    assert r.status_code == 401
    assert not [t for t, *_ in db.log if t == "leads"]


def test_revoke_is_scoped_to_callers_org(db):
    app.dependency_overrides[get_auth] = lambda: AuthContext(
        "u", "org-B", "trades_starter", "active", "sub"
    )
    try:
        with TestClient(app) as c:
            r = c.post("/api/v1/intake/keys/k1/revoke")
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 404
