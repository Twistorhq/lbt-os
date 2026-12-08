// Prepared by Twistor Holdings LLC
// Tests for overlays/geoEvents.js (TW-1778) — the normalized geo-event
// contract, the feed registry, and the honest-freshness verdict.
import { describe, it, expect } from 'vitest';
import {
  FEED_LAYERS,
  feedLayerById,
  normalizeGeoEvent,
  normalizeFeedPayload,
  nwsAlertsToFeedPayload,
  layerFreshness,
  layerStatusLine,
  isRefetchDue,
} from './geoEvents.js';

const NOW = new Date('2026-12-08T12:00:00Z').getTime();
const FRESH = new Date(NOW - 60 * 1000).toISOString(); // 1 minute old
const OLD = new Date(NOW - 30 * 60 * 1000).toISOString(); // 30 minutes old
const TTL = 5 * 60 * 1000;

describe('feed registry', () => {
  it('registers exactly the two TW-1778 layers, each with a named source and TTL', () => {
    expect(FEED_LAYERS.map((l) => l.id)).toEqual(['weather_alerts', 'road_incidents']);
    for (const l of FEED_LAYERS) {
      expect(l.source.name.length).toBeGreaterThan(0);
      expect(l.ttlMs).toBeGreaterThan(0);
      expect(l.glyph.length).toBe(1);
    }
  });
  it('overlay pin classes are distinct from shop pin classes', () => {
    for (const l of FEED_LAYERS) {
      expect(l.pinClass).toMatch(/^tv-overlay-pin-/);
      expect(l.pinClass).not.toMatch(/tv-pin-(client|prospect)/);
    }
    expect(feedLayerById('weather_alerts').color).not.toBe(feedLayerById('road_incidents').color);
  });
});

describe('normalizeGeoEvent', () => {
  const base = { payloadSource: { name: 'Src', url: '' }, payloadFetchedAt: FRESH };
  it('accepts the store shape and keeps source + fetchedAt', () => {
    const e = normalizeGeoEvent(
      { id: 'a1', layer: 'road_incidents', title: 'I-25 closure', lat: 39.7, lon: -104.9, severity: 'Major' },
      { layerId: 'road_incidents', ...base },
    );
    expect(e).toMatchObject({ id: 'a1', layer: 'road_incidents', title: 'I-25 closure', lat: 39.7, lon: -104.9 });
    expect(e.source.name).toBe('Src');
    expect(e.fetchedAt).toBe(FRESH);
  });
  it('accepts lat/lng variants and GeoJSON points', () => {
    const e = normalizeGeoEvent(
      { id: 'a2', title: 'Crash', geometry: { type: 'Point', coordinates: [-104.9, 39.7] } },
      { layerId: 'road_incidents', ...base },
    );
    expect(e.lat).toBeCloseTo(39.7);
    expect(e.lon).toBeCloseTo(-104.9);
  });
  it('rejects unknown layers, missing ids/titles, and unmappable events', () => {
    expect(normalizeGeoEvent({ id: 'x', title: 'T', lat: 1, lon: 1 }, { layerId: 'cctv', ...base })).toBeNull();
    expect(normalizeGeoEvent({ title: 'T', lat: 1, lon: 1 }, { layerId: 'road_incidents', ...base })).toBeNull();
    expect(normalizeGeoEvent({ id: 'x', lat: 1, lon: 1 }, { layerId: 'road_incidents', ...base })).toBeNull();
    expect(normalizeGeoEvent({ id: 'x', title: 'T' }, { layerId: 'road_incidents', ...base })).toBeNull();
    expect(normalizeGeoEvent({ id: 'x', title: 'T', lat: 999, lon: 1 }, { layerId: 'road_incidents', ...base })).toBeNull();
  });
  it('keeps polygon-only events mappable via geometry', () => {
    const e = normalizeGeoEvent(
      { id: 'w1', title: 'Winter Storm Warning', geometry: { type: 'Polygon', coordinates: [[[-105, 39.7], [-104.9, 39.7], [-104.9, 39.8], [-105, 39.7]]] } },
      { layerId: 'weather_alerts', ...base },
    );
    expect(e.geometry.type).toBe('Polygon');
  });
});

