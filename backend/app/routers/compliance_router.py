"""Denver compliance router API (TW-1851).

Classify, route, inspect the rule table, read the audit log. There
is deliberately no endpoint that bids, quotes, contracts, pulls a
permit, or moves homeowner money; the platform is marketplace and
software, never the contractor.

Prepared by Twistor Holdings LLC
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from ..auth import AuthContext, get_auth
from ..compliance_router import service
from ..compliance_router.models import JobIntake, Provider
from ..compliance_router.rules import load_table

router = APIRouter(prefix="/compliance-router", tags=["compliance-router"])


class RouteRequest(BaseModel):
    job: JobIntake
    providers: list[Provider] = Field(default_factory=list)


@router.get("/rules")
def get_rules(auth: Annotated[AuthContext, Depends(get_auth)]):
    """The active rule table, as data, with sources."""
    return load_table().model_dump(mode="json")


@router.post("/classify")
def classify_job(job: JobIntake, auth: Annotated[AuthContext, Depends(get_auth)]):
    return service.classify(job).model_dump(mode="json")


@router.post("/route")
def route_job(body: RouteRequest, auth: Annotated[AuthContext, Depends(get_auth)]):
    result = service.route(body.job, body.providers, org_id=auth.org_id)
    return result.model_dump(mode="json")


@router.get("/audit")
def list_audit(auth: Annotated[AuthContext, Depends(get_auth)], limit: int = 100):
    records = service.get_default_store().list(
        org_id=auth.org_id, limit=max(0, min(limit, 500))
    )
    return [r.model_dump(mode="json") for r in records]
