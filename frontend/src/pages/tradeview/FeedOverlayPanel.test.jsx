// Prepared by Twistor Holdings LLC.
// TW-1778 proof tests for the feed overlay panel + TradeView wiring:
// (a) both layers render with sources in the legend,
// (b) toggling a feed off is an independent, per-layer action,
// (c) a killed feed reads STALE in the UI — never LIVE.
import { render, screen, fireEvent } from '@testing-library/react'
import FeedOverlayPanel from './FeedOverlayPanel.jsx'
import TradeView, { loadFeedLayer } from '../TradeView.jsx'
import { FEED_LAYERS } from '../../overlays/geoEvents.js'

const NOW = new Date('2026-12-08T12:00:00Z').getTime()
const FRESH = new Date(NOW - 60 * 1000).toISOString()
const OLD = new Date(NOW - 30 * 60 * 1000).toISOString()

const state = (overrides = {}) => ({
  weather_alerts: { enabled: true, fetchedAt: FRESH, error: null, source: { name: 'National Weather Service' }, events: [{}, {}], ...overrides.weather_alerts },
  road_incidents: { enabled: true, fetchedAt: FRESH, error: null, source: { name: 'Trades feed store (road incidents)' }, events: [{}], ...overrides.road_incidents },
})

describe('FeedOverlayPanel', () => {
  test('(a) renders both layers live with a legend naming each layer and its source', () => {
    render(<FeedOverlayPanel feedState={state()} onToggle={() => {}} now={NOW} />)
    expect(screen.getByLabelText('Weather alerts overlay')).toBeChecked()
    expect(screen.getByLabelText('Road & traffic incidents overlay')).toBeChecked()
    expect(screen.getAllByText('LIVE')).toHaveLength(2)
    // Legend names each layer AND its source, and separates overlay
    // events from shop records.
    expect(screen.getByText(/Weather alerts · source: National Weather Service/)).toBeInTheDocument()
    expect(screen.getByText(/Road & traffic incidents · source: Trades feed store/)).toBeInTheDocument()
    expect(screen.getByText(/Shop records \(prospects \/ clients\)/)).toBeInTheDocument()
    expect(screen.getByText(/external events, not shop records/i)).toBeInTheDocument()
    // Status lines carry the refresh time.
    expect(screen.getAllByText(/LIVE · source:/)).toHaveLength(2)
  })

  test('(b) toggling one feed off fires only that layer — shop pins and the other feed are untouched', () => {
    const onToggle = vi.fn()
    render(<FeedOverlayPanel feedState={state()} onToggle={onToggle} now={NOW} />)
    fireEvent.click(screen.getByLabelText('Road & traffic incidents overlay'))
    expect(onToggle).toHaveBeenCalledTimes(1)
    expect(onToggle).toHaveBeenCalledWith('road_incidents', false)
    // The other toggle's state is a separate control entirely.
    expect(screen.getByLabelText('Weather alerts overlay')).toBeChecked()
  })

  test('(b2) a layer toggled off renders no pins claim and an OFF badge', () => {
    const off = state({ road_incidents: { enabled: false, events: [] } })
    const { container } = render(<FeedOverlayPanel feedState={off} onToggle={() => {}} now={NOW} />)
    const road = container.querySelector('[data-layer="road_incidents"]')
    expect(road.dataset.freshness).toBe('off')
    expect(road.textContent).toMatch(/OFF/)
    expect(road.textContent).not.toMatch(/LIVE · source/)
  })

  test('(c) a killed feed reads STALE in the UI, never LIVE', () => {
    const killed = state({ weather_alerts: { error: 'Feed unreachable' } })
    const { container } = render(<FeedOverlayPanel feedState={killed} onToggle={() => {}} now={NOW} />)
    const wx = container.querySelector('[data-layer="weather_alerts"]')
    expect(wx.dataset.freshness).toBe('stale')
    expect(wx.textContent).toMatch(/STALE/)
    expect(wx.textContent).toMatch(/last refreshed/)
    expect(wx.textContent).not.toMatch(/· LIVE ·/)
    // The healthy layer still reads LIVE — staleness is per-layer.
    const road = container.querySelector('[data-layer="road_incidents"]')
    expect(road.dataset.freshness).toBe('live')
  })

  test('(c2) data older than its TTL reads STALE even with no error', () => {
    const aged = state({ weather_alerts: { fetchedAt: OLD } })
    const { container } = render(<FeedOverlayPanel feedState={aged} onToggle={() => {}} now={NOW} />)
    expect(container.querySelector('[data-layer="weather_alerts"]').dataset.freshness).toBe('stale')
  })

  test('(c3) a feed that dies before any data reads UNAVAILABLE, not live, not stale', () => {
    const dead = state({ road_incidents: { fetchedAt: null, error: 'Feed unreachable', events: [] } })
    const { container } = render(<FeedOverlayPanel feedState={dead} onToggle={() => {}} now={NOW} />)
    const road = container.querySelector('[data-layer="road_incidents"]')
    expect(road.dataset.freshness).toBe('unavailable')
    expect(road.textContent).toMatch(/feed unreachable — showing no overlay pins/i)
  })
})

