"""TW-1504 (finding V1, BLOCKER) — SAML cross-org account takeover.

Before this fix, any org owner could register any IdP certificate
and the ACS auto-linked ANY asserted email to the existing account
with that email: session minted as the victim, victim silently added
to the attacker's org, and (Social keys verification to the account)
the victim's verified status and age band inherited.

The gate now:
- POST /sso/config stores the config DISABLED (pending). A Twistor
  staff approval (POST /sso/config/{org_id}/approve, staff token)
  is what enables it; any config rewrite returns it to pending.
- An org's email domains count only once the org proves DNS control
  (TXT challenge -> verified_domains).
- The ACS mints a session only when the asserted email's domain is
  a verified domain of the org AND, for an existing account, the
  user is already a member of that org. Otherwise it refuses: no
  session, no membership, no verified stamp.
"""

import os

os.environ["TWISTOR_IDENTITY_ALLOW_EPHEMERAL"] = "true"

import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI
from fastapi.testclient import TestClient
from test_identity_oauth import FakeDB

from app.database import get_db
from app.identity import saml, tokens
from app.identity import service as identity_service

STAFF = "TWISTOR_IDENTITY_STAFF_TOKEN"


@pytest.fixture(autouse=True)
def saml_key(monkeypatch):
    monkeypatch.setenv(
        "TWISTOR_IDENTITY_SAML_ENCRYPTION_KEY", Fernet.generate_key().decode()
    )


class FakeSamlAuth:
    errors = []
    nameid = "prof@test.edu"
    attributes = {"email": ["prof@test.edu"]}

    def __init__(self, req, settings):
        self.req = req

    def process_response(self):
        pass

    def get_errors(self):
        return list(FakeSamlAuth.errors)

    def is_authenticated(self):
        return not FakeSamlAuth.errors

    def get_nameid(self):
        return FakeSamlAuth.nameid

    def get_attributes(self):
        return dict(FakeSamlAuth.attributes)


def _idp_settings():
    return {
        "idp_entity_id": "https://idp.test.edu/metadata",
        "idp_sso_url": "https://idp.test.edu/sso",
        "idp_x509_cert": "MIIBFAKECERTDATA",
    }


@pytest.fixture
def world(monkeypatch):
    """App + FakeDB + session-mint recorder, SAML auth faked."""
    fakedb = FakeDB()
    monkeypatch.setattr(saml, "OneLogin_Saml2_Auth", FakeSamlAuth)
    calls = []
    monkeypatch.setattr(
        identity_service,
        "_open_session",
        lambda db, user, ip=None, user_agent=None: (
            calls.append({"user": user}) or {"minted": True}
        ),
    )

    def _admin():
        return {"sub": "user-1", "org": "org-1", "role": "owner"}

    app = FastAPI()
    app.include_router(saml.saml_router, prefix="/api/v1")
    app.dependency_overrides[get_db] = lambda: fakedb
    app.dependency_overrides[saml._require_org_admin] = _admin
    # TW-1504 fix round: the domain endpoints carry their own admin
    # dependency (keyed to SsoDomainIn); override it here too so these
    # tests keep testing domain logic, not auth. The real chain is
    # exercised by the real_admin_world tests at the bottom.
    app.dependency_overrides[saml._require_domain_org_admin] = _admin
    FakeSamlAuth.errors = []
    FakeSamlAuth.nameid = "prof@test.edu"
    FakeSamlAuth.attributes = {"email": ["prof@test.edu"]}
    return TestClient(app, raise_server_exceptions=False), fakedb, calls


def _seed_config(fakedb, org_id, *, domains, verified_domains, enabled=True):
    fakedb.table("idn_sso_configs").insert(
        {
            "org_id": org_id,
            "protocol": "saml",
            "domains": domains,
            "verified_domains": verified_domains,
            "settings_json": saml.encrypt_sso_settings(_idp_settings()),
            "is_enabled": enabled,
        }
    ).execute()


