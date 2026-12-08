// Prepared by Twistor Holdings LLC
// Normalized geo-event feed contract for the Trades map overlay (TW-1778).
// Zero dependencies, no framework imports — same portability contract as
// the TW-446 overlay modules beside this file.
//
// PATTERN (clean-room, TW-1737 / TW-1778): OSIRIS fuses many heterogeneous
// public feeds into one toggleable layer stack on a single map. The pattern
// mined here is that fusion shape — a feed registry, one normalized
// geo-event shape every layer speaks, and per-layer freshness the UI can
// show honestly. No OSIRIS code was pulled, cloned, vendored, or run.
//
// THE CONTRACT (what Dre's backend feed store serves, and what the map
// reads — TW-1778 backend half):
//
//   GET /api/v1/tradeview/geo-events?layer=<layerId>&lat=<n>&lon=<n>
//   -> {
//        layer: 'weather_alerts',
//        source: { name: 'National Weather Service', url: 'https://…' },
//        fetchedAt: '<ISO timestamp of the upstream fetch>',
//        events: [ GeoEvent, … ]
//      }
//
//   GeoEvent = {
//     id: string,               // stable upstream id
//     layer: layerId,           // which feed layer it belongs to
//     title: string,            // headline shown in the popup
//     detail: string,           // may be ''
//     severity: string,         // upstream wording, '' when none
//     lat: number, lon: number, // point events; geometry may carry area
//     geometry: GeoJSON|null,   // polygons (e.g. alert areas) when present
//     startsAt: ISO|null, endsAt: ISO|null,
//     source: { name, url },    // per-event source (falls back to payload)
//     fetchedAt: ISO,           // when the store fetched this event
//   }
//
// Every event and every payload carries source + fetchedAt. The UI derives
// LIVE / STALE from those timestamps and from fetch success — a layer is
// never called live on the strength of a toggle alone.

export const WEATHER_ALERTS_LAYER = 'weather_alerts';
export const ROAD_INCIDENTS_LAYER = 'road_incidents';

/**
 * The feed registry: every external layer the Trades map can overlay.
 * `ttlMs` is the honest freshness budget — past it, data reads STALE.
 * `glyph` / `color` are the overlay pin language: deliberately NOT the
 * shop-pin language (gold square = client, violet circle = prospect).
 * Overlay pins are hollow outline markers with a warning glyph, so an
 * external event can never read as a shop record.
 */
export const FEED_LAYERS = Object.freeze([
  Object.freeze({
    id: WEATHER_ALERTS_LAYER,
    label: 'Weather alerts',
    source: Object.freeze({ name: 'National Weather Service', url: 'https://www.weather.gov' }),
    ttlMs: 5 * 60 * 1000,
    glyph: '▲',
    color: '#6fd3ff',
    pinClass: 'tv-overlay-pin-weather',
  }),
  Object.freeze({
    id: ROAD_INCIDENTS_LAYER,
    label: 'Road & traffic incidents',
    // N5: this registry entry is a PLACEHOLDER, not a real upstream source.
    // No road source is confirmed until a store payload overrides it with
    // its own source (Dre's registry: Kansas DOT WZDx, CC0). The panel must
    // present it as pending/store, never as the source of the data.
    source: Object.freeze({ name: 'Trades feed store (road incidents) — pending source, not yet confirmed', url: '' }),
    sourcePending: true,
    ttlMs: 5 * 60 * 1000,
    glyph: '!',
    color: '#ffb020',
    pinClass: 'tv-overlay-pin-road',
  }),
]);

export function feedLayerById(layerId) {
  return FEED_LAYERS.find((l) => l.id === layerId) || null;
}

function asIsoOrNull(value) {
  if (!value) return null;
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? null : d.toISOString();
}

function asFiniteNumber(value) {
  const n = typeof value === 'string' ? Number(value) : value;
  return typeof n === 'number' && Number.isFinite(n) ? n : null;
}

function normalizeSource(raw, fallback) {
  const name = raw && typeof raw.name === 'string' && raw.name.trim() ? raw.name.trim() : fallback?.name || '';
  const url = raw && typeof raw.url === 'string' ? raw.url : fallback?.url || '';
  return { name, url };
}

/**
 * Normalize one raw geo-event (store shape, or close variants: lat/lng,
 * latitude/longitude, GeoJSON Point geometry) into the contract shape.
 * Returns null for anything without a usable id/title/position — one
 * malformed event never kills its layer (self-healing, as in TW-446).
 */
