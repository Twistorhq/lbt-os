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
        // N5: the registry placeholder is NOT a real source. Until a store
        // payload overrides it (source name differs from the registry
        // placeholder), present it honestly as the pending store source.
        const isPendingSource = !!def.sourcePending && sourceName === def.source.name
        const displaySource = isPendingSource
          ? 'Trades feed store — pending, no upstream source confirmed yet'
          : sourceName
        // N5: the direct TW-446 NWS fallback is a distinct path from the
        // store path and is labeled as such wherever its data is shown.
        const isFallback = s.via === 'fallback-direct-nws'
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
                  sourceName: displaySource,
                  count: s.events ? s.events.length : undefined,
                  droppedCount: s.droppedCount || 0,
                })}
                {isFallback && (
                  <span className="tv-feed-via"> · via direct NWS fallback (TW-446 live module) — not the Trades feed store</span>
                )}
                {isPendingSource && (
                  <span className="tv-feed-via"> · awaiting a store payload with a confirmed upstream source</span>
                )}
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
          {FEED_LAYERS.map((def) => {
            const s = feedState?.[def.id] || {}
            const legendSourceName = s.source?.name || def.source.name
            const pending = !!def.sourcePending && legendSourceName === def.source.name
            const legendSource = pending
              ? 'Trades feed store — pending source (no upstream source confirmed yet)'
              : legendSourceName
            const viaBit = s.via === 'fallback-direct-nws' ? ' · via direct NWS fallback (TW-446), not the feed store' : ''
            return (
              <li key={def.id}>
                <span
                  className={`tv-overlay-pin ${def.pinClass} tv-overlay-pin-legend`}
                  style={{ '--pin': def.color }}
                  aria-hidden="true"
                >
                  <span>{def.glyph}</span>
                </span>{' '}
                {def.label} · source: {legendSource}{viaBit}
              </li>
            )
          })}
          {/* N2: clients and prospects are distinct pins — gold square for
              clients, violet circle for prospects — listed separately. */}
          <li>
            <span className="tv-pin tv-pin-client tv-overlay-pin-legend" style={{ '--pin': '#F0B35D' }} aria-hidden="true">
              <span>◆</span>
            </span>{' '}
            Clients (shop records) · source: your Trades data
          </li>
          <li>
            <span className="tv-pin tv-pin-prospect tv-overlay-pin-legend" style={{ '--pin': '#7C5CFF' }} aria-hidden="true">
              <span>◈</span>
            </span>{' '}
            Prospects (shop records) · source: your Trades data
          </li>
        </ul>
        <p className="tv-note">
          Note: alerts or events with no mappable location (for example county-based NWS alerts with no
          geometry or point) cannot be pinned — they are counted as dropped in the layer status above,
          so a layer showing 0 events may still have dropped alerts.
        </p>
      </div>
    </fieldset>
  )
}