def _acs(tc, org_id):
    return tc.post(
        f"/api/v1/identity/sso/saml/{org_id}/acs", data={"SAMLResponse": "fake"}
    )


# ---------------------------------------------------------------------------
# The probe: cross-org takeover must fail
# ---------------------------------------------------------------------------


def test_cross_org_takeover_refused(world):
    """Claude's Phase 1 probe, as a test: attacker org (evil.example)
    asserts the email of an existing member of another org
    (member.example). Refused, and nothing about the victim moves."""
    tc, fakedb, calls = world
    victim = (
        fakedb.table("idn_users")
        .insert({"email": "victim@member.example"})
        .execute()
        .data[0]
    )
    _seed_config(
        fakedb,
        "org-attacker",
        domains=["evil.example"],
        verified_domains=["evil.example"],
    )
    FakeSamlAuth.nameid = "victim@member.example"
    FakeSamlAuth.attributes = {"email": ["victim@member.example"]}

    r = _acs(tc, "org-attacker")
    assert r.status_code == 403, r.text
    assert calls == []  # no session minted
    assert fakedb.tables["idn_org_memberships"] == []  # no silent membership
    assert not victim.get("email_verified_at")  # no verified stamp
    stored = fakedb.tables["idn_users"][0]
    assert not stored.get("email_verified_at")


def test_existing_user_not_a_member_refused_even_on_verified_domain(world):
    tc, fakedb, calls = world
    fakedb.table("idn_users").insert({"email": "prof@test.edu"}).execute()
    _seed_config(fakedb, "org-1", domains=["test.edu"], verified_domains=["test.edu"])
    r = _acs(tc, "org-1")
    assert r.status_code == 403, r.text
    assert calls == []
    assert fakedb.tables["idn_org_memberships"] == []


def test_unverified_domain_refused_for_new_user(world):
    tc, fakedb, calls = world
    _seed_config(fakedb, "org-1", domains=["test.edu"], verified_domains=[])
    r = _acs(tc, "org-1")
    assert r.status_code == 403, r.text
    assert calls == []
    assert fakedb.tables["idn_users"] == []


# ---------------------------------------------------------------------------
# Legitimate flows still work
# ---------------------------------------------------------------------------


def test_existing_member_on_verified_domain_signs_in(world):
    tc, fakedb, calls = world
    user = (
        fakedb.table("idn_users").insert({"email": "prof@test.edu"}).execute().data[0]
    )
    fakedb.table("idn_org_memberships").insert(
        {"user_id": user["id"], "org_id": "org-1", "role": "member"}
    ).execute()
    _seed_config(fakedb, "org-1", domains=["test.edu"], verified_domains=["test.edu"])
    r = _acs(tc, "org-1")
    assert r.status_code == 200, r.text
    assert calls[0]["user"]["id"] == user["id"]


def test_new_user_on_verified_domain_is_provisioned(world):
    tc, fakedb, calls = world
    _seed_config(fakedb, "org-1", domains=["test.edu"], verified_domains=["test.edu"])
    r = _acs(tc, "org-1")
    assert r.status_code == 200, r.text
    assert len(fakedb.tables["idn_users"]) == 1
    assert len(fakedb.tables["idn_org_memberships"]) == 1
    assert calls[0]["user"]["email"] == "prof@test.edu"


# ---------------------------------------------------------------------------
# Staff approval gate on /sso/config
# ---------------------------------------------------------------------------


def _post_config(tc):
    return tc.post(
        "/api/v1/identity/sso/config",
        json={
            "org_id": "org-1",
            **_idp_settings(),
            "domains": ["test.edu"],
        },
    )


