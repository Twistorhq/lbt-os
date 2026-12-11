/**
 * Night check-in helpers (Social safety loop, spec Section 7.1).
 *
 * The geofence verdict is computed ON THE DEVICE: the backend takes a
 * verdict, an accuracy bucket and a time, never coordinates. These pure
 * helpers turn the device position and the revealed venue point into
 * that verdict. Nothing here sends or stores a coordinate.
 *
 * GEOFENCE_RADIUS_M is a product choice the backend does not define
 * (geo.py has is_within_radius but no radius). 150 m is a default for
 * the founder to confirm.
 *
 * Prepared by Twistor Holdings LLC
 */
export const GEOFENCE_RADIUS_M = 150
export const FINE_ACCURACY_M = 50
const EARTH_RADIUS_M = 6371000

function toRad(deg) {
  return (deg * Math.PI) / 180
}

/** Great-circle distance in metres, the same formula as geo.haversine_m. */
export function haversineM(lat1, lon1, lat2, lon2) {
  const dLat = toRad(lat2 - lat1)
  const dLon = toRad(lon2 - lon1)
  const a =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.sin(dLon / 2) ** 2
  return 2 * EARTH_RADIUS_M * Math.asin(Math.sqrt(a))
}

function isNum(v) {
  return typeof v === 'number' && Number.isFinite(v)
}

/**
 * The arrival verdict for one position against one venue point.
 * Returns null when either point is unusable, so the caller never
 * sends a verdict it could not compute.
 */
export function arrivalVerdict(position, venue, radiusM = GEOFENCE_RADIUS_M) {
  const c = position && position.coords
  if (!c || !isNum(c.latitude) || !isNum(c.longitude)) return null
  if (!venue || !isNum(venue.latitude) || !isNum(venue.longitude)) return null
  const distance = haversineM(c.latitude, c.longitude, venue.latitude, venue.longitude)
  const accuracy = isNum(c.accuracy) ? c.accuracy : Infinity
  return {
    withinGeofence: distance <= radiusM,
    accuracyBucket: accuracy <= FINE_ACCURACY_M ? 'fine' : 'coarse',
  }
}

/** Wrap navigator.geolocation.getCurrentPosition in a promise. */
export function currentPosition(geolocation, options = { enableHighAccuracy: true, timeout: 15000 }) {
  return new Promise((resolve, reject) => {
    if (!geolocation || typeof geolocation.getCurrentPosition !== 'function') {
      reject(new Error('geolocation unavailable'))
      return
    }
    geolocation.getCurrentPosition(resolve, reject, options)
  })
}
