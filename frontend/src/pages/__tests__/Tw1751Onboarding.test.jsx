// Prepared by Twistor Holdings LLC.
//
// TW-1751: Onboarding re-proof — org create and demo bootstrap failures
// render the backend detail and keep the typed business name/city; the
// TW-1322 F8 duplicate-workspace guard still replaces the create form
// when workspace-status reports a live workspace.
import { render, screen, fireEvent } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { vi, describe, test, expect, beforeEach } from 'vitest'

vi.mock('@clerk/clerk-react', () => ({
  useUser: () => ({ user: { id: 'user_1', fullName: 'Jamie Owner' } }),
  useAuth: () => ({ getToken: vi.fn().mockResolvedValue('tok_test') }),
}))
vi.mock('../../lib/api', () => ({
  orgApi: {
    create: vi.fn(),
    bootstrapDemo: vi.fn(),
    workspaceStatus: vi.fn(),
    getTemplate: vi.fn(),
  },
  setAuthToken: vi.fn(),
}))
vi.mock('../../lib/analytics', () => ({ trackVisitorEvent: vi.fn() }))

import { orgApi } from '../../lib/api'
import Onboarding from '../Onboarding'

function renderOnboarding() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        <Onboarding />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

async function toDetailsStep() {
  fireEvent.click(await screen.findByRole('radio', { name: /HVAC/ }))
  fireEvent.click(screen.getByRole('button', { name: /Continue/ }))
  // TW-1751 added the htmlFor/id association, so the label query works.
  return screen.findByLabelText(/Business Name/)
}

describe('Onboarding (TW-1751)', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    orgApi.workspaceStatus.mockResolvedValue({ data: { workspace_mode: 'blank' } })
    orgApi.getTemplate.mockResolvedValue({
      data: { label: 'HVAC', services: [], lead_sources: [], key_metrics: [], quick_wins: [] },
    })
  })

  test('rejected org create shows detail and keeps the typed name', async () => {
    orgApi.create.mockRejectedValue({
      response: { data: { detail: 'An organization already exists for this account' } },
    })
    renderOnboarding()
    const nameInput = await toDetailsStep()
    fireEvent.change(nameInput, { target: { value: 'Denver Air Pros' } })
    fireEvent.click(screen.getByRole('button', { name: /See my Morning Brief/ }))
    expect(await screen.findByText('An organization already exists for this account')).toBeInTheDocument()
    expect(nameInput).toHaveValue('Denver Air Pros')
  })

  test('rejected demo bootstrap shows detail and keeps the typed name', async () => {
    orgApi.create.mockResolvedValue({ data: {} })
    orgApi.bootstrapDemo.mockRejectedValue({
      response: { data: { detail: 'Demo data could not be built for HVAC' } },
    })
    renderOnboarding()
    const nameInput = await toDetailsStep()
    fireEvent.change(nameInput, { target: { value: 'Denver Air Pros' } })
    fireEvent.click(screen.getByRole('button', { name: /Launch HVAC demo/ }))
    expect(await screen.findByText('Demo data could not be built for HVAC')).toBeInTheDocument()
    expect(nameInput).toHaveValue('Denver Air Pros')
  })

  test('F8 guard: live workspace replaces the create form', async () => {
    orgApi.workspaceStatus.mockResolvedValue({ data: { workspace_mode: 'live' } })
    renderOnboarding()
    expect(await screen.findByText('Your workspace is already set up')).toBeInTheDocument()
    expect(screen.queryByText('What type of business?')).not.toBeInTheDocument()
  })
})
