// Prepared by Twistor Holdings LLC.
//
// Twistor Trade View — internal command edition, first-class app page.
// Map with prospect/client pins, dossier panel, one-button diagnostics,
// read-only SQL sandbox, and insight-layer toggles.
// Data: clearly-labeled SAMPLE records (no real businesses, no invented
// metrics). Storm layer is LIVE NWS data (keyless, api.weather.gov).
// TW-446: permits + current-conditions layers are LIVE public data
// (Denver ArcGIS Hub, NWS) via framework-agnostic overlay modules.
// Basemap: Leaflet + Esri Dark Gray canvas (dark) / OSM standard (terrain).
// Both keyless — no API keys, no accounts. Esri tiles require attribution.

import { useEffect, useMemo, useRef, useState, Fragment } from 'react'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import './tradeview/tradeview.css'
import {
  SAMPLE_COMPANIES,
  SAMPLE_PROVENANCE,
  TRADE_FILTERS,
  KIND_FILTERS,
  INSIGHT_PANELS,
} from './tradeview/tradeviewSample'
import { safeHttpsUrl } from './tradeview/urlSafe'
import { buildOpportunities, OPPORTUNITY_ESTIMATE_NOTE } from './tradeview/stormOpportunity'
import { tradeviewApi } from '../lib/api'
import { isSampleMode } from '../lib/sampleMode'
// TW-446: framework-agnostic public-data overlays (vanilla JS, zero deps).
// Same modules the Astro website imports verbatim — no React/Leaflet inside.
import { fetchRecentPermits, PERMIT_SOURCE, fetchAlerts, fetchCurrentConditions, NWS_SOURCE, safeFetch } from '../overlays/index.js'
import { FEED_LAYERS, WEATHER_ALERTS_LAYER, normalizeFeedPayload, nwsAlertsToFeedPayload, isRefetchDue } from '../overlays/geoEvents.js'
import FeedOverlayPanel from './tradeview/FeedOverlayPanel.jsx'

const DENVER = [39.7392, -104.9903]
const STORM_COLORS = { tornado: '#FF4D5E', wind: '#FFB020', hail: '#6FD3FF', other: '#7C5CFF' }
const OPP_COLOR = '#FFC94D' // revenue gold — opportunity layer is visually distinct from risk red
const PERMIT_COLORS = { residential: '#F0B35D', commercial: '#F97316' } // TW-446: amber / safety-orange

// TW-446: single HTML-escaping helper for Leaflet popup templates.
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
}[c]))

// TW-1778: load one external feed layer. Dre's normalized geo-event store
// is the primary path (GET /api/v1/tradeview/geo-events). When the store
// does not answer yet, the weather layer falls back to the direct live
// NWS module (TW-446) — the same real data, source + fetchedAt intact.
// Layers with no direct source (road incidents) get NO fallback data:
// a dead store reads as an error, which the UI renders STALE /
// UNAVAILABLE — never invented pins, never fake-live.
export async function loadFeedLayer(def, { storeFetch, weatherFetch } = {}) {
  if (storeFetch) {
    try {
      const r = await storeFetch({ layer: def.id, lat: DENVER[0], lon: DENVER[1] })
      return normalizeFeedPayload(r.data ?? r, def.id)
    } catch (storeErr) {
      if (def.id !== WEATHER_ALERTS_LAYER || !weatherFetch) throw storeErr
      // fall through to the direct live source below
    }
  }
  if (def.id === WEATHER_ALERTS_LAYER && weatherFetch) {
    const result = await weatherFetch()
    if (!result.ok) throw new Error(result.error || 'Weather feed unreachable')
    // N5: nwsAlertsToFeedPayload tags this `via: 'fallback-direct-nws'` so
    // the panel/popup label it as the direct TW-446 path, not the store.
    return nwsAlertsToFeedPayload(result.data)
  }
  throw new Error(`No feed source available for layer ${def.id}`)
}

// N3: refetch loop — an enabled layer is refreshed on its own TTL cadence
// so LIVE is maintained by real refetches, not by a toggle-time fetch that
// quietly ages out. A failed refetch goes through loadOne's error path:
// last-good data stays, the error flips the verdict to STALE.
// Exported (with injectable timers) so the cadence is unit-testable.
export function startFeedRefetchLoop(def, callback, { setIntervalFn = setInterval, clearIntervalFn = clearInterval } = {}) {
  const id = setIntervalFn(callback, def.ttlMs)
  return () => clearIntervalFn(id)
}

export { isRefetchDue }

const SQL_COLUMNS = ['id', 'name', 'kind', 'trade', 'address', 'phone', 'owner', 'email']

function stormColor(event) {
  const e = String(event || '').toLowerCase()
  if (e.includes('tornado')) return STORM_COLORS.tornado
  if (e.includes('thunderstorm') || e.includes('wind')) return STORM_COLORS.wind
  if (e.includes('hail')) return STORM_COLORS.hail
  return STORM_COLORS.other
}

function PinIcon({ company }) {
  const color = company.kind === 'client' ? '#F0B35D' : '#7C5CFF'
  const shape = company.kind === 'client' ? 'tv-pin-client' : 'tv-pin-prospect'
  const glyph = company.kind === 'client' ? '◆' : '◈'
  return (
    <span className={`tv-pin tv-pin-enter ${shape}`} style={{ '--pin': color }} aria-hidden="true">
      <span>{glyph}</span>
    </span>
  )
}

function PublicRecords({ records }) {
  if (!records || records.length === 0) {
    return <p className="tv-empty">No public-record links yet — check back soon.</p>
  }
  return (
    <ul style={{ margin: '0.5rem 0', paddingLeft: '1.1rem', fontSize: '0.9rem' }}>
      {records.map((r, i) => {
        const href = safeHttpsUrl(r.url)
        return (
          <li key={i} style={{ margin: '0.35rem 0' }}>
            {href ? (
              <a href={href} target="_blank" rel="noopener noreferrer">{r.label}</a>
            ) : (
              <span style={{ color: '#a8a29a' }}>{r.label} (link unavailable)</span>
            )}
          </li>
        )
      })}
    </ul>
  )
}

export function InsightPanels() {
  // Sample records carry no assessed insights — honest empty states only.
  return (
    <>
      {INSIGHT_PANELS.map((p) => (
        <div key={p.id}>
          <h3>{p.title}</h3>
          <p className="tv-empty">Not assessed yet — add data. {p.desc}</p>
        </div>
      ))}
    </>
  )
}