describe('normalizeFeedPayload', () => {
  it('normalizes a store payload and drops malformed events, keeping the rest', () => {
    const p = normalizeFeedPayload(
      {
        layer: 'road_incidents',
        source: { name: 'CDOT via Trades feed store', url: 'https://example.com' },
        fetchedAt: FRESH,
        events: [
          { id: 'r1', title: 'Closure', lat: 39.7, lon: -104.9 },
          { id: 'bad', title: 'No position' },
          null,
        ],
      },
      'road_incidents',
    );
    expect(p.events).toHaveLength(1);
    expect(p.source.name).toBe('CDOT via Trades feed store');
    expect(p.fetchedAt).toBe(FRESH);
  });
  it('throws on a layer mismatch instead of painting the wrong feed', () => {
    expect(() =>
      normalizeFeedPayload({ layer: 'weather_alerts', fetchedAt: FRESH, events: [] }, 'road_incidents'),
    ).toThrow(/mismatch/);
  });

  // TW-1778 fix round — Rosa HOLD regression tests.
  it('H1 regression: missing fetchedAt yields fetchedAt null and never LIVE', () => {
    const p = normalizeFeedPayload(
      { layer: 'road_incidents', source: { name: 'Src', url: '' }, events: [{ id: 'r1', title: 'Closure', lat: 39.7, lon: -104.9 }] },
      'road_incidents',
    );
    expect(p.fetchedAt).toBeNull();
    expect(p.events[0].fetchedAt).toBeNull();
    expect(layerFreshness({ enabled: true, fetchedAt: p.fetchedAt, now: NOW, ttlMs: TTL })).toBe('unavailable');
  });

  it('H1 regression: invalid fetchedAt (not-a-date) yields fetchedAt null and never LIVE', () => {
    const p = normalizeFeedPayload(
      { layer: 'road_incidents', source: { name: 'Src', url: '' }, fetchedAt: 'not-a-date', events: [{ id: 'r1', title: 'Closure', lat: 39.7, lon: -104.9 }] },
      'road_incidents',
    );
    expect(p.fetchedAt).toBeNull();
    expect(layerFreshness({ enabled: true, fetchedAt: p.fetchedAt, now: NOW, ttlMs: TTL })).not.toBe('live');
    expect(layerFreshness({ enabled: true, fetchedAt: p.fetchedAt, error: 'x', now: NOW, ttlMs: TTL })).toBe('unavailable');
  });

  it('H2 regression: a mixed-layer payload drops events whose layer differs from the payload layer', () => {
    const p = normalizeFeedPayload(
      {
        layer: 'road_incidents',
        source: { name: 'Src', url: '' },
        fetchedAt: FRESH,
        events: [
          { id: 'r1', layer: 'road_incidents', title: 'Closure', lat: 39.7, lon: -104.9 },
          { id: 'w1', layer: 'weather_alerts', title: 'Storm Warning', lat: 39.7, lon: -104.9 },
        ],
      },
      'road_incidents',
    );
    expect(p.events.map((e) => e.id)).toEqual(['r1']);
    expect(p.events.every((e) => e.layer === 'road_incidents')).toBe(true);
    expect(p.droppedCount).toBe(1);
  });

  it('N4 regression: geometry-less events are counted as dropped, not silently swallowed', () => {
    const p = normalizeFeedPayload(
      {
        layer: 'weather_alerts',
        fetchedAt: FRESH,
        events: [
          { id: 'w1', title: 'County alert, no geometry' },
          { id: 'w2', title: 'Pinned alert', lat: 39.7, lon: -104.9 },
        ],
      },
      'weather_alerts',
    );
    expect(p.events).toHaveLength(1);
    expect(p.droppedCount).toBe(1);
    const line = layerStatusLine({ freshness: 'live', fetchedAt: FRESH, sourceName: 'NWS', count: 1, droppedCount: p.droppedCount });
    expect(line).toMatch(/1 dropped/);
  });

  it('N5 regression: the road registry source is flagged pending, not presented as a confirmed source', () => {
    const road = feedLayerById('road_incidents');
    expect(road.sourcePending).toBe(true);
    expect(road.source.name).toMatch(/pending/i);
  });
});

describe('nwsAlertsToFeedPayload — N4/N5 fix round', () => {
  it('counts geometry-less county alerts as dropped and labels the fallback via', () => {
    const p = nwsAlertsToFeedPayload({
      alerts: [
        { id: 'n1', event: 'Wind Advisory', severity: 'Moderate', headline: 'Gusts', geometry: null },
        { id: 'n2', event: 'Storm Warning', severity: 'Severe', headline: 'Storm', geometry: { type: 'Polygon', coordinates: [[[-105, 39.7], [-104.9, 39.7], [-104.9, 39.8], [-105, 39.7]]] } },
      ],
      fetchedAt: FRESH,
      source: { name: 'National Weather Service', url: 'https://www.weather.gov' },
    });
    expect(p.events).toHaveLength(1);
    expect(p.droppedCount).toBe(1);
    expect(p.via).toBe('fallback-direct-nws');
  });
  it('H1 regression (fallback path): invalid fetchedAt becomes null, never fabricated', () => {
    const p = nwsAlertsToFeedPayload({ alerts: [], fetchedAt: 'not-a-date', source: { name: 'NWS', url: '' } });
    expect(p.fetchedAt).toBeNull();
  });
});

