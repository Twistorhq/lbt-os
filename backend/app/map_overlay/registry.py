"""Feed registry for the Trades map overlay (TW-1778).

Every layer the BIG MAP can show is a record here BEFORE it is wired:
name, source, endpoint, refresh cadence, staleness budget, and the
license/terms verdict verified first-hand on the date noted. A feed
whose terms bar the use, or that needs a key, does not enter the
default path; it is recorded disabled with the reason, so the next
engineer does not have to re-litigate it.

Admission rules (TW-1737 fences, FOSS-first):
- Public, keyless, no paid API in the default path.
- The feed carries its own geometry (no geocoding, ever).
- Terms verified first-hand and written down in the record.

Prepared by Twistor Holdings LLC
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class LayerSpec:
    layer_id: str
    name: str
    source: str  # publisher / operator of the feed
    adapter: str  # key into adapters.PARSERS
    feed_url: str  # may contain {area} for per-service-area feeds
    default_area: str | None  # service-area selector when feed_url has one
    refresh_cadence_seconds: int  # how often the producer refreshes
    stale_after_seconds: int  # no successful fetch inside this = stale
    license: str  # license / terms verdict, verified first-hand
    terms_url: str
    terms_verified_on: str  # ISO date the terms were read first-hand
    enabled: bool = True
    notes: str = ""


LAYERS: dict[str, LayerSpec] = {
    "weather_alerts": LayerSpec(
        layer_id="weather_alerts",
        name="Weather alerts",
        source="NOAA National Weather Service (api.weather.gov)",
        adapter="nws_alerts",
        feed_url="https://api.weather.gov/alerts/active?area={area}",
        default_area="CO",
        refresh_cadence_seconds=300,
        stale_after_seconds=1200,
        license=(
            "Public domain (US Government work). NWS API documentation, read "
            "first-hand 2026-12-08: the API is open data, free to use for any "
            "purpose, no API key; an identifying User-Agent header is "
            "required; do not claim the data as our own or imply NOAA/NWS "
            "endorsement."
        ),
        terms_url="https://www.weather.gov/documentation/services-web-api",
        terms_verified_on="2026-12-08",
        notes=(
            "Per-shop service area: {area} is the shop's state. Alerts with "
            "no polygon geometry are stored unlocated (zone-based alerts); "
            "they are counted, never geocoded into a guessed point."
        ),
    ),
    "road_events_wzdx": LayerSpec(
        layer_id="road_events_wzdx",
        name="Road work zones and closures (WZDx)",
        source="Kansas Department of Transportation, via the USDOT WZDx Feed Registry",
        adapter="wzdx_workzone",
        feed_url="https://ks.carsprogram.org/carsapi_v1/api/wzdx",
        default_area=None,
        refresh_cadence_seconds=60,  # declared by the feed itself
        stale_after_seconds=900,
        license=(
            "CC0 1.0. The feed declares its own license in "
            "road_event_feed_info.license "
            "(https://creativecommons.org/publicdomain/zero/1.0/), read "
            "first-hand from the live feed 2026-12-08. The USDOT WZDx Feed "
            "Registry (data.transportation.gov dataset 69qe-yiui) lists "
            "this producer needapikey=false, also verified 2026-12-08. "
            "WZDx exists so infrastructure owners make harmonized road "
            "data available for third-party use (USDOT)."
        ),
        terms_url="https://www.transportation.gov/av/data/wzdx",
        terms_verified_on="2026-12-08",
        notes=(
            "WZDx is the per-service-area pattern: a shop's layer is the "
            "registry-listed WZDx producer for its state, swapped by "
            "feed_url. Kansas DOT is the wired default producer (keyless, "
            "CC0, 60-second cadence, adjacent-state proof of the pattern)."
        ),
    ),
    "road_events_cdot": LayerSpec(
        layer_id="road_events_cdot",
        name="Road events, Colorado (COtrip WZDx)",
        source="Colorado Department of Transportation (COtrip)",
        adapter="wzdx_workzone",
        feed_url="https://data.cotrip.org/api/v1/wzdx",
        default_area=None,
        refresh_cadence_seconds=300,
        stale_after_seconds=1200,
        license=(
            "NOT ADMITTED to the keyless default path. The USDOT WZDx "
            "Feed Registry lists the CDOT feed needapikey=true (verified "
            "first-hand 2026-12-08) and COtrip's own help routes data-feed "
            "access through a request/registration flow. A free CDOT key "
            "would unlock it, but no key ships in the default path."
        ),
        terms_url="https://www.cotrip.org/help/117/Traveler-Information-Data-Feed-Access",
        terms_verified_on="2026-12-08",
        enabled=False,
        notes=(
            "Enable only when a shop supplies its own CDOT API key through "
            "explicit configuration. The parser is the same WZDx parser as "
            "road_events_wzdx, so enabling is a config change, not a build."
        ),
    ),
}


# Consumer-facing aliases (TW-1778 fix round, Rosa Hold 2): Sofia's
# frontend contract names the road layer "road_incidents"; the store's
# native id stays "road_events_wzdx". The backend adapts — an alias
# resolves to the canonical registry id, and the tradeview envelope
# echoes the id the caller asked for.
LAYER_ALIASES: dict[str, str] = {
    "road_incidents": "road_events_wzdx",
}


def resolve_layer_id(layer_id: str) -> str:
    """Map a consumer alias to its canonical registry layer id."""
    return LAYER_ALIASES.get(layer_id, layer_id)


def get_layer(layer_id: str) -> LayerSpec:
    """Look up a layer record; KeyError names the unknown id."""
    try:
        return LAYERS[layer_id]
    except KeyError:
        raise KeyError(f"unknown overlay layer: {layer_id}") from None


def enabled_layers() -> list[LayerSpec]:
    return [spec for spec in LAYERS.values() if spec.enabled]