def test_config_is_pending_until_staff_approves(world, monkeypatch):
    tc, fakedb, _ = world
    monkeypatch.setenv(STAFF, "staff-secret")
    r = _post_config(tc)
    assert r.status_code == 200, r.text
    assert r.json()["enabled"] is False
    row = fakedb.tables["idn_sso_configs"][0]
    assert row["is_enabled"] is False
    # A pending config serves no SSO traffic.
    assert (
        tc.get(
            "/api/v1/identity/sso/saml/org-1/login", follow_redirects=False
        ).status_code
        == 404
    )
    # Staff approval enables it.
    r = tc.post(
        "/api/v1/identity/sso/config/org-1/approve",
        headers={"X-Twistor-Staff-Token": "staff-secret"},
    )
    assert r.status_code == 200, r.text
    assert fakedb.tables["idn_sso_configs"][0]["is_enabled"] is True


def test_approve_fails_closed_without_staff_token_configured(world, monkeypatch):
    tc, fakedb, _ = world
    monkeypatch.delenv(STAFF, raising=False)
    _post_config(tc)
    r = tc.post("/api/v1/identity/sso/config/org-1/approve")
    assert r.status_code == 503, r.text
    assert fakedb.tables["idn_sso_configs"][0]["is_enabled"] is False


def test_approve_rejects_wrong_staff_token(world, monkeypatch):
    tc, fakedb, _ = world
    monkeypatch.setenv(STAFF, "staff-secret")
    _post_config(tc)
    r = tc.post(
        "/api/v1/identity/sso/config/org-1/approve",
        headers={"X-Twistor-Staff-Token": "wrong"},
    )
    assert r.status_code == 401, r.text
    assert fakedb.tables["idn_sso_configs"][0]["is_enabled"] is False


def test_config_rewrite_returns_approved_config_to_pending(world, monkeypatch):
    tc, fakedb, _ = world
    monkeypatch.setenv(STAFF, "staff-secret")
    _post_config(tc)
    tc.post(
        "/api/v1/identity/sso/config/org-1/approve",
        headers={"X-Twistor-Staff-Token": "staff-secret"},
    )
    assert fakedb.tables["idn_sso_configs"][0]["is_enabled"] is True
    _post_config(tc)  # org admin swaps the IdP cert/settings
    assert fakedb.tables["idn_sso_configs"][0]["is_enabled"] is False


# ---------------------------------------------------------------------------
# DNS TXT domain-ownership proof
# ---------------------------------------------------------------------------


