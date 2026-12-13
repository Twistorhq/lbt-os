// Prepared by Twistor Holdings LLC.
//
// Shop God's-eye map: the hero surface of Twistor Trades. KPI strip on
// top, money-at-risk chart, then the map with job, route, tech, lead,
// money-at-risk, storm and market layers, then the saved-job math.
//
// Data: GET /api/v1/shop-map (the shop's own records, org-scoped).
// Storm: NWS alerts through the TW-1778 store, falling back to the
// direct keyless NWS module. Market: live Denver permits (TW-446).
// Records with no stored location are counted, never placed. Signed-out
// visitors see the labeled sample workspace (sampleMode).

import { useEffect, useMemo, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer } from 'recharts'
import { shopMapApi, tradeviewApi } from '../lib/api'
import { fetchAlerts, fetchRecentPermits, safeFetch } from '../overlays/index.js'
import { FEED_LAYERS, WEATHER_ALERTS_LAYER } from '../overlays/geoEvents.js'
import { loadFeedLayer } from './TradeView.jsx'
import {
  MAP_LAYERS,
  emptyState,
  formatUsd,
  kpiTiles,
  riskByReason,
  savedJobLine,
  unlocatedNote,
} from './shopmap/shopMapModel'

const DENVER = [39.7392, -104.9903]
const isTest = typeof import.meta !== 'undefined' && import.meta.env && import.meta.env.MODE === 'test'

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
}[c]))

function dot(color, size = 12) {
  return L.divIcon({
    className: '',
    html: `<span style="display:block;width:${size}px;height:${size}px;border-radius:50%;background:${color};border:2px solid #0b0f14"></span>`,
    iconSize: [size, size],
  })
}

export function KpiStrip({ payload }) {
  return (
    <div className="grid grid-cols-2 gap-3 md:grid-cols-5" data-testid="shop-map-kpis">
      {kpiTiles(payload).map((t) => (
        <div key={t.id} className="card-surface p-4">
          <div className="text-xs font-semibold uppercase tracking-wide text-slate-500">{t.label}</div>
          <div className={`mt-1 text-2xl font-bold ${t.tone === 'risk' ? 'text-red-600' : 'text-slate-900'}`}>{t.value}</div>
          <div className="mt-1 text-xs text-slate-500">{t.note}</div>
        </div>
      ))}
    </div>
  )
}

export function SavedJob({ savedJob }) {
  const line = savedJobLine(savedJob)
  return (
    <section className="card-surface p-5" data-testid="shop-map-saved-job">
      <h2 className="text-lg font-semibold text-slate-900">{line.headline}</h2>
      {line.detail && <p className="mt-1 text-sm text-slate-600">{line.detail}</p>}
    </section>
  )
}

