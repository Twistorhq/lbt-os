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
        try:
            # N4 (fix round): inverted / out-of-range boxes are a client
            # error (422), not an honest empty result.
            service.validate_bbox(bbox_tuple)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from None
    events = service.list_events(
        service.get_default_store(),
        layer_ids=layer_ids,
        bbox=bbox_tuple,
        include_unlocated=include_unlocated,
    )
    return {"events": events, "count": len(events)}


# ---------------------------------------------------------------------------
# Sofia's frontend contract (TW-1778 fix round, Rosa Hold 2): the backend
# adapts to the shape her normalizer + tests already encode. Mounted in
# main.py under the same /api/v1 prefix, so the full path is
# GET /api/v1/tradeview/geo-events?layer=&lat=&lon=
# ---------------------------------------------------------------------------

tradeview_router = APIRouter(
    prefix="/tradeview",
    tags=["tradeview"],
    dependencies=[Depends(require_tradeview_subscription)],
)


@tradeview_router.get("/geo-events")
def get_tradeview_geo_events(
    layer: str,
    lat: float | None = None,
    lon: float | None = None,
    _user_limit: Annotated[
        None, Depends(enforce_user_limit(_MAP_OVERLAY_RATE_LIMIT))
    ] = None,
):
    """ONE layer per call, in the frontend's normalized envelope.

    layer: registry id or consumer alias (road_incidents ->
    road_events_wzdx). lat/lon: the map point; translated to an internal
    bbox. Both or neither — a lone coordinate is a 422, as are
    out-of-range coordinates and an unknown layer.
    """
    if (lat is None) != (lon is None):
        raise HTTPException(
            status_code=422, detail="lat and lon must be given together"
        )
    if lat is not None and not (-90.0 <= lat <= 90.0):
        raise HTTPException(status_code=422, detail="lat must be within [-90, 90]")
    if lon is not None and not (-180.0 <= lon <= 180.0):
        raise HTTPException(status_code=422, detail="lon must be within [-180, 180]")
    try:
        return service.tradeview_payload(
            service.get_default_store(), layer, lat=lat, lon=lon
        )
    except KeyError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