export function normalizeGeoEvent(raw, { layerId, payloadSource, payloadFetchedAt } = {}) {
  if (!raw || typeof raw !== 'object') return null;
  // H2: a per-event layer that differs from the payload/requested layer is
  // dropped — never painted with the requested layer's pin/legend.
  if (raw.layer && layerId && raw.layer !== layerId) return null;
  const layer = raw.layer || layerId || '';
  if (!feedLayerById(layer)) return null;
  let lat = asFiniteNumber(raw.lat ?? raw.latitude);
  let lon = asFiniteNumber(raw.lon ?? raw.lng ?? raw.longitude);
  if ((lat === null || lon === null) && raw.geometry?.type === 'Point') {
    const [gLon, gLat] = raw.geometry.coordinates || [];
    lat = asFiniteNumber(gLat);
    lon = asFiniteNumber(gLon);
  }
  const geometry = raw.geometry && raw.geometry.type !== 'Point' ? raw.geometry : null;
  // Area-only events (alert polygons) are mappable without a point.
  if (lat === null && lon === null && !geometry) return null;
  if (lat !== null && (lat < -90 || lat > 90)) return null;
  if (lon !== null && (lon < -180 || lon > 180)) return null;
  const id = String(raw.id ?? '');
  const title = String(raw.title ?? raw.event ?? raw.headline ?? '').trim();
  if (!id || !title) return null;
  return {
    id,
    layer,
    title,
    detail: String(raw.detail ?? raw.description ?? ''),
    severity: String(raw.severity ?? ''),
    lat,
    lon,
    geometry,
    startsAt: asIsoOrNull(raw.startsAt ?? raw.onset ?? raw.starts_at),
    endsAt: asIsoOrNull(raw.endsAt ?? raw.expires ?? raw.ends_at),
    source: normalizeSource(raw.source, payloadSource),
    fetchedAt: asIsoOrNull(raw.fetchedAt ?? raw.fetched_at) || payloadFetchedAt || null,
  };
}

/**
 * Normalize a whole store payload into { layer, source, fetchedAt, events }.
 * Throws on a payload that does not name a registered layer — a wrong-layer
 * answer must fail loudly, not paint another feed's pins.
 */
export function normalizeFeedPayload(raw, expectedLayerId) {
  if (!raw || typeof raw !== 'object') throw new Error('Feed payload is not an object');
  const layerId = raw.layer || expectedLayerId;
  const def = feedLayerById(layerId);
  if (!def) throw new Error(`Unknown feed layer: ${String(layerId)}`);
  if (expectedLayerId && layerId !== expectedLayerId) {
    throw new Error(`Feed payload layer mismatch: asked ${expectedLayerId}, got ${layerId}`);
  }
  const source = normalizeSource(raw.source, def.source);
  // H1: NEVER fabricate fetchedAt. Missing/invalid provenance stays null,
  // which layerFreshness renders UNAVAILABLE/STALE — never LIVE. Stamping
  // "now" here made provenance-free data look freshly fetched.
  const fetchedAt = asIsoOrNull(raw.fetchedAt ?? raw.fetched_at);
  const rawEvents = Array.isArray(raw.events) ? raw.events : Array.isArray(raw.features) ? raw.features : [];
  const events = [];
  for (const e of rawEvents) {
    try {
      const n = normalizeGeoEvent(e, { layerId, payloadSource: source, payloadFetchedAt: fetchedAt });
      if (n) events.push(n);
    } catch {
      // skip the malformed event, keep the rest of the layer
    }
  }
  // N4: dropped events (malformed, layer-mismatched, or without any
  // mappable point/geometry — e.g. county-based NWS alerts) are counted,
  // never silently swallowed, so "0 events" cannot hide an active alert.
  return { layer: layerId, source, fetchedAt, events, droppedCount: rawEvents.length - events.length, via: 'store' };
}

/**
 * Adapt the existing live NWS overlay module's output (TW-446 fetchAlerts)
 * into the geo-event contract, so the weather layer has a real-data path
 * even before Dre's store endpoint lands. Source + fetchedAt pass through
 * untouched — this is the same live NWS data, relabeled honestly.
 */
