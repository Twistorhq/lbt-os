"""TW-619 Twistor Identity — SAML 2.0 Service Provider.

The university sales wedge: orgs bring their own IdP (university SSO).
Uses python3-saml (MIT, verified from the LICENSE text before adoption).

IdP settings are encrypted at the application layer (Fernet) before they
reach the idn_sso_configs table — the DB never sees a plaintext cert.
"""

import hmac
import json
import logging
import os
import secrets
import warnings
from datetime import datetime, timezone

from cryptography.fernet import Fernet
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from onelogin.saml2.auth import OneLogin_Saml2_Auth
from pydantic import BaseModel, Field
from supabase import Client

from ..config import settings
from ..database import get_db
from ..limiter import limiter
from . import service, tokens

log = logging.getLogger(__name__)

saml_router = APIRouter(prefix="/identity", tags=["identity"])
bearer = HTTPBearer(auto_error=False)

SAML_BINDING_POST = "urn:oasis:names:tc:SAML:2.0:bindings:HTTP-POST"
SAML_BINDING_REDIRECT = "urn:oasis:names:tc:SAML:2.0:bindings:HTTP-Redirect"


# ---------------------------------------------------------------------------
# App-layer encryption for IdP settings
# ---------------------------------------------------------------------------

_cached_fernet: Fernet | None = None
_cached_fernet_key: str | None = None


def _fernet() -> Fernet:
    """Fernet keyed by TWISTOR_IDENTITY_SAML_ENCRYPTION_KEY.

    Cache is keyed on the env value so tests (and key rotation) that change
    the env var get a fresh cipher instead of a stale one.
    """
    global _cached_fernet, _cached_fernet_key
    key = os.environ.get("TWISTOR_IDENTITY_SAML_ENCRYPTION_KEY")
    if key != _cached_fernet_key:
        _cached_fernet_key = key
        _cached_fernet = None
    if _cached_fernet is None:
        if not key:
            if not service._dev_mode():
                # M1: fail hard — an ephemeral key diverges across workers,
                # leaving stored SSO configs undecryptable cross-worker.
                raise RuntimeError(
                    "TWISTOR_IDENTITY_SAML_ENCRYPTION_KEY is not set and "
                    "TWISTOR_IDENTITY_ALLOW_EPHEMERAL is not enabled. Refusing "
                    "to encrypt SSO configs with an ephemeral key."
                )
            warnings.warn(
                "TWISTOR_IDENTITY_ALLOW_EPHEMERAL=true — generating EPHEMERAL "
                "SAML encryption key. Stored SSO configs will NOT survive "
                "restarts or decrypt across workers."
            )
            key = Fernet.generate_key().decode("ascii")
        _cached_fernet = Fernet(key.encode("ascii") if isinstance(key, str) else key)
    return _cached_fernet


def encrypt_sso_settings(settings_dict: dict) -> str:
    return _fernet().encrypt(json.dumps(settings_dict).encode("utf-8")).decode("ascii")


def decrypt_sso_settings(blob: str) -> dict:
    try:
        return json.loads(_fernet().decrypt(blob.encode("ascii")).decode("utf-8"))
    except Exception as exc:
        raise ValueError(f"could not decrypt SSO settings: {exc}") from exc


def _normalize_cert(cert: str) -> str:
    """Strip PEM armor/whitespace — python3-saml wants bare base64."""
    return (
        cert.replace("-----BEGIN CERTIFICATE-----", "")
        .replace("-----END CERTIFICATE-----", "")
        .replace("\n", "")
        .replace("\r", "")
        .replace(" ", "")
        .strip()
    )


# ---------------------------------------------------------------------------
# Config endpoint (org admin only)
# ---------------------------------------------------------------------------


class SsoConfigIn(BaseModel):
    org_id: str
    idp_entity_id: str
    idp_sso_url: str
    idp_x509_cert: str
    domains: list[str] = Field(default_factory=list)


