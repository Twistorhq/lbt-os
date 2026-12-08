// Prepared by Twistor Holdings LLC
// Public overlay modules — single entry point (TW-446).

export {
  fetchJson,
  cached,
  clearOverlayCache,
  safeFetch,
  assertAllowedUrl,
  assertLatLon,
  OverlayError,
  ALLOWED_HOSTS,
} from './http.js';

export { fetchRecentPermits, fetchPermitsNear, PERMIT_SOURCE } from './permits.js';

export { fetchAlerts, fetchCurrentConditions, NWS_SOURCE } from './nws.js';

export {
  FEED_LAYERS,
  WEATHER_ALERTS_LAYER,
  ROAD_INCIDENTS_LAYER,
  feedLayerById,
  normalizeGeoEvent,
  normalizeFeedPayload,
  nwsAlertsToFeedPayload,
  layerFreshness,
  layerStatusLine,
  isRefetchDue,
} from './geoEvents.js';