export default function ShopMap() {
  const { data: payload, isLoading, error } = useQuery({
    queryKey: ['shop-map'],
    queryFn: () => shopMapApi.get().then((r) => r.data),
  })
  const [on, setOn] = useState(() => Object.fromEntries(MAP_LAYERS.map((l) => [l.id, l.defaultOn])))
  const [storm, setStorm] = useState({ status: 'idle', count: 0, fetchedAt: null, error: null, events: [] })
  const [market, setMarket] = useState({ status: 'idle', permits: [], fetchedAt: null, error: null })
  const mapDivRef = useRef(null)
  const mapRef = useRef(null)
  const groupsRef = useRef({})

  // Map init (skipped under vitest: no layout engine there).
  useEffect(() => {
    if (isTest || !mapDivRef.current || mapRef.current) return
    const map = L.map(mapDivRef.current, { zoomControl: false }).setView(DENVER, 11)
    L.control.zoom({ position: 'bottomright' }).addTo(map)
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
      maxZoom: 19,
    }).addTo(map)
    mapRef.current = map
    return () => { map.remove(); mapRef.current = null }
  }, [])

  // Storm alerts: store first, direct NWS fallback (same loader as Trade View).
  useEffect(() => {
    if (!on.storm || storm.status !== 'idle') return
    const def = FEED_LAYERS.find((d) => d.id === WEATHER_ALERTS_LAYER)
    setStorm((s) => ({ ...s, status: 'loading' }))
    loadFeedLayer(def, {
      storeFetch: (params) => tradeviewApi.geoEvents(params),
      weatherFetch: () => safeFetch(() => fetchAlerts({ lat: DENVER[0], lon: DENVER[1] })),
    })
      .then((p) => setStorm({ status: 'ok', count: p.events.length, fetchedAt: p.fetchedAt, error: null, events: p.events, dropped: p.droppedCount || 0 }))
      .catch((e) => setStorm({ status: 'error', count: 0, fetchedAt: null, error: String(e?.message || e), events: [] }))
  }, [on.storm, storm.status])

  // Market: live Denver permits, only when the layer is turned on.
  useEffect(() => {
    if (!on.market || market.status !== 'idle') return
    setMarket((m) => ({ ...m, status: 'loading' }))
    fetchRecentPermits({ days: 30, limit: 300 })
      .then((r) => setMarket({ status: 'ok', permits: r.permits || [], fetchedAt: r.fetchedAt, error: null }))
      .catch((e) => setMarket({ status: 'error', permits: [], fetchedAt: null, error: String(e?.message || e) }))
  }, [on.market, market.status])

  // Draw layers whenever data or toggles change.
  useEffect(() => {
    const map = mapRef.current
    if (!map) return
    Object.values(groupsRef.current).forEach((g) => g.remove())
    groupsRef.current = {}
    const layers = payload?.layers || {}
    const bounds = []
    const add = (id, group) => { if (on[id]) { group.addTo(map); groupsRef.current[id] = group } }

    const jobs = L.layerGroup()
    for (const f of layers.jobs?.features || []) {
      bounds.push([f.lat, f.lon])
      L.marker([f.lat, f.lon], { icon: dot('#F0B35D') })
        .bindPopup(`<b>${esc(f.customer_name || 'Job')}</b><br>${esc(f.job_type || '')} · ${esc(f.status)}${f.scheduled_at ? `<br>${esc(new Date(f.scheduled_at).toLocaleString())}` : ''}`)
        .addTo(jobs)
    }
    add('jobs', jobs)

    const routes = L.layerGroup()
    for (const r of layers.routes?.features || []) {
      L.polyline(r.stops.map((s) => [s.lat, s.lon]), { color: '#7C5CFF', weight: 3, dashArray: '6 6' })
        .bindPopup(`<b>${esc(r.technician_name || 'Tech')}</b><br>${r.stops.length} stops · ${r.straight_line_km} km straight-line<br><small>${esc(layers.routes.basis)}</small>`)
        .addTo(routes)
    }
    add('routes', routes)

    const techs = L.layerGroup()
    for (const t of layers.techs?.features || []) {
      L.marker([t.lat, t.lon], { icon: dot('#34D399', 16) })
        .bindPopup(`<b>${esc(t.name || 'Tech')}</b><br><small>${esc(layers.techs.basis)}</small>`)
        .addTo(techs)
    }
    add('techs', techs)

    const leads = L.layerGroup()
    for (const f of layers.leads?.features || []) {
      bounds.push([f.lat, f.lon])
      L.marker([f.lat, f.lon], { icon: dot('#60A5FA', 10) })
        .bindPopup(`<b>${esc(f.name)}</b><br>${esc(f.status)}${f.estimated_value ? ` · ${esc(formatUsd(f.estimated_value))}` : ''}`)
        .addTo(leads)
    }
    add('leads', leads)

    const risk = L.layerGroup()
    for (const f of layers.money_at_risk?.features || []) {
      bounds.push([f.lat, f.lon])
      const v = Number(f.estimated_value) || 0
      L.circleMarker([f.lat, f.lon], { radius: v ? Math.min(28, 8 + Math.sqrt(v) / 6) : 8, color: '#FF4D5E', fillOpacity: 0.35 })
        .bindPopup(`<b>${esc(f.name)}</b><br>${v ? esc(formatUsd(v)) : 'No value set'} at risk<br>${f.reason === 'follow_up_overdue' ? `Follow-up ${f.days_overdue} days overdue` : `Proposal quiet ${f.days_quiet} days`}`)
        .addTo(risk)
    }
    add('money_at_risk', risk)

    const stormGroup = L.layerGroup()
    for (const e of storm.events || []) {
      if (e.geometry) L.geoJSON(e.geometry, { style: { color: '#6FD3FF', weight: 1, fillOpacity: 0.15 } }).bindPopup(esc(e.title)).addTo(stormGroup)
      else if (e.lat !== null && e.lon !== null) L.marker([e.lat, e.lon], { icon: dot('#6FD3FF') }).bindPopup(esc(e.title)).addTo(stormGroup)
    }
    add('storm', stormGroup)

    const marketGroup = L.layerGroup()
    for (const p of market.permits || []) {
      if (!Number.isFinite(p.lat) || !Number.isFinite(p.lon)) continue
      L.circleMarker([p.lat, p.lon], { radius: 4, color: '#F97316', fillOpacity: 0.6 }).bindPopup(esc(p.description || p.id)).addTo(marketGroup)
    }
    add('market', marketGroup)

    if (bounds.length) map.fitBounds(bounds, { padding: [40, 40], maxZoom: 13 })
  }, [payload, on, storm.events, market.permits])

  const chart = useMemo(() => riskByReason(payload), [payload])
  const empty = emptyState(payload)
  const unlocated = unlocatedNote(payload)

  return (
    <div className="space-y-5">
      <header>
        <h1 className="page-title">Your shop, from above</h1>
        <p className="page-copy">Jobs, routes, techs, leads, storms and the money at risk, in one view.</p>
      </header>

      {error && <div role="alert" className="rounded-xl bg-red-50 p-4 text-sm text-red-800">The map data did not load. Try again in a moment.</div>}
      {isLoading && <p className="text-sm text-slate-500">Loading your map.</p>}

      <KpiStrip payload={payload} />

      <section className="card-surface p-4" aria-label="Money at risk by reason">
        <h2 className="mb-2 text-sm font-semibold text-slate-700">Money at risk by reason</h2>
        <div style={{ height: 160 }}>
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={chart} layout="vertical" margin={{ left: 24 }}>
              <XAxis type="number" tickFormatter={(v) => formatUsd(v)} />
              <YAxis type="category" dataKey="reason" width={140} />
              <Tooltip formatter={(v) => formatUsd(v)} />
              <Bar dataKey="value" fill="#FF4D5E" radius={[0, 6, 6, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </section>

      <section className="card-surface overflow-hidden" aria-label="Shop map">
        <div className="flex flex-wrap gap-2 border-b border-slate-200 p-3" role="group" aria-label="Map layers">
          {MAP_LAYERS.map((l) => (
            <button
              key={l.id}
              type="button"
              aria-pressed={on[l.id]}
              onClick={() => setOn((s) => ({ ...s, [l.id]: !s[l.id] }))}
              className={`rounded-full border px-3 py-1 text-xs font-semibold ${on[l.id] ? 'border-slate-900 bg-slate-900 text-white' : 'border-slate-300 text-slate-600'}`}
            >
              <span aria-hidden="true" style={{ color: l.color }}>● </span>{l.label}
            </button>
          ))}
        </div>
        <div ref={mapDivRef} data-testid="shop-map-canvas" className="h-[60vh] min-h-[360px] w-full md:h-[560px]" />
        <div className="space-y-1 p-3 text-xs text-slate-500">
          {empty && <p data-testid="shop-map-empty">{empty}</p>}
          {unlocated && <p data-testid="shop-map-unlocated">{unlocated}</p>}
          {on.storm && (
            <p data-testid="shop-map-storm-status">
              Storm alerts: {storm.status === 'ok'
                ? `${storm.count} on the map${storm.dropped ? `, ${storm.dropped} without an area` : ''}, from the National Weather Service${storm.fetchedAt ? `, as of ${new Date(storm.fetchedAt).toLocaleTimeString()}` : ''}.`
                : storm.status === 'error' ? 'unavailable right now.' : 'loading.'}
            </p>
          )}
          {on.market && (
            <p>Market: {market.status === 'ok' ? `${market.permits.length} Denver permits from the last 30 days (City of Denver open data).` : market.status === 'error' ? 'unavailable right now.' : 'loading.'}</p>
          )}
        </div>
      </section>

      <SavedJob savedJob={payload?.saved_job} />
    </div>
  )
}