class SsoDomainIn(BaseModel):
    org_id: str
    domain: str


def _org_admin_claims(
    org_id: str,
    creds: HTTPAuthorizationCredentials | None,
    db: Client,
) -> dict:
    """The org-admin gate shared by every SSO config endpoint: the
    bearer token must verify, and its subject must be an owner or
    admin of the org named by the request body."""
    if not creds:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="missing bearer token"
        )
    try:
        claims = tokens.verify_access_token(
            service.get_verification_keypairs(), creds.credentials
        )
    except tokens.TokenError as e:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(e))
    membership = (
        db.table("idn_org_memberships")
        .select("role")
        .eq("user_id", claims["sub"])
        .eq("org_id", org_id)
        .limit(1)
        .execute()
    ).data
    if not membership or membership[0]["role"] not in ("owner", "admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="org admin required"
        )
    return claims


def _require_org_admin(
    body: SsoConfigIn,
    creds: HTTPAuthorizationCredentials = Depends(bearer),
    db: Client = Depends(get_db),
) -> dict:
    return _org_admin_claims(body.org_id, creds, db)


def _require_domain_org_admin(
    body: SsoDomainIn,
    creds: HTTPAuthorizationCredentials = Depends(bearer),
    db: Client = Depends(get_db),
) -> dict:
    """Same gate as _require_org_admin, keyed to the domain body
    shape. TW-1504 fix round (Rosa gate FAIL on facadc5): the domain
    endpoints originally depended on _require_org_admin, whose
    SsoConfigIn body made FastAPI demand the IdP fields alongside
    {org_id, domain} — challenge/verify answered 422 for every real
    request, so verified_domains could never be populated."""
    return _org_admin_claims(body.org_id, creds, db)


@saml_router.post("/sso/config")
@limiter.limit("10/hour")  # B2: config-change throttle
def sso_config(
    request: Request,
    body: SsoConfigIn,
    claims: dict = Depends(_require_org_admin),
    db: Client = Depends(get_db),
):
    """Store (or replace) an org's SAML IdP config. IdP settings are
    encrypted at the app layer before storage.

    TW-1504 (finding V1): the config is stored DISABLED (pending).
    Registering an IdP is not, by itself, trusted — a Twistor staff
    approval (POST /sso/config/{org_id}/approve) is what enables it,
    and ANY rewrite returns the config to pending, because swapping
    the IdP certificate is exactly the takeover move. In-flight
    domain challenges are cleared on rewrite; proven domain
    ownership (verified_domains) survives, since it does not depend
    on the IdP settings.
    """
    blob = encrypt_sso_settings(
        {
            "idp_entity_id": body.idp_entity_id,
            "idp_sso_url": body.idp_sso_url,
            "idp_x509_cert": _normalize_cert(body.idp_x509_cert),
        }
    )
    row = {
        "protocol": "saml",
        "settings_json": blob,
        "domains": [d.strip().lower() for d in body.domains],
        "is_enabled": False,
        "domain_challenges": {},
    }
    existing = (
        db.table("idn_sso_configs")
        .select("id")
        .eq("org_id", body.org_id)
        .limit(1)
        .execute()
    ).data
    if existing:
        (db.table("idn_sso_configs").update(row).eq("id", existing[0]["id"]).execute())
    else:
        db.table("idn_sso_configs").insert({"org_id": body.org_id, **row}).execute()
    log.info("identity: SAML SSO configured (pending approval) for org %s", body.org_id)
    return {
        "org_id": body.org_id,
        "protocol": "saml",
        "enabled": False,
        "domains": row["domains"],
    }


def _get_config(db: Client, org_id: str) -> dict:
    rows = (
        db.table("idn_sso_configs").select("*").eq("org_id", org_id).limit(1).execute()
    ).data
    if not rows:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no SSO config for this org",
        )
    return rows[0]