describe('layerFreshness — N1/N3 fix round', () => {
  const FUTURE = new Date(NOW + 60 * 60 * 1000).toISOString();
  it('N1 regression: a future fetchedAt (negative age) never reads LIVE', () => {
    expect(layerFreshness({ enabled: true, fetchedAt: FUTURE, now: NOW, ttlMs: TTL })).not.toBe('live');
    expect(layerFreshness({ enabled: true, fetchedAt: FUTURE, now: NOW, ttlMs: TTL })).toBe('stale');
  });
  it('N3 regression: isRefetchDue fires at the TTL boundary for an enabled, idle layer only', () => {
    expect(isRefetchDue({ enabled: true, fetchedAt: OLD, now: NOW, ttlMs: TTL })).toBe(true);
    expect(isRefetchDue({ enabled: true, fetchedAt: FRESH, now: NOW, ttlMs: TTL })).toBe(false);
    expect(isRefetchDue({ enabled: false, fetchedAt: OLD, now: NOW, ttlMs: TTL })).toBe(false);
    expect(isRefetchDue({ enabled: true, loading: true, fetchedAt: OLD, now: NOW, ttlMs: TTL })).toBe(false);
    expect(isRefetchDue({ enabled: true, fetchedAt: null, now: NOW, ttlMs: TTL })).toBe(false);
  });
});

describe('nwsAlertsToFeedPayload', () => {
  it('carries live NWS alerts into the contract with source + fetchedAt intact', () => {
    const p = nwsAlertsToFeedPayload({
      alerts: [{ id: 'n1', event: 'Wind Advisory', severity: 'Moderate', headline: 'Gusts 50 mph', onset: FRESH, expires: OLD, geometry: { type: 'Polygon', coordinates: [[[-105, 39.7], [-104.9, 39.7], [-104.9, 39.8], [-105, 39.7]]] } }],
      fetchedAt: FRESH,
      source: { name: 'National Weather Service', url: 'https://www.weather.gov' },
    });
    expect(p.layer).toBe('weather_alerts');
    expect(p.events).toHaveLength(1);
    expect(p.events[0]).toMatchObject({ title: 'Wind Advisory', source: { name: 'National Weather Service' }, fetchedAt: FRESH });
    expect(p.events[0].lat).toBeCloseTo(39.7);
  });
});

describe('layerFreshness — the honest-staleness verdict', () => {
  it('off when toggled off, whatever the data says', () => {
    expect(layerFreshness({ enabled: false, fetchedAt: FRESH, now: NOW, ttlMs: TTL })).toBe('off');
  });
  it('live only when a successful fetch is inside the TTL', () => {
    expect(layerFreshness({ enabled: true, fetchedAt: FRESH, now: NOW, ttlMs: TTL })).toBe('live');
  });
  it('stale when the data is older than the TTL — never live', () => {
    expect(layerFreshness({ enabled: true, fetchedAt: OLD, now: NOW, ttlMs: TTL })).toBe('stale');
  });
  it('stale when a refresh fails but we hold earlier data (a killed feed)', () => {
    expect(layerFreshness({ enabled: true, fetchedAt: FRESH, error: 'Feed unreachable', now: NOW, ttlMs: TTL })).toBe('stale');
  });
  it('unavailable, not stale and never live, when a feed dies before any data', () => {
    expect(layerFreshness({ enabled: true, fetchedAt: null, error: 'Feed unreachable', now: NOW, ttlMs: TTL })).toBe('unavailable');
  });
  it('loading only while the first fetch is in flight', () => {
    expect(layerFreshness({ enabled: true, loading: true, fetchedAt: null, now: NOW, ttlMs: TTL })).toBe('loading');
  });
});

describe('layerStatusLine', () => {
  it('names the source and refresh time when live', () => {
    const line = layerStatusLine({ freshness: 'live', fetchedAt: FRESH, sourceName: 'National Weather Service', count: 2 });
    expect(line).toMatch(/LIVE/);
    expect(line).toMatch(/National Weather Service/);
    expect(line).toMatch(/2 events/);
  });
  it('a stale line says STALE and never contains the word LIVE as a claim', () => {
    const line = layerStatusLine({ freshness: 'stale', fetchedAt: OLD, sourceName: 'National Weather Service', count: 1 });
    expect(line).toMatch(/^1 event · STALE/);
  });
});
