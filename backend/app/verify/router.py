"""Twistor Verification Engine: verdict-only API (TW-658, spec S5.6).

The boundary every consumer (Twistor Identity first) talks to:

- POST /verify/sessions: create a session. Refused with 403 while
  the D3 production capture flag is off: capture cannot occur.
  The caller may supply a pre-hashed device_ref velocity
  reference. The network velocity reference is derived by the
  service from the connection itself (TW-1508) and keyed-hashed;
  a caller-supplied network_ref is ignored, and raw device or
  network identifiers never reach this service.
- POST /verify/sessions/{id}/document and /selfie: guided-capture
  payloads over TLS. Images go to the encrypted staging path and
  nowhere else; identity data never travels in URLs.
- POST /verify/sessions/{id}/liveness: issue the session's active
  liveness challenges, so stage 4 can complete over this surface;
  the selfie is evaluated against the set issued here.
- GET /verify/sessions/{id}: the verdict only (status, tier,
  confidence band, age band, decided_at), owner only. No images,
  no extracted fields, no scores beyond the band.
- POST /verify/anchors/lookup: service-to-service; answers whether
  an identity anchor exists and whether it is banned. Booleans.
- GET /verify/consent/policy, POST /verify/consent, POST
  /verify/consent/withdraw (TW-1506): the consent moment itself.
  These ride the store, not the pipeline, so they work while
  capture is off — withdrawal is a right, not a capture feature.

Auth is the Twistor Identity JWT, verified exactly as the Social
router verifies it; the member's user_id is the token subject and
is never taken from a request body.
"""

from __future__ import annotations

import base64
import binascii
import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel
from supabase import Client

from ..database import get_db
from ..limiter import limiter

log = logging.getLogger(__name__)

router = APIRouter(prefix="/verify", tags=["verify"])
_bearer_scheme = HTTPBearer(auto_error=False)


def _verified_claims(
    creds: HTTPAuthorizationCredentials = Depends(_bearer_scheme),
) -> dict:
    if not creds:
        raise HTTPException(status_code=401, detail="missing credentials")
    # Local import, the Social router's pattern: identity is the
    # auth authority and is not imported at module load.
    from ..identity import service as idn_service
    from ..identity import tokens as idn_tokens

    try:
        claims = idn_tokens.verify_access_token(
            idn_service.get_verification_keypairs(), creds.credentials
        )
    except idn_tokens.TokenError:
        raise HTTPException(status_code=401, detail="invalid token") from None
    if not claims.get("sub"):
        raise HTTPException(status_code=401, detail="token has no subject")
    return claims


def get_pipeline(db: Client = Depends(get_db)):
    """Build the production pipeline (overridable in tests).

    Heavy wiring is lazy: importing this router never imports the
    model stack, and a flag-off deployment never builds a port.
    """
    import os

    from .engine.adapters import missing_model_paths, real_ports, secondary_port
    from .engine.config import EngineConfig
    from .engine.crypto import AesGcmEncryptor
    from .engine.hashing import FieldHasher
    from .engine.pipeline import VerificationPipeline
    from .engine.staging import EncryptedFileStaging
    from .engine.store import SupabaseVerifyStore

    config = EngineConfig.from_env()
    if not config.production_capture_enabled:
        # The D3 refusal runs ahead of key material: a flag-off
        # deployment answers the honest 403 even before its keys
        # are provisioned (Rosa's m3). Keys are mandatory only
        # when capture is on.
        raise HTTPException(
            status_code=403,
            detail=(
                "production capture is disabled (TW-654 D3): the "
                "capture flag stays off until counsel's written "
                "review is filed"
            ),
        )
    missing_models = missing_model_paths()
    if missing_models:
        # TW-1505 (finding V2): capture enabled without its models
        # is a deployment that cannot prove liveness. Refuse to
        # build the pipeline at all, naming the unset paths, so
        # the gap is a startup failure and never a None score the
        # verdict could mistake for clean.
        raise HTTPException(
            status_code=503,
            detail=(
                "verification models are not configured: "
                + ", ".join(missing_models)
                + " must be set before capture can run (TW-1505)"
            ),
        )
    template_key = base64.b64decode(os.environ["VFY_TEMPLATE_KEY_B64"])
    encryptor = AesGcmEncryptor(template_key)
    from pathlib import Path

    staging = EncryptedFileStaging(
        Path(os.environ.get("VFY_STAGING_DIR", "/tmp/vfy-staging")), encryptor
    )
    return VerificationPipeline(
        store=SupabaseVerifyStore(db),
        staging=staging,
        hasher=FieldHasher(os.environ["VFY_HMAC_KEY"].encode("utf-8")),
        encryptor=encryptor,
        ports=real_ports(),
        config=config,
        # TW-678: the secondary identity stage's source. The
        # factory configures none today (no $0 records source
        # exists); see engine/adapters.secondary_port.
        secondary_port=secondary_port(),
    )