def test_domain_challenge_and_verify(world, monkeypatch):
    tc, fakedb, _ = world
    _seed_config(fakedb, "org-1", domains=["test.edu"], verified_domains=[])
    r = tc.post(
        "/api/v1/identity/sso/config/domains/challenge",
        json={"org_id": "org-1", "domain": "test.edu"},
    )
    assert r.status_code == 200, r.text
    token = r.json()["txt_value"]
    assert token.startswith("twistor-sso-domain-verification=")

    monkeypatch.setattr(saml, "_txt_records", lambda domain: ["other", token])
    r = tc.post(
        "/api/v1/identity/sso/config/domains/verify",
        json={"org_id": "org-1", "domain": "test.edu"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["verified"] is True
    row = fakedb.tables["idn_sso_configs"][0]
    assert row["verified_domains"] == ["test.edu"]


def test_domain_verify_fails_without_matching_txt(world, monkeypatch):
    tc, fakedb, _ = world
    _seed_config(fakedb, "org-1", domains=["test.edu"], verified_domains=[])
    tc.post(
        "/api/v1/identity/sso/config/domains/challenge",
        json={"org_id": "org-1", "domain": "test.edu"},
    )
    monkeypatch.setattr(saml, "_txt_records", lambda domain: ["not-the-token"])
    r = tc.post(
        "/api/v1/identity/sso/config/domains/verify",
        json={"org_id": "org-1", "domain": "test.edu"},
    )
    assert r.status_code == 400, r.text
    assert fakedb.tables["idn_sso_configs"][0]["verified_domains"] == []


def test_domain_challenge_requires_a_claimed_domain(world):
    tc, fakedb, _ = world
    _seed_config(fakedb, "org-1", domains=["test.edu"], verified_domains=[])
    r = tc.post(
        "/api/v1/identity/sso/config/domains/challenge",
        json={"org_id": "org-1", "domain": "unclaimed.example"},
    )
    assert r.status_code == 400, r.text


# ---------------------------------------------------------------------------
# Regression (Rosa gate FAIL on facadc5): the domain endpoints must work
# through the REAL admin dependency chain. On facadc5 the domain routes
# depended on _require_org_admin, which declares body: SsoConfigIn, so
# FastAPI demanded the IdP fields in the same body as {org_id, domain}
# and challenge/verify answered 422 for every real request — no org
# could ever populate verified_domains through the API. Every test
# above overrides the admin dependency, so the suite could not see it.
# The tests below override NOTHING about admin auth: a real access
# token is minted with the service keypair and membership rows are
# seeded, so the genuine dependency chain runs end to end. Only the
# DNS TXT read is stubbed, at the existing _txt_records seam.
# ---------------------------------------------------------------------------


@pytest.fixture
def real_admin_world():
    """App + FakeDB with NO admin-dependency override."""
    fakedb = FakeDB()
    app = FastAPI()
    app.include_router(saml.saml_router, prefix="/api/v1")
    app.dependency_overrides[get_db] = lambda: fakedb

    def _bearer(user_id, org_id="org-1", role="owner"):
        token = tokens.mint_access_token(
            identity_service.get_keypair(),
            user_id=user_id,
            org_id=org_id,
            role=role,
        )
        return {"Authorization": f"Bearer {token}"}

    owner = (
        fakedb.table("idn_users").insert({"email": "owner@test.edu"}).execute().data[0]
    )
    fakedb.table("idn_org_memberships").insert(
        {"user_id": owner["id"], "org_id": "org-1", "role": "owner"}
    ).execute()
    return TestClient(app, raise_server_exceptions=False), fakedb, _bearer, owner


def test_domain_challenge_and_verify_through_real_admin_dependency(
    real_admin_world, monkeypatch
):
    tc, fakedb, bearer, owner = real_admin_world
    _seed_config(fakedb, "org-1", domains=["test.edu"], verified_domains=[])
    headers = bearer(owner["id"])

    r = tc.post(
        "/api/v1/identity/sso/config/domains/challenge",
        json={"org_id": "org-1", "domain": "test.edu"},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    token = r.json()["txt_value"]
    assert token.startswith("twistor-sso-domain-verification=")

    monkeypatch.setattr(saml, "_txt_records", lambda domain: ["other", token])
    r = tc.post(
        "/api/v1/identity/sso/config/domains/verify",
        json={"org_id": "org-1", "domain": "test.edu"},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    assert r.json()["verified"] is True
    row = fakedb.tables["idn_sso_configs"][0]
    assert row["verified_domains"] == ["test.edu"]


def test_domain_challenge_through_real_dependency_rejects_plain_member(
    real_admin_world,
):
    tc, fakedb, bearer, _owner = real_admin_world
    _seed_config(fakedb, "org-1", domains=["test.edu"], verified_domains=[])
    member = (
        fakedb.table("idn_users").insert({"email": "member@test.edu"}).execute().data[0]
    )
    fakedb.table("idn_org_memberships").insert(
        {"user_id": member["id"], "org_id": "org-1", "role": "member"}
    ).execute()
    r = tc.post(
        "/api/v1/identity/sso/config/domains/challenge",
        json={"org_id": "org-1", "domain": "test.edu"},
        headers=bearer(member["id"], role="member"),
    )
    assert r.status_code == 403, r.text
    row = fakedb.tables["idn_sso_configs"][0]
    assert not row.get("domain_challenges")


def test_domain_challenge_through_real_dependency_rejects_missing_token(
    real_admin_world,
):
    tc, fakedb, _bearer, _owner = real_admin_world
    _seed_config(fakedb, "org-1", domains=["test.edu"], verified_domains=[])
    r = tc.post(
        "/api/v1/identity/sso/config/domains/challenge",
        json={"org_id": "org-1", "domain": "test.edu"},
    )
    assert r.status_code == 401, r.text
    row = fakedb.tables["idn_sso_configs"][0]
    assert not row.get("domain_challenges")
