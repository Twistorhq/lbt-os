"""Shop God's-eye map read API (Trades).

GET /api/v1/shop-map returns the caller's own org data shaped for the
map: KPI strip, located layers, money at risk, saved-job math. Read
only; no write surface. Every query is scoped to auth.org_id. Storm
and market overlays come from the existing /map-overlay endpoints.

A table or column that does not exist yet (migration not applied)
is reported in data_status.unavailable and read as empty, never as an
error that hides the rest of the map.

Prepared by Twistor Holdings LLC
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends

from ..auth import AuthContext, get_auth
from ..database import get_db
from ..limiter import enforce_user_limit
from ..shop_map import build_shop_map

router = APIRouter(prefix="/shop-map", tags=["shop-map"])

_ROW_CAP = 2000
_COLUMNS = {
    "leads": "id, name, status, estimated_value, follow_up_at, contacted_at, "
    "created_at, updated_at, lat, lon",
    "customers": "id, name, lat, lon",
    "jobs": "id, customer_id, technician_id, job_type, status, scheduled_at, "
    "completed_at, total",
    "technicians": "id, name, active",
}


def _rows(db, table: str, org_id: str, missing: list[str]) -> list[dict[str, Any]]:
    try:
        return (
            db.table(table)
            .select(_COLUMNS[table])
            .eq("org_id", org_id)
            .limit(_ROW_CAP)
            .execute()
            .data
            or []
        )
    except Exception as exc:
        text = str(exc)
        if "Could not find the table" in text or "does not exist" in text:
            missing.append(table)  # table or a selected column absent
            return []
        raise


@router.get("")
def get_shop_map(
    auth: Annotated[AuthContext, Depends(get_auth)],
    _user_limit: Annotated[None, Depends(enforce_user_limit("120/hour"))],
):
    db = get_db()
    missing: list[str] = []
    org_rows = (
        db.table("organizations")
        .select("plan")
        .eq("id", auth.org_id)
        .limit(1)
        .execute()
    ).data or []
    payload = build_shop_map(
        leads=_rows(db, "leads", auth.org_id, missing),
        customers=_rows(db, "customers", auth.org_id, missing),
        jobs=_rows(db, "jobs", auth.org_id, missing),
        technicians=_rows(db, "technicians", auth.org_id, missing),
        plan=(org_rows[0].get("plan") if org_rows else None),
    )
    payload["data_status"] = {"unavailable": missing, "row_cap": _ROW_CAP}
    return payload
