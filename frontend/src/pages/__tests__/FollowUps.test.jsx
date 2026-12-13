// Prepared by Twistor Holdings LLC.
import { describe, expect, it, vi } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'

const update = vi.fn(() => Promise.resolve({ data: {} }))
vi.mock('../../lib/api', () => ({
  leadsApi: { update: (...a) => update(...a) },
  intakeApi: {
    listKeys: () => Promise.resolve({ data: [] }),
    createKey: () => Promise.resolve({ data: { key: 'twi_abc', id: 'k1' } }),
    revokeKey: () => Promise.resolve({ data: {} }),
    dueFollowUps: () => Promise.resolve({ data: { due: [
      { lead_id: 'a', name: 'Pat Lee', status: 'new', minutes_overdue: 90, channel_hint: 'sms', draft: 'Hi Pat, this is Mile High Air following up.', sent: false },
    ], count: 1, sending: 'not_wired' } }),
  },
}))

import FollowUps, { embedSnippet, overdueLabel } from '../FollowUps'

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(<QueryClientProvider client={qc}><FollowUps /></QueryClientProvider>)
}

describe('FollowUps', () => {
  it('lists due leads with drafts and marks one contacted', async () => {
    renderPage()
    expect(await screen.findByText('Hi Pat, this is Mile High Air following up.')).toBeInTheDocument()
    expect(screen.getByText('1 hr overdue')).toBeInTheDocument()
    fireEvent.click(screen.getByText('Mark contacted'))
    await waitFor(() => expect(update).toHaveBeenCalled())
    const [id, body] = update.mock.calls[0]
    expect(id).toBe('a')
    expect(body.status).toBe('contacted')
    expect(typeof body.contacted_at).toBe('string')
  })

  it('shows a new key once inside a paste-ready form with a honeypot', async () => {
    renderPage()
    fireEvent.click(await screen.findByText('Create form key'))
    expect(await screen.findByTestId('intake-new-key')).toHaveTextContent('twi_abc')
  })

  it('helpers', () => {
    expect(overdueLabel(5)).toBe('5 min overdue')
    expect(overdueLabel(60 * 72)).toBe('3 days overdue')
    const s = embedSnippet('twi_k', 'https://api.example')
    expect(s).toContain("'X-Twistor-Intake-Key':'twi_k'")
    expect(s).toContain('https://api.example/api/v1/intake/leads')
    expect(s).toContain('name="company_website"')
  })
})