// Read-only SQL sandbox over a company dataset.
// Genuinely read-only: only a SELECT subset is parsed and executed in-memory.
// Anything else is rejected with a clear message.
// `rows` defaults to the sample dataset; live mode passes the live pins.
export function runSandboxQuery(sql, dataset = SAMPLE_COMPANIES) {
  const text = String(sql || '').trim()
  if (!text) return { error: 'Type a SELECT query to run against the sample dataset.' }
  if (/;/.test(text)) return { error: 'One statement at a time — no semicolons.' }
  if (!/^\s*(select|with)\b/i.test(text)) {
    return { error: 'Read-only sandbox: only SELECT queries are allowed.' }
  }
  const m = text.match(
    /^\s*select\s+(.+?)\s+from\s+companies\s*(?:where\s+(.+?))?\s*(?:limit\s+(\d+))?\s*$/i
  )
  if (!m) {
    return {
      error:
        'Supported shape: SELECT <columns|*> FROM companies [WHERE trade = \'x\' | kind = \'x\' | name LIKE \'%x%\'] [LIMIT n]',
    }
  }
  const colsRaw = m[1].trim()
  const cols = colsRaw === '*' ? SQL_COLUMNS : colsRaw.split(',').map((c) => c.trim().toLowerCase())
  const bad = cols.filter((c) => !SQL_COLUMNS.includes(c))
  if (bad.length > 0) {
    return { error: `Unknown column(s): ${bad.join(', ')}. Available: ${SQL_COLUMNS.join(', ')}` }
  }
  let rows = dataset.slice()
  const where = (m[2] || '').trim()
  if (where) {
    const wm = where.match(/^(trade|kind|name)\s*(=|like)\s*'(.*)'$/i)
    if (!wm) return { error: 'WHERE supports: trade = \'x\', kind = \'x\', name LIKE \'%x%\'' }
    const [, field, op, value] = wm
    const f = field.toLowerCase()
    if (op.toLowerCase() === '=') {
      rows = rows.filter((r) => String(r[f]).toLowerCase() === value.toLowerCase())
    } else {
      const needle = value.replace(/%/g, '').toLowerCase()
      rows = rows.filter((r) => String(r[f]).toLowerCase().includes(needle))
    }
  }
  const limit = m[3] ? parseInt(m[3], 10) : 100
  rows = rows.slice(0, Math.min(limit, 100))
  return { columns: cols, rows: rows.map((r) => cols.map((c) => r[c] ?? '')) }
}

function SqlSandbox({ rows, datasetLabel }) {
  const [query, setQuery] = useState("SELECT name, kind, trade FROM companies WHERE trade = 'HVAC'")
  const [result, setResult] = useState(null)
  const run = () => setResult(runSandboxQuery(query, rows))
  return (
    <div className="tv-sandbox">
      <h3>SQL sandbox — read-only</h3>
      <p className="tv-note">SELECT-only subset over the {datasetLabel}. Nothing is written anywhere.</p>
      <label htmlFor="tv-sql" className="tv-note" style={{ display: 'block', marginBottom: '0.35rem' }}>
        Query
      </label>
      <textarea
        id="tv-sql"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        spellCheck={false}
        aria-describedby="tv-sql-help"
      />
      <p id="tv-sql-help" className="tv-note">
        Example: SELECT name, kind FROM companies WHERE kind = &apos;prospect&apos; LIMIT 5
      </p>
      <button type="button" className="tv-btn" onClick={run} style={{ marginTop: '0.5rem' }}>
        Run query
      </button>
      {result?.error && (
        <p className="tv-sql-error" role="alert">{result.error}</p>
      )}
      {result && !result.error && (
        <table className="tv-table">
          <thead>
            <tr>{result.columns.map((c) => <th key={c}>{c}</th>)}</tr>
          </thead>
          <tbody>
            {result.rows.map((row, i) => (
              <tr key={i}>{row.map((v, j) => <td key={j}>{v}</td>)}</tr>
            ))}
          </tbody>
        </table>
      )}
      {result && !result.error && result.rows.length === 0 && (
        <p className="tv-empty">No rows matched.</p>
      )}
    </div>
  )
}

// TW-306: What Should We Do — ranked action queue. Client-safe: plain
// language, dollars, and the single next move. No SQL, no code.
export function ActionQueue({ actions, error }) {
  if (error) return <p className="tv-empty">Couldn't load actions — check your connection and try again.</p>
  if (!actions) return <p className="tv-empty">Loading actions…</p>
  if (actions.length === 0)
    return <p className="tv-empty">Nothing to do — no open leaks right now.</p>
  return (
    <div className="tv-actions">
      <h3>What should we do</h3>
      <ol style={{ margin: '0.5rem 0', paddingLeft: '1.3rem', fontSize: '0.9rem' }}>
        {actions.slice(0, 5).map((a) => (
          <li key={a.id} style={{ margin: '0.5rem 0' }}>
            <strong>{a.entity_name}</strong> — {a.title}
            {a.expected_recovery != null && (
              <> · <span className="tv-kind">${Number(a.expected_recovery).toLocaleString()} expected</span></>
            )}
            <div className="tv-note" style={{ marginTop: '0.15rem' }}>
              <strong>Do:</strong> {a.next_move}
            </div>
            <div className="tv-note" style={{ marginTop: '0.15rem' }}>
              <strong>Tech:</strong>{' '}
              {a.tech_assignment && a.tech_assignment.tech
                ? `${a.tech_assignment.tech.name} — ${a.tech_assignment.reason}`
                : (a.tech_assignment && a.tech_assignment.reason) || 'No roster connected yet.'}
            </div>
          </li>
        ))}
      </ol>
      <p className="tv-provenance">
        Ranked by expected recovery. Weights are heuristic priors, tuned per shop — not measured rates.
      </p>
    </div>
  )
}

// TW-303: executive summary of the Leak Map — client-safe, no SQL, no code.
// This is the piece the client edition consumes: plain-language money story.
export function LeakExecutiveSummary({ data }) {
  if (!data) return null
  const totals = data.totals || {}
  const top = (data.leaks || []).slice(0, 5)
  return (
    <div className="tv-leak-summary">
      <h3>Money on the table</h3>
      <p className="tv-leak-headline">{data.headline}</p>
      <p className="tv-note" style={{ marginTop: 0 }}>
        {totals.findings} findings
        {totals.located > 0 && ` · ${totals.located} pinned on the map`}
        {totals.unlocated > 0 && ` · ${totals.unlocated} need${totals.unlocated === 1 ? 's' : ''} an address to pin`}
        {totals.partial && ' · partial scan'}
      </p>
      {top.length > 0 && (
        <ul>
          {top.map((l) => (
            <li key={l.id}>
              <strong>{l.entity_name}</strong> — {l.title}
              {l.dollars != null && <> · ${Number(l.dollars).toLocaleString()}</>}
            </li>
          ))}
        </ul>
      )}
      <p className="tv-provenance">Live from your leak scan — every figure from your own data, nothing invented.</p>
    </div>
  )
}