@saml_router.post("/sso/config/{org_id}/approve")
@limiter.limit("10/hour")  # B2
def sso_config_approve(
    org_id: str,
    request: Request,
    db: Client = Depends(get_db),
):
    """TW-1504: enable a pending SSO config — Twistor staff only.

    Gated by the TWISTOR_IDENTITY_STAFF_TOKEN env secret presented
    in the X-Twistor-Staff-Token header (constant-time compare).
    Fails CLOSED: with no staff token configured the endpoint is
    503, so a deployment that never sets the token can never enable
    a config through this route.
    """
    expected = os.environ.get("TWISTOR_IDENTITY_STAFF_TOKEN")
    if not expected:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="staff approval is not configured on this deployment",
        )
    provided = request.headers.get("x-twistor-staff-token") or ""
    if not hmac.compare_digest(provided, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="staff token required"
        )
    config_row = _get_config(db, org_id)
    (
        db.table("idn_sso_configs")
        .update({"is_enabled": True})
        .eq("id", config_row["id"])
        .execute()
    )
    log.info("identity: SAML SSO approved for org %s", org_id)
    return {"org_id": org_id, "protocol": "saml", "enabled": True}


# ---------------------------------------------------------------------------
# Domain ownership proof (DNS TXT challenge)
# ---------------------------------------------------------------------------

DOMAIN_VERIFICATION_PREFIX = "twistor-sso-domain-verification="


def _txt_records(domain: str) -> list[str]:
    """TXT records for a domain, flattened. Empty on any failure —
    callers fail closed. Isolated so tests can monkeypatch it."""
    try:
        import dns.resolver
    except ImportError:
        log.warning("identity: dnspython not installed; TXT lookup unavailable")
        return []
    try:
        answers = dns.resolver.resolve(domain, "TXT")
    except Exception:
        return []
    records = []
    for answer in answers:
        parts = getattr(answer, "strings", None)
        if parts:
            records.append(b"".join(parts).decode("utf-8", "replace"))
        else:
            records.append(str(answer).strip('"'))
    return records


@saml_router.post("/sso/config/domains/challenge")
@limiter.limit("10/hour")  # B2
def sso_domain_challenge(
    request: Request,
    body: SsoDomainIn,
    claims: dict = Depends(_require_domain_org_admin),
    db: Client = Depends(get_db),
):
    """Issue a DNS TXT challenge for one of the org's CLAIMED domains.
    The org proves control by publishing the returned value as a TXT
    record; until then the domain counts for nothing at the ACS."""
    config_row = _get_config(db, body.org_id)
    domain = body.domain.strip().lower()
    claimed = [d.strip().lower() for d in (config_row.get("domains") or [])]
    if domain not in claimed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="domain is not one of this org's claimed domains",
        )
    token = DOMAIN_VERIFICATION_PREFIX + secrets.token_hex(16)
    challenges = dict(config_row.get("domain_challenges") or {})
    challenges[domain] = token
    (
        db.table("idn_sso_configs")
        .update({"domain_challenges": challenges})
        .eq("id", config_row["id"])
        .execute()
    )
    return {"org_id": body.org_id, "domain": domain, "txt_value": token}


@saml_router.post("/sso/config/domains/verify")
@limiter.limit("10/hour")  # B2
def sso_domain_verify(
    request: Request,
    body: SsoDomainIn,
    claims: dict = Depends(_require_domain_org_admin),
    db: Client = Depends(get_db),
):
    """Check the TXT challenge; on a match the domain joins the org's
    verified_domains — the only domains the ACS will ever trust."""
    config_row = _get_config(db, body.org_id)
    domain = body.domain.strip().lower()
    challenges = dict(config_row.get("domain_challenges") or {})
    expected = challenges.get(domain)
    if not expected:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="no outstanding domain challenge; request one first",
        )
    if expected not in _txt_records(domain):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="TXT record not found for this domain yet",
        )
    verified = [d.strip().lower() for d in (config_row.get("verified_domains") or [])]
    if domain not in verified:
        verified.append(domain)
    del challenges[domain]
    (
        db.table("idn_sso_configs")
        .update({"verified_domains": verified, "domain_challenges": challenges})
        .eq("id", config_row["id"])
        .execute()
    )
    log.info("identity: domain %s verified for org %s", domain, body.org_id)
    return {"org_id": body.org_id, "domain": domain, "verified": True}


