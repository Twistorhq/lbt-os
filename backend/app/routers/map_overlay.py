"""Map overlay read API for the Trades BIG MAP (TW-1778).

Read-only by design: ingest runs out of band (worker/cron) through
app.map_overlay.service.ingest_layer, so this router adds no write
surface. Same auth posture as Trade View: a valid token plus an
eligible active subscription, and the payload is public-feed data
(not org data), identical for every subscriber.

The map reads ONLY the normalized store through these endpoints:
layers with their freshness state, and events with layer attribution
and a per-event stale stamp. A layer whose feed has stopped
refreshing reports state="stale" here; it never masquerades as live.

Prepared by Twistor Holdings LLC
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from ..auth import require_tradeview_subscription
from ..limiter import enforce_user_limit
from ..map_overlay import service

router = APIRouter(
    prefix="/map-overlay",
    tags=["map-overlay"],
    dependencies=[Depends(require_tradeview_subscription)],
)

_MAP_OVERLAY_RATE_LIMIT = "120/hour"


@router.get("/layers")
def get_layers(
    _user_limit: Annotated[None, Depends(enforce_user_limit(_MAP_OVERLAY_RATE_LIMIT))],
):
    """Registry records with live health: state, age, event counts."""
    return {"layers": service.layer_statuses(service.get_default_store())}


@router.get("/events")
def get_events(
    layers: str | None = None,
    bbox: str | None = None,
    include_unlocated: bool = False,
    _user_limit: Annotated[
        None, Depends(enforce_user_limit(_MAP_OVERLAY_RATE_LIMIT))
    ] = None,
):
    """Normalized geo-events from the store, layer-filterable.

    layers: comma-separated registry layer ids (default: all enabled).
    bbox: "min_lon,min_lat,max_lon,max_lat".
    """
    layer_ids = (
        [part.strip() for part in layers.split(",") if part.strip()] if layers else None
    )
    bbox_tuple: tuple[float, float, float, float] | None = None
    if bbox:
        parts = bbox.split(",")
        if len(parts) != 4:
            raise HTTPException(
                status_code=422, detail="bbox must be min_lon,min_lat,max_lon,max_lat"
            )
        try:
            bbox_tuple = tuple(float(p) for p in parts)  # type: ignore[assignment]
        except ValueError:
            raise HTTPException(
                status_code=422, detail="bbox values must be numbers"
            ) from None
    events = service.list_events(
        service.get_default_store(),
        layer_ids=layer_ids,
        bbox=bbox_tuple,
        include_unlocated=include_unlocated,
    )
    return {"events": events, "count": len(events)}
