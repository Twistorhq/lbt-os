// Prepared by Twistor Holdings LLC.
//
// TW-1778: OSIRIS-pattern feed overlay panel for the Trades BIG MAP
// (TradeView). Renders, for every registered external feed layer:
//   - an independent toggle (never bundled with the shop's own pins),
//   - a legend entry naming the layer, its pin glyph, and its SOURCE,
//   - an honest freshness line: LIVE only when the last fetch succeeded
//     inside the layer's TTL; a dead or expired feed reads STALE.
//
// Pure presentational component: TradeView owns fetching and the Leaflet
// layers; this panel owns what the operator sees and toggles. That split
// is what lets the toggle / legend / staleness behaviour be unit-tested
// without a map engine.

import { FEED_LAYERS, layerFreshness, layerStatusLine } from '../../overlays/geoEvents.js'

export const FEED_FRESHNESS_LABEL = {
  live: 'LIVE',
  stale: 'STALE',
  unavailable: 'UNAVAILABLE',
  loading: 'LOADING',
  off: 'OFF',
}

/**
 * @param {{
 *   feedState: Object<string, {enabled:boolean, loading?:boolean,
 *     fetchedAt?:string|null, error?:string|null,
 *     source?:{name:string}, events?:Array}>,
 *   onToggle: (layerId:string, enabled:boolean)=>void,
 *   now?: number,
 * }} props — `now` is injectable so freshness is deterministic in tests.
 */
export default function FeedOverlayPanel({ feedState, onToggle, now = Date.now() }) {
  return (
    <fieldset>
      <legend>External feed overlays</legend>
      {FEED_LAYERS.map((def) => {
        const s = feedState?.[def.id] || { enabled: false }
        const freshness = layerFreshness({
          enabled: !!s.enabled,
          loading: !!s.loading,
          fetchedAt: s.fetchedAt || null,
          error: s.error || null,
          now,
          ttlMs: def.ttlMs,
        })
        const sourceName = s.source?.name || def.source.name
        return (
          <div key={def.id} className="tv-feed-layer" data-layer={def.id} data-freshness={freshness}>
            <label
              className="tv-check"
              title={`${def.label} — external feed from ${sourceName}. Overlay pins are external events, never shop records.`}
            >
              <input
                type="checkbox"
                checked={!!s.enabled}
                onChange={(e) => onToggle(def.id, e.target.checked)}
                aria-label={`${def.label} overlay`}
              />
              {def.label}
              <span
                className={`tv-feed-badge tv-feed-badge-${freshness}`}
                role="status"
                aria-label={`Feed status: ${FEED_FRESHNESS_LABEL[freshness]}`}
              >
                {FEED_FRESHNESS_LABEL[freshness]}
              </span>
            </label>
            {s.enabled && (
              <p className="tv-note tv-feed-status">
                {layerStatusLine({
                  freshness,
                  fetchedAt: s.fetchedAt || null,
                  sourceName,
                  count: s.events ? s.events.length : undefined,
                })}
              </p>
            )}
          </div>
        )
      })}
      <div className="tv-feed-legend" aria-label="Feed overlay legend">
        <p className="tv-note" style={{ marginTop: '0.4rem' }}>
          Overlay legend — external events, not shop records:
        </p>
        <ul className="tv-feed-legend-list">
          {FEED_LAYERS.map((def) => (
            <li key={def.id}>
              <span
                className={`tv-overlay-pin ${def.pinClass} tv-overlay-pin-legend`}
                style={{ '--pin': def.color }}
                aria-hidden="true"
              >
                <span>{def.glyph}</span>
              </span>{' '}
              {def.label} · source: {feedState?.[def.id]?.source?.name || def.source.name}
            </li>
          ))}
          <li>
            <span className="tv-pin tv-pin-prospect tv-overlay-pin-legend" style={{ '--pin': '#7C5CFF' }} aria-hidden="true">
              <span>◈</span>
            </span>{' '}
            Shop records (prospects / clients) · source: your Trades data
          </li>
        </ul>
      </div>
    </fieldset>
  )
}
