"""TW-1512 (finding V9) — the Clerk migration window must default CLOSED.

The one-time Clerk bridge stays open today unless
TWISTOR_IDENTITY_CLERK_MIGRATION_ENABLED is explicitly set to false,
so a deployment that never touches the flag keeps accepting Clerk
JWTs forever. The window must open only on an affirmative flag
value; unset, empty, or false all mean closed (410).
"""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from test_identity_oauth import FakeDB

from app.database import get_db
from app.identity import router as identity_router

FLAG = "TWISTOR_IDENTITY_CLERK_MIGRATION_ENABLED"


@pytest.fixture
def client(monkeypatch):
    fakedb = FakeDB()
    app = FastAPI()
    app.include_router(identity_router.router, prefix="/api/v1")
    app.dependency_overrides[get_db] = lambda: fakedb
    return TestClient(app, raise_server_exceptions=False)


def _migrate(tc):
    return tc.post(
        "/api/v1/identity/migrate/clerk", json={"clerk_jwt": "not-a-real-jwt"}
    )


def test_window_closed_by_default(client, monkeypatch):
    monkeypatch.delenv(FLAG, raising=False)
    r = _migrate(client)
    assert r.status_code == 410, r.text
    assert "closed" in r.json()["detail"]


def test_window_closed_when_flag_false(client, monkeypatch):
    monkeypatch.setenv(FLAG, "false")
    assert _migrate(client).status_code == 410


def test_window_closed_when_flag_empty(client, monkeypatch):
    monkeypatch.setenv(FLAG, "")
    assert _migrate(client).status_code == 410


def test_window_opens_only_on_affirmative_flag(client, monkeypatch):
    # With the flag affirmatively set, the request gets PAST the
    # window gate and fails at Clerk JWT verification instead (401):
    # the gate is the only thing that changed.
    monkeypatch.setenv(FLAG, "true")
    r = _migrate(client)
    assert r.status_code == 401, r.text