export function nwsAlertsToFeedPayload({ alerts, fetchedAt, source }) {
  // H1 applies here too: an invalid/missing fetchedAt normalizes to null
  // (never "now"); a valid one passes through with its instant untouched.
  const honestFetchedAt = asIsoOrNull(fetchedAt);
  const events = [];
  for (const a of alerts || []) {
    const n = normalizeGeoEvent(
      {
        id: a.id,
        title: a.event,
        detail: a.headline || a.description || '',
        severity: a.severity,
        geometry: a.geometry,
        // Point-less polygon alerts anchor at their first coordinate so a
        // pin exists; the polygon itself also renders when present.
        lat: a.geometry?.type === 'Polygon' ? a.geometry.coordinates?.[0]?.[0]?.[1] : undefined,
        lon: a.geometry?.type === 'Polygon' ? a.geometry.coordinates?.[0]?.[0]?.[0] : undefined,
        startsAt: a.onset,
        endsAt: a.expires,
      },
      { layerId: WEATHER_ALERTS_LAYER, payloadSource: source, payloadFetchedAt: honestFetchedAt },
    );
    if (n) events.push(n);
  }
  // N4 + N5: droppedCount surfaces geometry-less alerts; `via` labels this
  // as the direct TW-446 NWS fallback, distinct from the store path.
  return {
    layer: WEATHER_ALERTS_LAYER,
    source,
    fetchedAt: honestFetchedAt,
    events,
    droppedCount: (alerts || []).length - events.length,
    via: 'fallback-direct-nws',
  };
}

/**
 * The one freshness verdict every layer renders by.
 *
 *   off          layer toggled off — nothing claimed, nothing shown
 *   loading      first fetch in flight, no data yet
 *   live         last fetch succeeded AND is inside the layer's TTL
 *   stale        we hold (or held) data but the feed is dead, errored, or
 *                older than its TTL — NEVER presented as live
 *   unavailable  layer on, fetch failed, and we have never had data
 *
 * @param {{enabled:boolean, loading?:boolean, fetchedAt?:string|null,
 *          error?:string|null, now?:number, ttlMs:number}} s
 */
export function layerFreshness({ enabled, loading = false, fetchedAt = null, error = null, now = Date.now(), ttlMs }) {
  if (!enabled) return 'off';
  if (error) return fetchedAt ? 'stale' : 'unavailable';
  if (!fetchedAt) return loading ? 'loading' : 'unavailable';
  const age = now - new Date(fetchedAt).getTime();
  if (!Number.isFinite(age)) return 'unavailable';
  // N1: a future fetchedAt (negative age) is clamped out of LIVE — a
  // timestamp ahead of the clock cannot be trusted as fresh, and without
  // this it would read LIVE until now passed fetchedAt + TTL.
  if (age < 0) return 'stale';
  return age <= ttlMs ? 'live' : 'stale';
}

/**
 * N3: is an enabled layer due a refetch? Due once its data reaches the TTL
 * boundary (or it has no successful fetch yet and is not already loading /
 * errored into its retry). TradeView's refetch loop polls this on a tick
 * and on a per-layer TTL interval, so LIVE is maintained by real refetches
 * — and a failed refetch simply lets the data age into STALE as before.
 */
export function isRefetchDue({ enabled, loading = false, fetchedAt = null, now = Date.now(), ttlMs }) {
  if (!enabled || loading) return false;
  if (!fetchedAt) return false; // the initial load owns the first fetch
  const age = now - new Date(fetchedAt).getTime();
  if (!Number.isFinite(age)) return true;
  return age >= ttlMs;
}

/** Human line for a layer's freshness, e.g. "LIVE · refreshed 11:42 AM". */
export function layerStatusLine({ freshness, fetchedAt, sourceName, count, droppedCount }) {
  const when = fetchedAt ? new Date(fetchedAt).toLocaleTimeString() : null;
  const countBit = typeof count === 'number' ? `${count} event${count === 1 ? '' : 's'} · ` : '';
  // N4: a dropped count rides every status line that has one, so a LIVE
  // layer showing 0 pinned events still discloses unmappable alerts.
  const droppedBit = droppedCount ? ` · ${droppedCount} dropped (no mappable location)` : '';
  switch (freshness) {
    case 'live':
      return `${countBit}LIVE · source: ${sourceName} · refreshed ${when}${droppedBit}`;
    case 'stale':
      return `${countBit}STALE · source: ${sourceName} · last refreshed ${when || 'never'} — feed not updating, treat with care${droppedBit}`;
    case 'unavailable':
      return `Unavailable · source: ${sourceName} · feed unreachable — showing no overlay pins for this layer${droppedBit}`;
    case 'loading':
      return `Loading · source: ${sourceName}…`;
    default:
      return `Off · source: ${sourceName}`;
  }
}