def get_store(db: Client = Depends(get_db)):
    """The verify store on its own (overridable in tests).

    TW-1506: consent routes ride this, never get_pipeline — the
    pipeline builder refuses with 403 while capture is off, but
    granting and especially WITHDRAWING consent are legal acts that
    must work in exactly that state.
    """
    from .engine.store import SupabaseVerifyStore

    return SupabaseVerifyStore(db)


class ConsentGrant(BaseModel):
    document_type: str


@router.get("/consent/policy")
@limiter.limit("60/minute")
def consent_policy(
    request: Request,
    claims: dict = Depends(_verified_claims),
):
    """The versioned consent instrument, presented before the grant
    moment (TW-654 D1: consent is a standalone moment against the
    version of the text shown)."""
    from .engine.config import (
        CONSENT_POLICY_TEXT,
        CONSENT_POLICY_VERSION,
        RETENTION_SCHEDULE_TEXT,
        RETENTION_SCHEDULE_VERSION,
    )

    return {
        "policy_version": CONSENT_POLICY_VERSION,
        "policy_text": CONSENT_POLICY_TEXT,
        "retention_schedule_version": RETENTION_SCHEDULE_VERSION,
        "retention_schedule_text": RETENTION_SCHEDULE_TEXT,
    }


@router.post("/consent")
@limiter.limit("10/hour")
def grant_consent_route(
    request: Request,
    body: ConsentGrant,
    claims: dict = Depends(_verified_claims),
    store=Depends(get_store),
):
    """Record the member's affirmative consent act. The user id is
    the token subject, never a body field."""
    from .engine.consent import grant_consent

    row = grant_consent(store, claims["sub"], body.document_type)
    return {
        "granted": True,
        "consent_type": row["consent_type"],
        "policy_version": row["policy_version"],
        "retention_schedule_version": row["retention_schedule_version"],
    }


@router.post("/consent/withdraw")
@limiter.limit("10/hour")
def withdraw_consent_route(
    request: Request,
    claims: dict = Depends(_verified_claims),
    store=Depends(get_store),
):
    """Exercise the BIPA withdrawal: consents revoked, standing
    dropped, templates scheduled for destruction, and the age
    attestation superseded (all inside engine withdraw_consent)."""
    from datetime import datetime, timezone

    from .engine.consent import withdraw_consent

    return withdraw_consent(store, claims["sub"], at=datetime.now(timezone.utc))


class SessionCreate(BaseModel):
    document_type: str
    tier_requested: int = 2
    # The device velocity reference, pre-hashed by the calling
    # client; the verify service never sees the raw identifier it
    # was hashed from. network_ref is still accepted in the
    # payload for compatibility but is IGNORED (TW-1508): the
    # network reference is derived server-side from the
    # connection, so no caller can choose the reference it is
    # velocity-checked under.
    device_ref: str | None = None
    network_ref: str | None = None


class DocumentSubmit(BaseModel):
    image_b64: str


class SelfieSubmit(BaseModel):
    image_b64: str
    # The guided capture's frame burst: short frame images from
    # the same capture as the selfie, base64 each. Landmarks are
    # derived from these frames server-side (TW-1505); the client
    # no longer supplies landmark coordinates, which were never
    # evidence of anything. This supersedes the client-side
    # MediaPipe shape spec S5.2.4 originally described.
    frame_images_b64: list[str] = []


class AnchorLookup(BaseModel):
    anchor_hash: str


