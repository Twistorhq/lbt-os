"""TW-1506 (finding V3, Major) — consent grant/withdraw routes.

Every session start requires a current biometric consent, but
grant_consent / withdraw_consent had NO callers and no route: with
capture enabled every member got 403 with no way in, and no member
could exercise the BIPA withdrawal the schema promises.

These tests pin the route surface:
- GET  /verify/consent/policy   — the versioned policy text.
- POST /verify/consent          — grant (then session start works).
- POST /verify/consent/withdraw — revoke, drop standing, AND
  supersede the age attestation (finding V6's withdrawal half:
  Social reads attestations with superseded_at IS NULL, so an
  un-superseded attestation keeps serving a withdrawn member's band).
Consent routes must work while capture is OFF — withdrawal is a
legal right, not a capture feature — so they ride a store
dependency, never get_pipeline (which 403s flag-off by design).
"""

from __future__ import annotations

import random
from datetime import datetime, timezone

from fastapi import FastAPI
from fastapi.testclient import TestClient
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from unittest.mock import MagicMock

from app.database import get_db
from app.limiter import limiter
from app.verify import router as verify_router
from app.verify.engine.config import (
    CONSENT_POLICY_VERSION,
    RETENTION_SCHEDULE_VERSION,
    EngineConfig,
)
from app.verify.engine.crypto import AesGcmEncryptor
from app.verify.engine.hashing import FieldHasher
from app.verify.engine.pipeline import VerificationPipeline
from app.verify.engine.staging import InMemoryStaging
from app.verify.engine.store import InMemoryVerifyStore
from tests.test_verify_engine_pipeline import _ports

NOW = datetime(2026, 10, 20, 12, 0, tzinfo=timezone.utc)
USER = "u-ama"


def _build_app(*, authenticated: bool = True, capture_enabled: bool = True) -> FastAPI:
    store = InMemoryVerifyStore()
    pipeline = VerificationPipeline(
        store=store,
        staging=InMemoryStaging(),
        hasher=FieldHasher(b"tw1506-test-key"),
        encryptor=AesGcmEncryptor(bytes(range(32))),
        ports=_ports(),
        config=EngineConfig(production_capture_enabled=capture_enabled),
        rng=random.Random(7),
        clock=lambda: NOW,
    )
    app = FastAPI()
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
    app.include_router(verify_router.router, prefix="/api/v1")
    app.dependency_overrides[get_db] = lambda: MagicMock()
    app.dependency_overrides[verify_router.get_pipeline] = lambda: pipeline
    app.dependency_overrides[verify_router.get_store] = lambda: store
    if authenticated:
        app.dependency_overrides[verify_router._verified_claims] = lambda: {
            "sub": USER
        }
    app.state.test_store = store
    return app


def _client(app) -> TestClient:
    return TestClient(app, raise_server_exceptions=False)


def _start_session(tc):
    return tc.post("/api/v1/verify/sessions", json={"document_type": "passport"})


class TestPolicyRoute:
    def test_policy_presents_versioned_text(self):
        tc = _client(_build_app())
        r = tc.get("/api/v1/verify/consent/policy")
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["policy_version"] == CONSENT_POLICY_VERSION
        assert body["retention_schedule_version"] == RETENTION_SCHEDULE_VERSION
        assert "face" in body["policy_text"].lower()
        assert "withdraw" in body["policy_text"].lower()

    def test_policy_available_while_capture_off(self):
        tc = _client(_build_app(capture_enabled=False))
        assert tc.get("/api/v1/verify/consent/policy").status_code == 200


class TestGrantThenStart:
    def test_no_consent_then_403(self):
        tc = _client(_build_app())
        r = _start_session(tc)
        assert r.status_code == 403, r.text
        assert "consent" in r.json()["detail"].lower()

    def test_grant_then_session_start_succeeds(self):
        tc = _client(_build_app())
        r = tc.post("/api/v1/verify/consent", json={"document_type": "passport"})
        assert r.status_code == 200, r.text
        assert r.json()["policy_version"] == CONSENT_POLICY_VERSION
        r = _start_session(tc)
        assert r.status_code == 201, r.text


class TestWithdraw:
    def _verified_member(self, app):
        store = app.state.test_store
        store.set_verification_state(
            USER,
            status="verified",
            current_tier=2,
            identity_anchor_hash="anchor-1",
        )
        store.save_age_attestation(
            {
                "identity_anchor_hash": "anchor-1",
                "band": "25_34",
                "superseded_at": None,
            }
        )
        return store

    def test_withdraw_drops_standing_and_supersedes_attestation(self):
        app = _build_app()
        store = self._verified_member(app)
        tc = _client(app)
        r = tc.post("/api/v1/verify/consent", json={"document_type": "passport"})
        assert r.status_code == 200, r.text

        r = tc.post("/api/v1/verify/consent/withdraw")
        assert r.status_code == 200, r.text
        assert r.json()["consents_revoked"] == 1

        state = store.get_verification_state(USER)
        assert state["status"] == "revoked"
        assert state["current_tier"] == 0
        attestation = store.get_age_attestation("anchor-1")
        assert attestation["superseded_at"] is not None

        # And the capture gate is closed again behind the withdrawal.
        assert _start_session(tc).status_code == 403

    def test_withdraw_works_while_capture_off(self):
        app = _build_app(capture_enabled=False)
        store = self._verified_member(app)
        tc = _client(app)
        r = tc.post("/api/v1/verify/consent/withdraw")
        assert r.status_code == 200, r.text
        assert store.get_age_attestation("anchor-1")["superseded_at"] is not None


class TestAuth:
    def test_consent_routes_require_auth(self):
        tc = _client(_build_app(authenticated=False))
        assert tc.get("/api/v1/verify/consent/policy").status_code == 401
        assert (
            tc.post(
                "/api/v1/verify/consent", json={"document_type": "passport"}
            ).status_code
            == 401
        )
        assert tc.post("/api/v1/verify/consent/withdraw").status_code == 401