describe('loadFeedLayer — store first, honest fallback', () => {
  const weatherDef = FEED_LAYERS.find((l) => l.id === 'weather_alerts')
  const roadDef = FEED_LAYERS.find((l) => l.id === 'road_incidents')

  test('reads normalized events from Dre\u2019s store shape', async () => {
    const payload = await loadFeedLayer(roadDef, {
      storeFetch: async () => ({
        data: {
          layer: 'road_incidents',
          source: { name: 'CDOT via Trades feed store', url: '' },
          fetchedAt: FRESH,
          events: [{ id: 'r1', title: 'I-25 closure at Speer', lat: 39.74, lon: -104.99 }],
        },
      }),
    })
    expect(payload.events).toHaveLength(1)
    expect(payload.events[0].source.name).toBe('CDOT via Trades feed store')
    expect(payload.fetchedAt).toBe(FRESH)
  })

  test('weather falls back to the direct live NWS module when the store is not landed', async () => {
    const payload = await loadFeedLayer(weatherDef, {
      storeFetch: async () => { throw new Error('404') },
      weatherFetch: async () => ({
        ok: true,
        data: {
          alerts: [{ id: 'n1', event: 'Wind Advisory', severity: 'Moderate', headline: 'Gusts', geometry: null, onset: null, expires: null, lat: undefined }],
          fetchedAt: FRESH,
          source: { name: 'National Weather Service', url: 'https://www.weather.gov' },
        },
      }),
    })
    // The geometry-less, point-less sample alert is dropped by the
    // normalizer (no position) — the layer still resolves honestly.
    expect(payload.layer).toBe('weather_alerts')
    expect(payload.source.name).toBe('National Weather Service')
  })

  test('road incidents get NO invented fallback — a dead store rejects', async () => {
    await expect(
      loadFeedLayer(roadDef, { storeFetch: async () => { throw new Error('404') } }),
    ).rejects.toThrow('404')
  })
})

describe('TradeView integration', () => {
  test('the BIG MAP renders the feed overlay panel with both layer toggles and the legend', () => {
    render(<TradeView />)
    expect(screen.getByText('External feed overlays')).toBeInTheDocument()
    expect(screen.getByLabelText('Weather alerts overlay')).toBeInTheDocument()
    expect(screen.getByLabelText('Road & traffic incidents overlay')).toBeInTheDocument()
    expect(screen.getByText(/Overlay legend — external events, not shop records/)).toBeInTheDocument()
    // Both start OFF — no layer claims LIVE before a real fetch succeeds.
    expect(screen.getByLabelText('Weather alerts overlay')).not.toBeChecked()
    expect(screen.queryByText(/LIVE · source:/)).not.toBeInTheDocument()
  })
})