def _decode_image(payload: str) -> bytes:
    try:
        return base64.b64decode(payload, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(status_code=422, detail="image_b64 is not base64")


@router.post("/sessions", status_code=201)
@limiter.limit("10/hour")
def create_session(
    request: Request,
    body: SessionCreate,
    claims: dict = Depends(_verified_claims),
    pipeline=Depends(get_pipeline),
):
    from .engine.errors import (
        CaptureDisabled,
        ConsentRequired,
        DocumentClassNotEnabled,
    )

    # TW-1508: the network velocity reference comes from the
    # connection the request actually arrived on, keyed-hashed by
    # the pipeline. A proxied deployment must make request.client
    # the real peer (the proxy-headers posture is a deployment
    # setting); what the service never does is take the reference
    # from the request body.
    network_ref = (
        pipeline.network_ref_for(request.client.host)
        if request.client and request.client.host
        else None
    )
    try:
        view = pipeline.start_session(
            claims["sub"],
            body.document_type,
            body.tier_requested,
            device_ref=body.device_ref,
            network_ref=network_ref,
        )
    except CaptureDisabled as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except (ConsentRequired, DocumentClassNotEnabled) as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    return {"verification_id": view.id, "status": view.status}


@router.post("/sessions/{session_id}/document")
@limiter.limit("20/hour")
def submit_document(
    request: Request,
    session_id: str,
    body: DocumentSubmit,
    claims: dict = Depends(_verified_claims),
    pipeline=Depends(get_pipeline),
):
    from app.verify.benchmark.stages import StageUnavailable

    from .engine.errors import SessionStateError, UnknownSession

    try:
        status = pipeline.submit_document(
            session_id, claims["sub"], _decode_image(body.image_b64)
        )
    except UnknownSession:
        raise HTTPException(status_code=404, detail="unknown session")
    except PermissionError:
        raise HTTPException(status_code=403, detail="not your session")
    except SessionStateError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except StageUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    return {"status": status}


@router.post("/sessions/{session_id}/liveness")
@limiter.limit("20/hour")
def begin_liveness(
    request: Request,
    session_id: str,
    claims: dict = Depends(_verified_claims),
    pipeline=Depends(get_pipeline),
):
    from .engine.errors import SessionStateError, UnknownSession

    try:
        challenges = pipeline.begin_liveness(session_id, claims["sub"])
    except UnknownSession:
        raise HTTPException(status_code=404, detail="unknown session")
    except PermissionError:
        raise HTTPException(status_code=403, detail="not your session")
    except SessionStateError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return {"challenges": challenges}


@router.post("/sessions/{session_id}/selfie")
@limiter.limit("20/hour")
def submit_selfie(
    request: Request,
    session_id: str,
    body: SelfieSubmit,
    claims: dict = Depends(_verified_claims),
    pipeline=Depends(get_pipeline),
):
    from app.verify.benchmark.stages import StageUnavailable

    from .engine.errors import SessionStateError, UnknownSession

    frame_images = [_decode_image(frame) for frame in body.frame_images_b64]
    try:
        view = pipeline.submit_selfie(
            session_id, claims["sub"], _decode_image(body.image_b64), frame_images
        )
    except UnknownSession:
        raise HTTPException(status_code=404, detail="unknown session")
    except PermissionError:
        raise HTTPException(status_code=403, detail="not your session")
    except SessionStateError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except StageUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    return view.as_dict()


@router.get("/sessions/{session_id}")
@limiter.limit("60/minute")
def get_session(
    request: Request,
    session_id: str,
    claims: dict = Depends(_verified_claims),
    pipeline=Depends(get_pipeline),
):
    from .engine.errors import UnknownSession

    try:
        view = pipeline.get_verdict(session_id, claims["sub"])
    except UnknownSession:
        raise HTTPException(status_code=404, detail="unknown session")
    except PermissionError:
        raise HTTPException(status_code=403, detail="not your session")
    return view.as_dict()


@router.post("/anchors/lookup")
@limiter.limit("120/minute")
def anchor_lookup(
    request: Request,
    body: AnchorLookup,
    claims: dict = Depends(_verified_claims),
    pipeline=Depends(get_pipeline),
):
    return pipeline.anchor_lookup(body.anchor_hash)