# ---------------------------------------------------------------------------
# SP machinery
# ---------------------------------------------------------------------------


def _public_api_url() -> str:
    return (
        os.environ.get("TWISTOR_IDENTITY_PUBLIC_API_URL")
        or settings.identity_public_api_url
    ).rstrip("/")


def _get_enabled_config(db: Client, org_id: str) -> dict:
    rows = (
        db.table("idn_sso_configs")
        .select("*")
        .eq("org_id", org_id)
        .eq("is_enabled", True)
        .limit(1)
        .execute()
    ).data
    if not rows:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no enabled SSO config for this org",
        )
    return rows[0]


def _sp_settings(org_id: str, config_row: dict) -> dict:
    """python3-saml settings dict from the stored (decrypted) IdP config."""
    idp = decrypt_sso_settings(config_row["settings_json"])
    base = _public_api_url()
    entity_id = (
        os.environ.get("TWISTOR_IDENTITY_SP_ENTITY_ID")
        or f"{base}/identity/saml/metadata"
    )
    return {
        "strict": True,
        "debug": False,
        "sp": {
            "entityId": entity_id,
            "assertionConsumerService": {
                "url": f"{base}/api/v1/identity/sso/saml/{org_id}/acs",
                "binding": SAML_BINDING_POST,
            },
            "NameIDFormat": "urn:oasis:names:tc:SAML:1.1:nameid-format:emailAddress",
        },
        "idp": {
            "entityId": idp["idp_entity_id"],
            "singleSignOnService": {
                "url": idp["idp_sso_url"],
                "binding": SAML_BINDING_REDIRECT,
            },
            "x509cert": idp["idp_x509_cert"],
        },
        "security": {
            "authnRequestsSigned": False,
            "logoutRequestSigned": False,
            "logoutResponseSigned": False,
            "wantMessagesSigned": False,
            "wantAssertionsSigned": True,
            "wantNameId": True,
        },
    }


def _prepare_request(req: Request, post_data: dict | None = None) -> dict:
    """Translate a Starlette request into OneLogin's request dict."""
    return {
        "https": "on" if req.url.scheme == "https" else "off",
        "http_host": (
            req.headers.get("host") or (req.client.host if req.client else "localhost")
        ),
        "server_port": req.url.port or (443 if req.url.scheme == "https" else 80),
        "script_name": req.url.path,
        "get_data": dict(req.query_params),
        "post_data": post_data or {},
    }


def _client_ip(req: Request) -> str | None:
    fwd = req.headers.get("x-forwarded-for")
    return (
        fwd.split(",")[0].strip() if fwd else (req.client.host if req.client else None)
    )


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _first(value) -> str | None:
    if isinstance(value, list):
        return value[0] if value else None
    return value


@saml_router.get("/sso/saml/{org_id}/login")
@limiter.limit("30/minute")  # B2
def saml_login(
    org_id: str,
    request: Request,
    db: Client = Depends(get_db),
    return_to: str | None = None,
):
    """SP-initiated login: redirect the browser to the org's IdP."""
    config_row = _get_enabled_config(db, org_id)
    auth = OneLogin_Saml2_Auth(
        _prepare_request(request), _sp_settings(org_id, config_row)
    )
    url = auth.login(return_to=return_to)
    return RedirectResponse(url, status_code=307)


