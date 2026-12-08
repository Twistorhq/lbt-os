// Prepared by Twistor Holdings LLC.
//
// TW-1751: Connections form error states — manual credential connect and
// CSV import. A rejected connect/import must show the backend detail and
// keep the typed credentials / chosen file so the user can fix and retry.
import { render, screen, fireEvent } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { vi, describe, test, expect, beforeEach } from 'vitest'

vi.mock('../../lib/api', () => ({
  integrationsApi: {
    overview: vi.fn(),
    startOAuth: vi.fn(),
    syncAll: vi.fn(),
    syncOne: vi.fn(),
    createConnection: vi.fn(),
    disconnect: vi.fn(),
    exportWorkspace: vi.fn(),
    manualImport: vi.fn(),
  },
  orgApi: { getMe: vi.fn(), workspaceStatus: vi.fn() },
  default: { get: vi.fn(), post: vi.fn() },
}))
vi.mock('../../hooks/useGatedAction', () => ({
  useGatedAction: () => (fn) => fn(),
}))

import { integrationsApi, orgApi } from '../../lib/api'
import Connections from '../Connections'

const MANUAL_PROVIDER = {
  key: 'quickbooks_manual',
  label: 'QuickBooks Manual',
  description: 'API key entry',
  category: 'accounting',
  connection_mode: 'manual',
  credential_fields: [
    { key: 'api_key', label: 'API Key', type: 'password', placeholder: 'Paste key' },
    { key: 'account_name', label: 'Account Name', type: 'text', placeholder: 'Shop account' },
  ],
}

function renderConnections() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        <Connections />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('Connections forms (TW-1751)', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    integrationsApi.overview.mockResolvedValue({
      data: { providers: [MANUAL_PROVIDER], connections: [], sync_runs: [], import_history: [], summary: {} },
    })
    orgApi.getMe.mockResolvedValue({ data: { plan: 'free', name: 'Test Co' } })
    orgApi.workspaceStatus.mockResolvedValue({ data: { workspace_mode: 'live' } })
  })

  test('rejected manual connect shows detail and keeps the typed key', async () => {
    integrationsApi.createConnection.mockRejectedValue({
      response: { data: { detail: 'That API key was rejected by the provider' } },
    })
    renderConnections()
    const keyInput = await screen.findByPlaceholderText('Paste key')
    fireEvent.change(keyInput, { target: { value: 'bad-key-123' } })
    fireEvent.click(screen.getByRole('button', { name: 'Connect QuickBooks Manual' }))
    expect(await screen.findByText('That API key was rejected by the provider')).toBeInTheDocument()
    expect(keyInput).toHaveValue('bad-key-123')
  })

  test('rejected CSV import shows detail and keeps the chosen file', async () => {
    integrationsApi.manualImport.mockRejectedValue({
      response: { data: { detail: 'CSV is missing the name column' } },
    })
    const { container } = renderConnections()
    await screen.findByText('Connector Catalog')
    const fileInput = container.querySelector('input[type="file"]')
    const file = new File(['name,phone\n'], 'leads.csv', { type: 'text/csv' })
    fireEvent.change(fileInput, { target: { files: [file] } })
    expect(await screen.findByText('leads.csv')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Import leads/ }))
    expect(await screen.findByText('CSV is missing the name column')).toBeInTheDocument()
    expect(screen.getByText('leads.csv')).toBeInTheDocument()
  })

  test('successful CSV import reports the imported count', async () => {
    integrationsApi.manualImport.mockResolvedValue({ data: { imported: 7, entity_type: 'leads' } })
    const { container } = renderConnections()
    await screen.findByText('Connector Catalog')
    const fileInput = container.querySelector('input[type="file"]')
    const file = new File(['name,phone\n'], 'leads.csv', { type: 'text/csv' })
    fireEvent.change(fileInput, { target: { files: [file] } })
    fireEvent.click(await screen.findByRole('button', { name: /Import leads/ }))
    expect(await screen.findByText(/Imported 7/)).toBeInTheDocument()
  })
})