// TW-301: live dossier facts + leak findings for the selected pin.
// Rendered only when signed in; sample mode keeps the static Facts block.
// MINOR 1 (Rosa): an `error` prop renders an honest failure note — the
// panel must never sit on "Loading…" forever.
export function LiveDossier({ dossier, error }) {
  if (error) return <p className="tv-empty">Couldn't load the live dossier — check your connection and try again.</p>
  if (!dossier) return <p className="tv-empty">Loading live dossier…</p>
  const facts = dossier.facts || {}
  const findings = dossier.leak_findings || []
  return (
    <>
      <h3>Facts</h3>
      {Object.keys(facts).length > 0 ? (
        <dl className="tv-facts">
          {Object.entries(facts).map(([k, v]) => (
            <Fragment key={k}>
              <dt>{k}</dt>
              <dd>{String(v)}</dd>
            </Fragment>
          ))}
        </dl>
      ) : (
        <p className="tv-empty">No facts on file yet.</p>
      )}
      <h3>Leak findings</h3>
      {findings.length > 0 ? (
        <ul style={{ margin: '0.5rem 0', paddingLeft: '1.1rem', fontSize: '0.9rem' }}>
          {findings.map((f, i) => (
            <li key={i} style={{ margin: '0.35rem 0' }}>
              <strong>{f.title}</strong>
              {f.estimated_value != null && (
                <> — <span className="tv-kind">${Number(f.estimated_value).toLocaleString()}</span></>
              )}
              {f.recommended_action && <div className="tv-note">{f.recommended_action}</div>}
            </li>
          ))}
        </ul>
      ) : (
        <p className="tv-empty">No leak findings for this record yet.</p>
      )}
      <p className="tv-provenance">{dossier.provenance}</p>
    </>
  )
}

// TW-301: server-generated diagnostics from live data.
// MINOR 1 (Rosa): an `error` prop renders an honest failure note.
export function LiveDiagnosticsReport({ data, error, onClose }) {
  if (error) return <p className="tv-empty">Couldn't load the live diagnostics — check your connection and try again.</p>
  if (!data) return <p className="tv-empty">Loading diagnostics…</p>
  const findings = data.leak_findings || []
  return (
    <div className="tv-report" role="region" aria-label={`Diagnostics report for ${data.entity_name}`}>
      <h4>Diagnostics — {data.entity_name}</h4>
      <p className="tv-provenance">LIVE report — generated from your connected data.</p>
      <p><strong>Snapshot:</strong> {data.snapshot}</p>
      {findings.length > 0 ? (
        <>
          <p><strong>Leak findings ({findings.length}):</strong></p>
          <ul style={{ margin: '0.5rem 0', paddingLeft: '1.1rem', fontSize: '0.9rem' }}>
            {findings.map((f, i) => (
              <li key={i} style={{ margin: '0.35rem 0' }}>
                {f.title}
                {f.estimated_value != null && (
                  <> — <span className="tv-kind">${Number(f.estimated_value).toLocaleString()}</span></>
                )}
              </li>
            ))}
          </ul>
        </>
      ) : (
        <p><strong>Leak findings:</strong> none for this record.</p>
      )}
      <p><strong>Recommended next step:</strong> {data.recommended_next_step}</p>
      <div style={{ display: 'flex', gap: '0.6rem', marginTop: '0.7rem' }}>
        <button type="button" className="tv-btn" onClick={() => window.print()}>Print report</button>
        <button type="button" className="tv-btn" onClick={onClose}>Close</button>
      </div>
    </div>
  )
}

export function DiagnosticsReport({ company, onClose }) {  return (
    <div className="tv-report" role="region" aria-label={`Diagnostics report for ${company.name}`}>
      <h4>Prospect diagnostics — {company.name}</h4>
      <p className="tv-provenance">SAMPLE report — generated from demo data, not a real assessment.</p>
      <p><strong>Snapshot:</strong> {company.trade} · {company.kind} · {company.address}</p>
      <p><strong>Pitch angle:</strong> {company.pitch}</p>
      <p><strong>Marketing gap:</strong> {company.marketing}</p>
      <p><strong>Suggested next step:</strong> Run a What-Happened leak check on their follow-up
        flow, then bring the one-page leave-behind.</p>
      <p className="tv-provenance">Provenance: {company.provenance}</p>
      <div style={{ display: 'flex', gap: '0.6rem', marginTop: '0.7rem' }}>
        <button type="button" className="tv-btn" onClick={() => window.print()}>Print report</button>
        <button type="button" className="tv-btn" onClick={onClose}>Close</button>
      </div>
    </div>
  )
}

