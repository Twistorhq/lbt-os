// Prepared by Twistor Holdings LLC.
import { describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { SAMPLE_SHOP_MAP } from '../../lib/sampleData'

vi.mock('../../lib/api', () => ({
  shopMapApi: { get: vi.fn(() => Promise.resolve({ data: SAMPLE_SHOP_MAP })) },
  tradeviewApi: { geoEvents: vi.fn(() => Promise.reject(new Error('offline'))) },
}))
vi.mock('../../overlays/index.js', () => ({
  fetchAlerts: vi.fn(),
  fetchRecentPermits: vi.fn(() => Promise.resolve({ permits: [], fetchedAt: null })),
  safeFetch: vi.fn(() => Promise.resolve({ ok: false, error: 'offline' })),
}))

import ShopMap from '../ShopMap'

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={qc}><ShopMap /></QueryClientProvider>)
}

describe('ShopMap page', () => {
  it('renders KPI strip above the map and saved-job math below it', async () => {
    renderPage()
    expect(await screen.findByText('$18,400')).toBeInTheDocument()
    const kpis = screen.getByTestId('shop-map-kpis')
    const canvas = screen.getByTestId('shop-map-canvas')
    const saved = screen.getByTestId('shop-map-saved-job')
    expect(kpis.compareDocumentPosition(canvas) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(canvas.compareDocumentPosition(saved) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(saved).toHaveTextContent('Pays for itself with one saved job.')
  })

  it('says when storm data is unavailable instead of showing none as live', async () => {
    renderPage()
    expect(await screen.findByText(/Storm alerts: unavailable right now/)).toBeInTheDocument()
    expect(screen.getByTestId('shop-map-unlocated')).toHaveTextContent('not placed on the map')
  })
})
