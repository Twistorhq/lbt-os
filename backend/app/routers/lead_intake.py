"""Lead intake (public, keyed) and the follow-up queue (signed in).

Public:  POST /api/v1/intake/leads   header X-Twistor-Intake-Key
         The key resolves to exactly one org server side; the body
         cannot choose the org. The response echoes no lead data.
Owner:   POST /api/v1/intake/keys            create, raw key shown once
         GET  /api/v1/intake/keys            list, hashes never returned
         POST /api/v1/intake/keys/{id}/revoke
         GET  /api/v1/follow-ups/due         queue with drafts, sends nothing

Prepared by Twistor Holdings LLC
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Request

from ..auth import AuthContext, get_auth
from ..database import get_db
from ..lead_intake import service
from ..limiter import enforce_user_limit, limiter

router = APIRouter(tags=["lead-intake"])


def _org_for_key(db, raw_key: str | None) -> str:
    if not raw_key or not raw_key.startswith(service.KEY_PREFIX):
        raise HTTPException(status_code=401, detail="intake key required")
    rows = (
        db.table("lead_intake_keys")
        .select("org_id, revoked_at")
        .eq("key_hash", service.hash_key(raw_key))
        .limit(1)
        .execute()
    ).data or []
    if not rows or rows[0].get("revoked_at"):
        raise HTTPException(status_code=401, detail="intake key not valid")
    return rows[0]["org_id"]


@router.post("/intake/leads", status_code=202)
@limiter.limit("20/hour")
def submit_lead(
    request: Request,
    form: Annotated[dict[str, Any], Body()],
    x_twistor_intake_key: Annotated[str | None, Header()] = None,
):
    db = get_db()
    org_id = _org_for_key(db, x_twistor_intake_key)
    try:
        row = service.normalize_submission(form)
    except service.IntakeRejected as exc:
        if str(exc) == "spam":
            return {"received": True}  # quiet drop: tell bots nothing
        raise HTTPException(status_code=422, detail=str(exc)) from None
    row["org_id"] = org_id
    db.table("leads").insert(row).execute()
    return {"received": True}


@router.post("/intake/keys", status_code=201)
def create_key(
    auth: Annotated[AuthContext, Depends(get_auth)],
    label: Annotated[str, Body(embed=True, max_length=60)] = "Website form",
):
    raw = service.new_intake_key()
    created = (
        get_db()
        .table("lead_intake_keys")
        .insert(
            {"org_id": auth.org_id, "key_hash": service.hash_key(raw), "label": label}
        )
        .execute()
    ).data[0]
    return {"id": created["id"], "label": label, "key": raw, "shown_once": True}


@router.get("/intake/keys")
def list_keys(auth: Annotated[AuthContext, Depends(get_auth)]):
    return (
        get_db()
        .table("lead_intake_keys")
        .select("id, label, created_at, revoked_at")
        .eq("org_id", auth.org_id)
        .execute()
    ).data or []


@router.post("/intake/keys/{key_id}/revoke")
def revoke_key(key_id: str, auth: Annotated[AuthContext, Depends(get_auth)]):
    result = (
        get_db()
        .table("lead_intake_keys")
        .update({"revoked_at": datetime.now(timezone.utc).isoformat()})
        .eq("id", key_id)
        .eq("org_id", auth.org_id)
        .execute()
    )
    if not result.data:
        raise HTTPException(status_code=404, detail="key not found")
    return {"revoked": True}


@router.get("/follow-ups/due")
def follow_ups_due(
    auth: Annotated[AuthContext, Depends(get_auth)],
    _user_limit: Annotated[None, Depends(enforce_user_limit("120/hour"))],
):
    db = get_db()
    leads = (
        db.table("leads")
        .select(
            "id, name, status, phone, email, service_interest, estimated_value, "
            "follow_up_at, contacted_at"
        )
        .eq("org_id", auth.org_id)
        .limit(2000)
        .execute()
    ).data or []
    org = (
        db.table("organizations")
        .select("name")
        .eq("id", auth.org_id)
        .limit(1)
        .execute()
    ).data or []
    items = service.due_follow_ups(leads, shop_name=org[0].get("name") if org else None)
    return {"due": items, "count": len(items), "sending": "not_wired"}