export default function TradeView() {
  const [bootDone, setBootDone] = useState(false)
  const [search, setSearch] = useState('')
  const [kinds, setKinds] = useState({ prospect: true, client: true })
  const [trades, setTrades] = useState({ HVAC: true, Plumbing: true, Electrical: true })
  const [basemap, setBasemap] = useState('dark')
  const [stormOn, setStormOn] = useState(false)
  const [oppOn, setOppOn] = useState(false)
  const [stormNote, setStormNote] = useState('')
  const [stormFeatures, setStormFeatures] = useState([])
  // TW-446: public-data overlay layers (live, keyless).
  const [permitsOn, setPermitsOn] = useState(false)
  const [permitsNote, setPermitsNote] = useState('')
  const [wxOn, setWxOn] = useState(false)
  const [wxNote, setWxNote] = useState('')
  const [selectedId, setSelectedId] = useState(null)
  const [showReport, setShowReport] = useState(false)
  // TW-301: live backend state. Signed-in users get real pins/dossiers/
  // diagnostics from /api/v1/tradeview; signed-out visitors stay on the
  // clearly-labeled sample dataset (TW-295).
  const [livePins, setLivePins] = useState(null)
  const [liveNote, setLiveNote] = useState('')
  const [liveDossier, setLiveDossier] = useState(null)
  const [liveDiagnostics, setLiveDiagnostics] = useState(null)
  // MINOR 1 (Rosa, TW-301): fetch failures get an honest error state —
  // never a stuck "Loading…".
  const [liveDossierError, setLiveDossierError] = useState(false)
  const [liveDiagnosticsError, setLiveDiagnosticsError] = useState(false)
  // MAJOR 1 follow-on: a genuinely empty book is not a failure — say so
  // honestly instead of rendering a bare map.
  const [liveEmptyBook, setLiveEmptyBook] = useState(false)
  // TW-303: Leak Map layer — every leak pinned with its dollar figure.
  const [leakOn, setLeakOn] = useState(false)
  const [leakData, setLeakData] = useState(null)
  const leakLayerRef = useRef(null)
  // TW-306: ranked actions + route polyline.
  const [actions, setActions] = useState(null)
  const [actionsError, setActionsError] = useState(false)
  const routeRef = useRef(null)
  const mapRef = useRef(null)
  const mapDivRef = useRef(null)
  const markersRef = useRef({})
  const stormLayerRef = useRef(null)
  const oppLayerRef = useRef(null)
  const permitsLayerRef = useRef(null) // TW-446
  // TW-1778: external feed overlays (weather alerts + road incidents).
  // Per-layer state carries source + fetchedAt so freshness is rendered
  // from evidence, not from the toggle. Shop pins never touch this state.
  const [feedState, setFeedState] = useState(() =>
    Object.fromEntries(
      FEED_LAYERS.map((d) => [
        d.id,
        { enabled: false, loading: false, fetchedAt: null, error: null, source: d.source, events: [], droppedCount: 0, via: null },
      ])
    )
  )
  const feedLayerRefs = useRef({})
  const [feedNow, setFeedNow] = useState(() => Date.now())
  const setFeedEnabled = (layerId, enabled) =>
    setFeedState((prev) => ({ ...prev, [layerId]: { ...prev[layerId], enabled } }))
  const wxLayerRef = useRef(null) // TW-446
  const baseLayersRef = useRef({})
  const isTest = typeof import.meta !== 'undefined' && import.meta.env && import.meta.env.MODE === 'test'

  // TW-309: revenue view of the same live NWS cells — per-cell opportunity
  // plus which sample companies sit inside the swath (surge alerts).
  const opportunities = useMemo(
    () => buildOpportunities(stormFeatures, SAMPLE_COMPANIES),
    [stormFeatures]
  )
  const surgeTotal = useMemo(
    () => opportunities.reduce((n, o) => n + o.affectedCount, 0),
    [opportunities]
  )

  useEffect(() => {
    const t = setTimeout(() => setBootDone(true), 1400)
    return () => clearTimeout(t)
  }, [])

  // TW-301: fetch live pins when signed in. Any failure (no backend on the
  // static Pages deploy, 401, network) falls back to the sample dataset —
  // the map never renders empty. (Not gated on isTest: the fetch is plain
  // axios and is exactly what the live-mode tests exercise.)
  useEffect(() => {
    if (isSampleMode()) return
    let cancelled = false
    tradeviewApi.pins()
      .then((r) => {
        if (cancelled) return
        // Normalize backend kinds (customer|lead) to the map's display kinds
        // (client|prospect); apiKind is kept for dossier/diagnostics calls.
        // Idempotent: already-normalized kinds pass through untouched.
        const pins = (r.data.pins || []).map((p) => ({
          ...p,
          apiKind: p.kind,
          kind: p.kind === 'customer' ? 'client' : p.kind === 'lead' ? 'prospect' : p.kind,
        }))
        setLivePins(pins)
        const n = r.data.unlocated_count || 0
        if (n > 0) setLiveNote(`${n} record${n === 1 ? '' : 's'} ha${n === 1 ? 's' : 've'} no mappable address yet.`)
        // A 200 with zero pins AND zero source records is a genuinely empty
        // book — honest note, not a bare map. (A DB failure is non-200 and
        // falls through to .catch → sample fallback.)
        setLiveEmptyBook(pins.length === 0 && (r.data.records_total || 0) === 0)
      })
      .catch(() => {
        if (!cancelled) setLivePins(null)
      })
    return () => {
      cancelled = true
    }
  }, [])

  // TW-303: fetch the leak scan when the layer is toggled on (signed-in
  // only — the scan runs over the org's real data).
  useEffect(() => {
    setLeakData(null)
    if (!leakOn || isSampleMode()) return
    let cancelled = false
    tradeviewApi.leaks()
      .then((r) => {
        if (!cancelled) setLeakData(r.data)
      })
      .catch(() => {
        if (!cancelled) setLeakData(null)
      })
    return () => {
      cancelled = true
    }
  }, [leakOn])

  // TW-303: leak pins layer — glowing markers with dollar figures.
  useEffect(() => {
    const map = mapRef.current
    if (!map) return
    if (leakLayerRef.current) {
      map.removeLayer(leakLayerRef.current)
      leakLayerRef.current = null
    }
    if (!leakOn || !leakData || !leakData.leaks) return
    // esc() is module-level (TW-446 dedupe)
    const colorFor = (severity) =>
      severity === 'urgent' ? '#FF4D5E' : severity === 'watch' ? '#FFB020' : '#7C5CFF'
    const layer = L.layerGroup()
    leakData.leaks.forEach((p) => {
      const dollars = p.dollars != null ? `$${Math.round(p.dollars).toLocaleString()}` : 'LEAK'
      const icon = L.divIcon({
        className: '',
        html: `<span class="tv-leak-pin tv-pin-enter" style="--leak:${colorFor(p.severity)}"><span>${esc(dollars)}</span></span>`,
        iconSize: [64, 44],
        iconAnchor: [32, 22],
      })
      const marker = L.marker([p.lat, p.lng], { icon, title: p.entity_name, keyboard: true })
      marker.bindPopup(
        `<strong>${esc(p.entity_name)}</strong><br>${esc(p.title)}` +
        (p.dollars != null ? `<br><strong>$${Math.round(p.dollars).toLocaleString()}</strong> at stake` : '') +
        (p.recommended_action ? `<br><small>${esc(p.recommended_action)}</small>` : '')
      )
      marker.addTo(layer)
    })
    layer.addTo(map)
    leakLayerRef.current = layer
    return () => {
      if (leakLayerRef.current) {
        map.removeLayer(leakLayerRef.current)
        leakLayerRef.current = null
      }
      if (routeRef.current) {
        map.removeLayer(routeRef.current)
        routeRef.current = null
      }
    }
  }, [leakOn, leakData])

  // TW-306: fetch the ranked action queue once the leak scan is in.
  // A transport failure is an honest error, never a false all-clear
  // (same honesty class as TW-301 MINOR 1).
  useEffect(() => {
    setActions(null)
    setActionsError(false)
    if (!leakOn || !leakData) return
    let cancelled = false
    tradeviewApi.actions()
      .then((r) => {
        if (!cancelled) setActions(r.data.actions || [])
      })
      .catch(() => {
        if (!cancelled) setActionsError(true)
      })
    return () => {
      cancelled = true
    }
  }, [leakOn, leakData])

  // TW-306: route optimization over the located leaks. The API call is not
  // gated on the map existing (it doesn't in the test env) — only the
  // polyline drawing is.
  const buildRoute = () => {
    if (!leakData || !leakData.leaks) return
    const ids = leakData.leaks.map((l) => l.entity_id).filter(Boolean)
    tradeviewApi.route(ids, null)
      .then((r) => {
        const map = mapRef.current
        if (!map) return
        if (routeRef.current) {
          map.removeLayer(routeRef.current)
          routeRef.current = null
        }
        const order = r.data.order || []
        if (order.length < 2) return
        const byId = {}
        leakData.leaks.forEach((l) => {
          byId[l.entity_id] = l
        })
        const latlngs = order.map((id) => [byId[id].lat, byId[id].lng]).filter((p) => p[0] != null)
        if (latlngs.length < 2) return
        const line = L.polyline(latlngs, {
          color: '#7C5CFF', weight: 3, dashArray: '8 6', opacity: 0.85,
        })
        line.addTo(map)
        routeRef.current = line
        map.fitBounds(line.getBounds(), { padding: [40, 40] })
      })
      .catch(() => {})
  }

  const liveMode = livePins !== null
  const companies = liveMode ? livePins : SAMPLE_COMPANIES

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase()
    return companies.filter(
      (c) =>
        kinds[c.kind] &&
        // Live records without a trade classification stay visible — real
        // data is never hidden by a filter it can't match.
        (trades[c.trade] || (liveMode && !c.trade)) &&
        (!q || c.name.toLowerCase().includes(q) || (c.address || '').toLowerCase().includes(q))
    )
  }, [search, kinds, trades, companies, liveMode])

  const selected = useMemo(
    () => companies.find((c) => c.id === selectedId) || null,
    [selectedId, companies]
  )

  // TW-301: live dossier (facts + leak findings) for the selected pin.
  useEffect(() => {
    setLiveDossier(null)
    setLiveDossierError(false)
    if (!liveMode || !selected) return
    let cancelled = false
    tradeviewApi.dossier(selected.apiKind || selected.kind, selected.id)
      .then((r) => {
        if (!cancelled) setLiveDossier(r.data)
      })
      .catch(() => {
        if (!cancelled) setLiveDossierError(true)
      })
    return () => {
      cancelled = true
    }
  }, [liveMode, selected])

  // TW-301: live diagnostics report, fetched on demand.
  useEffect(() => {
    setLiveDiagnostics(null)
    setLiveDiagnosticsError(false)
    if (!liveMode || !selected || !showReport) return
    let cancelled = false
    tradeviewApi.diagnostics(selected.apiKind || selected.kind, selected.id)
      .then((r) => {
        if (!cancelled) setLiveDiagnostics(r.data)
      })
      .catch(() => {
        if (!cancelled) setLiveDiagnosticsError(true)
      })
    return () => {
      cancelled = true
    }
  }, [liveMode, selected, showReport])

  // Map init (skipped under vitest — no layout engine there).
  useEffect(() => {
    if (isTest || !mapDivRef.current || mapRef.current) return
    const map = L.map(mapDivRef.current, { zoomControl: false }).setView(DENVER, 11)
    L.control.zoom({ position: 'bottomright' }).addTo(map)
    // Dark: Esri World Dark Gray canvas (keyless public ArcGIS Online
    // service — no API key, no account). CARTO's basemaps.cartocdn.com began
    // requiring an API key in Aug 2026 and now stamps "API KEY REQUIRED" on
    // anonymous tiles, so it is out. The Dark Gray Base carries no place
    // names, so the Dark Gray Reference labels layer rides on top to match
    // the old look. NOTE: Esri tile paths are {z}/{y}/{x} (row before
    // column), not the usual {z}/{x}/{y}.
    const darkBase = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}', {
      attribution: 'Tiles &copy; Esri &mdash; Esri, DeLorme, NAVTEQ',
      maxZoom: 19,
      maxNativeZoom: 16,
    })
    const darkLabels = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Reference/MapServer/tile/{z}/{y}/{x}', {
      attribution: 'Tiles &copy; Esri &mdash; Esri, DeLorme, NAVTEQ',
      maxZoom: 19,
      maxNativeZoom: 16,
    })
    const dark = L.layerGroup([darkBase, darkLabels])
    const terrain = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OSM</a>',
      maxZoom: 19,
    })
    dark.addTo(map)
    baseLayersRef.current = { dark, terrain }
    mapRef.current = map
    return () => {
      map.remove()
      mapRef.current = null
    }
  }, [isTest])

  // TW-1778: feed overlay layers — one independent Leaflet layer per
  // external feed. Toggling a layer off removes ONLY that layer's group;
  // shop pins live in markersRef and are never touched here. A failed
  // refresh keeps the last good events on the map but flips the layer's
  // state to error, which the panel renders as STALE (never LIVE).
  const feedEnabledKey = FEED_LAYERS.map((d) => (feedState[d.id]?.enabled ? '1' : '0')).join('')
  useEffect(() => {
    const map = mapRef.current
    if (!map) return
    let cancelled = false
    const loadOne = async (def) => {
      setFeedState((prev) => ({ ...prev, [def.id]: { ...prev[def.id], loading: true } }))
      try {
        const payload = await loadFeedLayer(def, {
          storeFetch: (params) => tradeviewApi.geoEvents(params),
          weatherFetch: () => safeFetch(() => fetchAlerts({ lat: DENVER[0], lon: DENVER[1] })),
        })
        if (cancelled) return
        if (feedLayerRefs.current[def.id]) {
          map.removeLayer(feedLayerRefs.current[def.id])
          feedLayerRefs.current[def.id] = null
        }
        const layer = L.layerGroup()
        payload.events.forEach((ev) => {
          const popup =
            `<strong>${esc(ev.title)}</strong> — external feed event<br>` +
            (ev.detail ? `${esc(ev.detail)}<br>` : '') +
            (ev.severity ? `Severity: ${esc(ev.severity)}<br>` : '') +
            `<small>Source: ${esc(ev.source?.name || payload.source.name)} · as of ${esc(payload.fetchedAt ? new Date(payload.fetchedAt).toLocaleString() : 'unknown time')}${payload.via === 'fallback-direct-nws' ? ' · via direct NWS fallback (TW-446), not the feed store' : ''}<br>Not a shop record — overlay data only.</small>`
          if (ev.geometry) {
            L.geoJSON(ev.geometry, {
              style: { color: def.color, weight: 2, dashArray: '5 4', fillOpacity: 0.1 },
            }).bindPopup(popup).addTo(layer)
          }
          if (ev.lat !== null && ev.lon !== null) {
            const icon = L.divIcon({
              className: '',
              html: `<span class="tv-overlay-pin ${def.pinClass}" style="--pin:${def.color}"><span>${esc(def.glyph)}</span></span>`,
              iconSize: [28, 28],
              iconAnchor: [14, 14],
            })
            L.marker([ev.lat, ev.lon], { icon, title: ev.title, keyboard: true }).bindPopup(popup).addTo(layer)
          }
        })
        layer.addTo(map)
        feedLayerRefs.current[def.id] = layer
        setFeedState((prev) => ({
          ...prev,
          [def.id]: {
            ...prev[def.id],
            loading: false,
            fetchedAt: payload.fetchedAt,
            error: null,
            source: payload.source,
            events: payload.events,
            droppedCount: payload.droppedCount || 0,
            via: payload.via || 'store',
          },
        }))
      } catch {
        if (cancelled) return
        // Dead feed: keep any last-good layer on the map, but the state
        // now carries the error, so the panel reads STALE / UNAVAILABLE.
        setFeedState((prev) => ({
          ...prev,
          [def.id]: { ...prev[def.id], loading: false, error: 'Feed unreachable' },
        }))
      }
    }
    const stopRefetch = []
    FEED_LAYERS.forEach((def) => {
      if (feedState[def.id]?.enabled) {
        loadOne(def)
        // N3: refetch on the layer's TTL cadence while it stays enabled.
        stopRefetch.push(startFeedRefetchLoop(def, () => { if (!cancelled) loadOne(def) }))
      } else if (feedLayerRefs.current[def.id]) {
        map.removeLayer(feedLayerRefs.current[def.id])
        feedLayerRefs.current[def.id] = null
      }
    })
    // Re-evaluate freshness on a tick so a layer whose data ages past its
    // TTL flips to STALE on screen without waiting for a toggle.
    const tick = setInterval(() => setFeedNow(Date.now()), 30000)
    return () => {
      cancelled = true
      clearInterval(tick)
      stopRefetch.forEach((stop) => stop())
    }
    // feedState is read for the enabled flags only; loadOne writes state
    // and must not retrigger this effect.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [feedEnabledKey])

  // Basemap toggle.
  useEffect(() => {
    const map = mapRef.current
    if (!map) return
    const { dark, terrain } = baseLayersRef.current
    if (basemap === 'dark') {
      if (map.hasLayer(terrain)) map.removeLayer(terrain)
      if (!map.hasLayer(dark)) dark.addTo(map)
    } else {
      if (map.hasLayer(dark)) map.removeLayer(dark)
      if (!map.hasLayer(terrain)) terrain.addTo(map)
    }
  }, [basemap])

  // Pins.
  useEffect(() => {
    const map = mapRef.current
    if (!map) return
    Object.values(markersRef.current).forEach((m) => m.remove())
    markersRef.current = {}
    filtered.forEach((c) => {
      const color = c.kind === 'client' ? '#F0B35D' : '#7C5CFF'
      const shape = c.kind === 'client' ? 'tv-pin-client' : 'tv-pin-prospect'
      const glyph = c.kind === 'client' ? '◆' : '◈'
      const icon = L.divIcon({
        className: '',
        html: `<span class="tv-pin tv-pin-enter ${shape}" style="--pin:${color}"><span>${glyph}</span></span>`,
        iconSize: [32, 32],
        iconAnchor: [16, 16],
      })
      const marker = L.marker([c.lat, c.lng], { icon, title: c.name, keyboard: true })
      marker.on('click', () => {
        setSelectedId(c.id)
        setShowReport(false)
        map.flyTo([c.lat, c.lng], 13, { duration: 1.1 })
      })
      marker.addTo(map)
      markersRef.current[c.id] = marker
    })
  }, [filtered])

  // Storm layers — live NWS alerts (keyless, CORS-enabled).
  // One fetch feeds both views: the risk layer (stormOn) and the revenue
  // opportunity layer (oppOn, TW-309). Layers render independently.
  useEffect(() => {
    const map = mapRef.current
    if (!map) return
    const clearLayer = (ref) => {
      if (ref.current) {
        map.removeLayer(ref.current)
        ref.current = null
      }
    }
    if (!stormOn && !oppOn) {
      clearLayer(stormLayerRef)
      clearLayer(oppLayerRef)
      setStormNote('')
      setStormFeatures([])
      return
    }
    let cancelled = false
    setStormNote('Loading NWS alerts…')
    // TW-446: alerts now flow through the shared overlay module (timeout,
    // caching, normalized shape) instead of a bare fetch.
    safeFetch(() => fetchAlerts({ lat: DENVER[0], lon: DENVER[1] }))
      .then((result) => {
        if (cancelled) return
        if (!result.ok) throw new Error(result.error)
        const { alerts, fetchedAt } = result.data
        // Normalize back to GeoJSON feature shape for the Leaflet layers and
        // buildOpportunities below (they read f.properties / f.geometry).
        const features = alerts
          .filter((a) => a.geometry)
          .map((a) => ({
            type: 'Feature',
            id: a.id,
            geometry: a.geometry,
            properties: {
              event: a.event,
              severity: a.severity,
              headline: a.headline,
              onset: a.onset,
              expires: a.expires,
            },
          }))
        setStormFeatures(features)
        clearLayer(stormLayerRef)
        clearLayer(oppLayerRef)
        // esc() is module-level (TW-446 dedupe)
        if (stormOn) {
          const layer = L.geoJSON(features, {
            style: (f) => ({
              color: stormColor(f.properties?.event),
              weight: 2,
              dashArray: '6 4',
              fillOpacity: 0.12,
            }),
            pointToLayer: (f, latlng) =>
              L.circleMarker(latlng, {
                radius: 8,
                color: stormColor(f.properties?.event),
                fillOpacity: 0.3,
              }),
            onEachFeature: (f, l) => {
              const p = f.properties || {}
              l.bindPopup(
                `<strong>${esc(p.event)}</strong><br>${esc(p.headline)}<br>` +
                `<small>Onset: ${esc(p.onset)} · Expires: ${esc(p.expires)}</small>`
              )
            },
          })
          layer.addTo(map)
          stormLayerRef.current = layer
        }
        if (oppOn) {
          // TW-309: revenue rendering — gold cells, opportunity popups.
          const opps = buildOpportunities(features, SAMPLE_COMPANIES)
          const byFeature = new Map(features.map((f, i) => [f, opps[i]]))
          const layer = L.geoJSON(features, {
            style: () => ({
              color: OPP_COLOR,
              weight: 2.5,
              fillColor: OPP_COLOR,
              fillOpacity: 0.14,
            }),
            pointToLayer: (f, latlng) =>
              L.circleMarker(latlng, { radius: 10, color: OPP_COLOR, fillOpacity: 0.35 }),
            onEachFeature: (f, l) => {
              const opp = byFeature.get(f)
              const o = opp ? opp.opportunity : null
              l.bindPopup(
                `<strong>💰 ${esc(f.properties?.event)} — job opportunity</strong><br>` +
                (o ? `${esc(o.label)} · ${esc(o.trades.join(', '))}<br>` : '') +
                (o ? `<strong>Illustrative ticket: ${esc(o.ticketRange)}</strong><br>` : '') +
                (opp && opp.affectedCount > 0
                  ? `<small>Surge: ${opp.affectedCount} sample ${opp.affectedCount === 1 ? 'company' : 'companies'} in swath — ${esc(opp.affectedNames.join(', '))}</small><br>`
                  : `<small>No sample companies in this swath.</small><br>`) +
                `<small>${esc(OPPORTUNITY_ESTIMATE_NOTE)}</small>`
              )
            },
          })
          layer.addTo(map)
          oppLayerRef.current = layer
        }
        const inSwath = buildOpportunities(features, SAMPLE_COMPANIES).reduce(
          (n, o) => n + o.affectedCount,
          0
        )
        setStormNote(
          features.length > 0
            ? `${features.length} active alert${features.length === 1 ? '' : 's'}${
                oppOn ? ` · ${inSwath} sample ${inSwath === 1 ? 'company' : 'companies'} in swath` : ''
              } · live from NWS api.weather.gov · as of ${new Date(fetchedAt).toLocaleTimeString()}`
            : `No active storm alerts right now · live from NWS api.weather.gov · as of ${new Date(fetchedAt).toLocaleTimeString()}`
        )
      })
      .catch(() => {
        if (!cancelled) setStormNote("Couldn't reach NWS — check connection and try again.")
      })
    return () => {
      cancelled = true
    }
  }, [stormOn, oppOn])

  // TW-446: building-permit pins — live Denver open data (ArcGIS Hub).
  // Amber = residential, safety-orange = commercial. Popup carries source
  // attribution + "as of" timestamp. Labeled fallback on fetch failure.
  useEffect(() => {
    const map = mapRef.current
    if (!map) return
    if (permitsLayerRef.current) {
      map.removeLayer(permitsLayerRef.current)
      permitsLayerRef.current = null
    }
    if (!permitsOn) {
      setPermitsNote('')
      return
    }
    let cancelled = false
    setPermitsNote('Loading Denver permits…')
    // esc() is module-level (TW-446 dedupe)
    safeFetch(() => fetchRecentPermits({ days: 30, limit: 150 }))
      .then((result) => {
        if (cancelled) return
        if (!result.ok) throw new Error(result.error)
        const { permits, fetchedAt, source } = result.data
        const layer = L.layerGroup()
        permits.forEach((p) => {
          const color = PERMIT_COLORS[p.kind] || PERMIT_COLORS.residential
          const marker = L.circleMarker([p.lat, p.lon], {
            radius: 6,
            color,
            weight: 2,
            fillColor: color,
            fillOpacity: 0.55,
          })
          const issued = p.issuedAt ? new Date(p.issuedAt).toLocaleDateString() : 'unknown date'
          const valuation = p.valuationUsd != null ? `$${p.valuationUsd.toLocaleString()}` : 'not listed'
          marker.bindPopup(
            `<strong>${esc(p.permitNum)}</strong> · ${esc(p.kind)}<br>` +
            `${esc(p.address)}<br>` +
            `${esc(p.permitClass)} · ${esc(valuation)} · issued ${esc(issued)}<br>` +
            (p.contractor ? `${esc(p.contractor)}<br>` : '') +
            `<small>Source: ${esc(source.name)} · as of ${esc(new Date(fetchedAt).toLocaleString())}</small>`
          )
          marker.addTo(layer)
        })
        layer.addTo(map)
        permitsLayerRef.current = layer
        setPermitsNote(
          `${permits.length} permits (30 days) · live from ${source.name} · as of ${new Date(fetchedAt).toLocaleTimeString()}`
        )
      })
      .catch(() => {
        if (!cancelled)
          setPermitsNote('Permits unavailable — Denver open data unreachable. Showing map without permit pins.')
      })
    return () => {
      cancelled = true
    }
  }, [permitsOn])

  // TW-446: current conditions — live NWS observation for Denver.
  // Readout lives in the HUD; a sky-blue station marker anchors the map.
  useEffect(() => {
    const map = mapRef.current
    if (!map) return
    if (wxLayerRef.current) {
      map.removeLayer(wxLayerRef.current)
      wxLayerRef.current = null
    }
    if (!wxOn) {
      setWxNote('')
      return
    }
    let cancelled = false
    setWxNote('Loading current conditions…')
    // esc() is module-level (TW-446 dedupe)
    safeFetch(() => fetchCurrentConditions({ lat: DENVER[0], lon: DENVER[1] }))
      .then((result) => {
        if (cancelled) return
        if (!result.ok) throw new Error(result.error)
        const { tempF, humidityPct, windMph, condition, observedAt, stationId, fetchedAt, source } = result.data
        const layer = L.layerGroup()
        const marker = L.circleMarker(DENVER, {
          radius: 9,
          color: '#38BDF8',
          weight: 2,
          fillColor: '#38BDF8',
          fillOpacity: 0.4,
        })
        const bits = [
          tempF != null ? `${tempF}°F` : 'temp n/a',
          condition || 'no description',
          humidityPct != null ? `${humidityPct}% humidity` : null,
          windMph != null ? `${windMph} mph wind` : null,
        ].filter(Boolean)
        marker.bindPopup(
          `<strong>Current conditions — Denver</strong><br>` +
          `${esc(bits.join(' · '))}<br>` +
          `<small>Station ${esc(stationId)} · observed ${esc(observedAt ? new Date(observedAt).toLocaleString() : 'n/a')}<br>` +
          `Source: ${esc(source.name)} · as of ${esc(new Date(fetchedAt).toLocaleString())}</small>`
        )
        marker.addTo(layer)
        layer.addTo(map)
        wxLayerRef.current = layer
        setWxNote(
          `${bits.join(' · ')} · live from ${source.name} · as of ${new Date(fetchedAt).toLocaleTimeString()}`
        )
      })
      .catch(() => {
        if (!cancelled)
          setWxNote('Conditions unavailable — NWS unreachable. Showing map without weather readout.')
      })
    return () => {
      cancelled = true
    }
  }, [wxOn])

  const toggleKind = (k) => setKinds((p) => ({ ...p, [k]: !p[k] }))
  const toggleTrade = (t) => setTrades((p) => ({ ...p, [t]: !p[t] }))

  return (
    <div className="tv-root -mx-5 xl:-mx-7 -my-6">
      <a href="#tv-map" className="tv-skip">Skip to trade map</a>
      {!bootDone && (
        <div className="tv-boot" aria-hidden="true">
          <div className="tv-boot-inner">
            <div className="tv-boot-mark">TWISTOR</div>
            <div className="tv-boot-title">TRADE VIEW</div>
            <div className="tv-boot-bar"><span /></div>
            <div className="tv-boot-sub">INITIALIZING TRADE MAP</div>
          </div>
        </div>
      )}

      <div className="tv-topbar">
        <div className="tv-brand">
          <h1>
            TRADE <span className="tv-glow">VIEW</span>
            <span className="tv-badges">
              <span className="tv-badge tv-badge-internal">Internal</span>
              {liveMode ? (
                <span className="tv-badge">Live data</span>
              ) : (
                <span className="tv-badge tv-badge-sample">Sample data</span>
              )}
            </span>
          </h1>
          <p className="tv-sub">
            <span className="tv-counts" id="tv-counts">
              {filtered.length} companies · {filtered.filter((c) => c.kind === 'prospect').length} prospects ·{' '}
              {filtered.filter((c) => c.kind === 'client').length} clients
            </span>
            {liveNote && <span className="tv-note" style={{ display: 'block' }}>{liveNote}</span>}
            {liveMode && liveEmptyBook && (
              <span className="tv-note" style={{ display: 'block' }}>
                Your book is empty — connect customers or leads and they'll appear on the map.
              </span>
            )}
          </p>
        </div>
        <div className="tv-basemap" role="group" aria-label="Basemap style">
          <button type="button" aria-pressed={basemap === 'dark'} onClick={() => setBasemap('dark')}>
            Dark
          </button>
          <button type="button" aria-pressed={basemap === 'terrain'} onClick={() => setBasemap('terrain')}>
            Terrain
          </button>
        </div>
      </div>

      <div className="tv-stage">
        <div
          id="tv-map"
          ref={mapDivRef}
          className="tv-map"
          role="application"
          aria-label="Twistor Trade View trade map"
          tabIndex={0}
        />
        <div className="tv-vignette" aria-hidden="true" />

        {leakOn && leakData && (
          <div className="tv-leak-banner" role="status">
            <strong>{leakData.headline}</strong>
            <small>Money walking out the door</small>
          </div>
        )}

        <aside className="tv-hud" aria-label="Map controls">
          <h2 className="tv-hud-title">Command HUD</h2>
          <label htmlFor="tv-search" className="tv-note" style={{ fontWeight: 700, letterSpacing: '0.18em' }}>
            Search
          </label>
          <input
            id="tv-search"
            type="search"
            placeholder="Company or address…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          <fieldset>
            <legend>Kind</legend>
            {KIND_FILTERS.map((k) => (
              <label key={k} className="tv-check">
                <input type="checkbox" checked={kinds[k]} onChange={() => toggleKind(k)} />
                {k === 'prospect' ? 'Prospects' : 'Clients'}
              </label>
            ))}
          </fieldset>
          <fieldset>
            <legend>Trade</legend>
            {TRADE_FILTERS.map((t) => (
              <label key={t} className="tv-check">
                <input type="checkbox" checked={trades[t]} onChange={() => toggleTrade(t)} />
                {t}
              </label>
            ))}
          </fieldset>
          <fieldset>
            <legend>Insight layers</legend>
            <label className="tv-check">
              <input type="checkbox" checked={stormOn} onChange={(e) => setStormOn(e.target.checked)} />
              NWS storm alerts (live)
            </label>
            <label className="tv-check">
              <input type="checkbox" checked={oppOn} onChange={(e) => setOppOn(e.target.checked)} />
              Storm opportunity (revenue)
            </label>
            {/* TW-446: live public-data overlays */}
            <label className="tv-check" title="Live Denver building permits — residential (amber) and commercial (safety-orange) pins, last 30 days">
              <input type="checkbox" checked={permitsOn} onChange={(e) => setPermitsOn(e.target.checked)} />
              Building permits (live)
            </label>
            <label className="tv-check" title="Live NWS current conditions for Denver">
              <input type="checkbox" checked={wxOn} onChange={(e) => setWxOn(e.target.checked)} />
              Current conditions (live)
            </label>
            <label
              className="tv-check"
              title={liveMode ? 'Every leak finding pinned with its dollar figure' : 'Sign in to scan your real data for leaks'}
            >
              <input
                type="checkbox"
                checked={leakOn}
                disabled={!liveMode}
                onChange={(e) => setLeakOn(e.target.checked)}
              />
              Leak Map — money on the table{liveMode ? ' (live)' : ''}
            </label>
            <label className="tv-check" title="Not assessed in sample data">
              <input type="checkbox" disabled />
              Ghost-web presence
            </label>
            <label className="tv-check" title="Not assessed in sample data">
              <input type="checkbox" disabled />
              Competitor ad pressure
            </label>
            <label className="tv-check" title="Not assessed in sample data">
              <input type="checkbox" disabled />
              Digital maturity grade
            </label>
            {stormNote && <p className="tv-note">{stormNote}</p>}
            {permitsNote && <p className="tv-note">{permitsNote}</p>}
            {wxNote && <p className="tv-note">{wxNote}</p>}
            {oppOn && stormFeatures.length > 0 && (
              <div className="tv-opp-banner" role="status">
                <strong>Surge alert:</strong> {surgeTotal} sample{' '}
                {surgeTotal === 1 ? 'company' : 'companies'} in active storm swaths.
                {opportunities
                  .filter((o) => o.affectedCount > 0)
                  .map((o) => (
                    <span key={o.id}>
                      {' '}{o.event}: {o.affectedCount} ({o.opportunity.ticketRange}).
                    </span>
                  ))}
              </div>
            )}
            {oppOn && <p className="tv-opp-legend">{OPPORTUNITY_ESTIMATE_NOTE}</p>}
            {leakOn && liveMode && <LeakExecutiveSummary data={leakData} />}
            {leakOn && liveMode && <ActionQueue actions={actions} error={actionsError} />}
            {leakOn && liveMode && leakData && leakData.leaks && leakData.leaks.length > 1 && (
              <button type="button" className="tv-btn" onClick={buildRoute} style={{ marginTop: '0.6rem' }}>
                Optimize route
              </button>
            )}
          </fieldset>
          <FeedOverlayPanel feedState={feedState} onToggle={setFeedEnabled} now={feedNow} />
          <p className="tv-note">
            Map pins: ◈ prospect · ◆ client.{' '}
            {liveMode ? 'Live records from your connected data.' : 'Sample records — not real businesses.'}
          </p>
        </aside>

        <section className="tv-dossier" aria-label="Company dossier" aria-live="polite">
          {!selected && (
            <div className="tv-dossier-empty">
              <span style={{ fontSize: '1.7rem', display: 'block', marginBottom: '0.7rem' }}>◈</span>
              Select a pin to open the dossier.
            </div>
          )}
          {selected && (
            <article key={selected.id}>
              <div style={{ display: 'flex', gap: '0.9rem', alignItems: 'flex-start' }}>
                <PinIcon company={selected} />
                <div>
                  <h2 className="tv-detail-title">{selected.name}</h2>
                  <p className="tv-detail-sub">
                    <span className="tv-kind">{selected.kind}</span> · {selected.trade}
                  </p>
                  <p className="tv-detail-sub">{selected.address}</p>
                </div>
              </div>
              <h3>Facts</h3>
              {liveMode ? (
                <LiveDossier dossier={liveDossier} error={liveDossierError} />
              ) : (
                <>
                  <dl className="tv-facts">
                    <dt>Phone</dt><dd>{selected.phone}</dd>
                    <dt>Owner</dt><dd>{selected.owner}</dd>
                    <dt>Email</dt><dd>{selected.email}</dd>
                  </dl>
                  <h3>Pitch notes</h3>
                  <p className="tv-detail-sub">{selected.pitch}</p>
                  <p className="tv-detail-sub">{selected.marketing}</p>
                  <h3>Public records</h3>
                  <PublicRecords records={selected.publicRecords} />
                </>
              )}
              <h3>Insights</h3>
              <InsightPanels />
              {!liveMode && (
                <p className="tv-provenance">Provenance: {selected.provenance}</p>
              )}
              <div style={{ marginTop: '1rem', display: 'flex', gap: '0.6rem', flexWrap: 'wrap' }}>
                <button
                  type="button"
                  className="tv-btn"
                  onClick={() => setShowReport((v) => !v)}
                  aria-expanded={showReport}
                >
                  {showReport ? 'Hide diagnostics' : 'Run diagnostics'}
                </button>
              </div>
              {showReport && liveMode && (
                <LiveDiagnosticsReport data={liveDiagnostics} error={liveDiagnosticsError} onClose={() => setShowReport(false)} />
              )}
              {showReport && !liveMode && (
                <DiagnosticsReport company={selected} onClose={() => setShowReport(false)} />
              )}
              <SqlSandbox rows={companies} datasetLabel={liveMode ? 'live dataset' : 'sample dataset'} />
            </article>
          )}
        </section>
      </div>
    </div>
  )
}
