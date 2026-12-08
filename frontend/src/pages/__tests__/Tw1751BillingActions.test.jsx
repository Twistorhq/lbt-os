// Prepared by Twistor Holdings LLC.
//
// TW-1751: Billing action error states beyond the TW-1322 return banner.
// A failed checkout or portal call must be SEEN by the user — the button
// resetting in silence would read as "nothing happened / maybe it worked".
import { render, screen, fireEvent } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { vi, describe, test, expect, beforeEach } from 'vitest'

vi.mock('../../lib/api', () => ({
  orgApi: { getMe: vi.fn() },
  billingApi: { checkoutStatus: vi.fn(), checkout: vi.fn(), portal: vi.fn() },
}))

import { orgApi, billingApi } from '../../lib/api'
import Billing from '../Billing'

function renderBilling() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={['/app/billing']}>
        <Billing />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('Billing actions (TW-1751)', () => {
  beforeEach(() => vi.clearAllMocks())

  test('failed checkout shows the backend detail, never silence', async () => {
    orgApi.getMe.mockResolvedValue({ data: { plan: 'free', name: 'Test Co', subscription_status: 'inactive' } })
    billingApi.checkout.mockRejectedValue({
      response: { data: { detail: 'Stripe is not configured for this workspace' } },
    })
    renderBilling()
    const btn = await screen.findByRole('button', { name: /Start Trades Pro/ })
    fireEvent.click(btn)
    // Exactly one alert: before the TW-1751 fix the shared checkout
    // mutation rendered its error under BOTH plan cards.
    const alerts = await screen.findAllByRole('alert')
    const checkoutAlerts = alerts.filter((a) => a.textContent.includes('Stripe is not configured for this workspace'))
    expect(checkoutAlerts).toHaveLength(1)
  })

  test('failed portal shows an alert with the backend detail', async () => {
    orgApi.getMe.mockResolvedValue({ data: { plan: 'trades_pro', name: 'Test Co', subscription_status: 'active' } })
    billingApi.portal.mockRejectedValue({
      response: { data: { detail: 'No billing account exists for this workspace yet' } },
    })
    renderBilling()
    const btn = await screen.findByRole('button', { name: 'Manage Billing' })
    fireEvent.click(btn)
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('No billing account exists for this workspace yet')
  })
})