@saml_router.post("/sso/saml/{org_id}/acs")
@limiter.limit("20/minute")  # B2
async def saml_acs(org_id: str, request: Request, db: Client = Depends(get_db)):
    """Assertion Consumer Service: validate the IdP response and mint a
    Twistor session for the asserted user.

    B5, REWRITTEN by TW-1504 (finding V1): the old text claimed that a
    signature-checked assertion makes email-match auto-link safe. It
    does not: the cert that pins the IdP is registered by the org
    admin, so any org owner could pin THEIR OWN IdP and assert any
    email — the assertion only proves the IdP vouches for the email,
    not that the org has any right to the account. Auto-link now
    requires BOTH:
      (a) the asserted email's domain is one the org has PROVEN it
          owns (DNS TXT challenge -> verified_domains), and
      (b) for an existing account, the user is ALREADY a member of
          this org.
    Otherwise the ACS refuses (403): no session, no membership, no
    verified stamp. A non-member must sign in normally and link SSO
    explicitly. Brand-new users are provisioned only under a
    verified domain.
    """
    config_row = _get_enabled_config(db, org_id)
    form = await request.form()
    post_data = {k: v for k, v in form.items()}
    auth = OneLogin_Saml2_Auth(
        _prepare_request(request, post_data), _sp_settings(org_id, config_row)
    )
    auth.process_response()
    errors = auth.get_errors()
    if errors or not auth.is_authenticated():
        log.warning("identity: SAML ACS rejected for org %s: %s", org_id, errors)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="SAML authentication failed",
        )

    attrs = auth.get_attributes() or {}
    email = _first(attrs.get("email"))
    nameid = auth.get_nameid() or ""
    if not email and "@" in nameid:
        email = nameid
    if not email:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="SAML response contained no email address",
        )
    email = email.strip().lower()

    # TW-1504 gate (a): the org must have PROVEN ownership of the
    # asserted email's domain. The claimed `domains` list alone is
    # self-asserted and counts for nothing here.
    domain = email.rsplit("@", 1)[-1]
    verified_domains = [
        d.strip().lower() for d in (config_row.get("verified_domains") or [])
    ]
    if domain not in verified_domains:
        log.warning(
            "identity: SAML ACS refused for org %s: domain %s not verified",
            org_id,
            domain,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="SSO sign-in refused: this org has not proven ownership "
            "of the asserted email domain",
        )

    existing = (
        db.table("idn_users").select("*").eq("email", email).limit(1).execute()
    ).data
    verified_at = _now_iso()
    if existing:
        user = existing[0]
        # TW-1504 gate (b): an existing account is only ever signed in
        # through an org it ALREADY belongs to. No silent membership,
        # no stamp, no session otherwise.
        membership = (
            db.table("idn_org_memberships")
            .select("id")
            .eq("user_id", user["id"])
            .eq("org_id", org_id)
            .limit(1)
            .execute()
        ).data
        if not membership:
            log.warning(
                "identity: SAML ACS refused for org %s: user %s is not a member",
                org_id,
                user["id"],
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="SSO sign-in refused: this account is not a member "
                "of this org; sign in and link SSO explicitly",
            )
        if not user.get("email_verified_at"):
            (
                db.table("idn_users")
                .update({"email_verified_at": verified_at})
                .eq("id", user["id"])
                .execute()
            )
            user["email_verified_at"] = verified_at
    else:
        # New user under a domain the org has proven it owns:
        # provisioning here is the legitimate enterprise flow.
        user = (
            db.table("idn_users")
            .insert(
                {
                    "email": email,
                    "email_verified_at": verified_at,
                }
            )
            .execute()
        ).data[0]
        db.table("idn_org_memberships").insert(
            {
                "user_id": user["id"],
                "org_id": org_id,
                "role": "member",
            }
        ).execute()

    log.info("identity: SAML sign-in for %s in org %s", user["id"], org_id)
    return service._open_session(
        db, user, _client_ip(request), request.headers.get("user-agent")
    )
