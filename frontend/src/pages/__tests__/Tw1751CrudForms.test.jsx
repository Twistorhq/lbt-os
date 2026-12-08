// Prepared by Twistor Holdings LLC.
//
// TW-1751: re-proof of the TW-1322 F1 fix across ALL FOUR CRUD modals.
// TW-1322's own tests pinned Leads only; Customers, Sales and Expenses
// share the same pattern in code but were never test-pinned. These tests
// pin them: a rejected save renders the backend detail in an alert and
// the typed entries survive; a successful save reads back in the list
// after the query refetch (the UI-path store + readback proof).
import { render, screen, fireEvent } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { vi, describe, test, expect, beforeEach } from 'vitest'

vi.mock('../../lib/api', () => ({
  customersApi: { list: vi.fn(), create: vi.fn(), update: vi.fn(), remove: vi.fn() },
  salesApi: { list: vi.fn(), create: vi.fn(), update: vi.fn(), remove: vi.fn() },
  expensesApi: { list: vi.fn(), create: vi.fn(), update: vi.fn(), remove: vi.fn() },
}))

import { customersApi, salesApi, expensesApi } from '../../lib/api'
import Customers from '../Customers'
import Sales from '../Sales'
import Expenses from '../Expenses'

function wrap(ui) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>,
  )
}

function fieldByLabel(labelText) {
  const label = screen.getByText(labelText)
  return label.closest('div').querySelector('input, textarea, select')
}

describe('TW-1751 CRUD modal re-proof (TW-1322 F1)', () => {
  beforeEach(() => vi.clearAllMocks())

  test('Customers: rejected create shows detail, keeps input', async () => {
    customersApi.list.mockResolvedValue({ data: [] })
    customersApi.create.mockRejectedValue({
      response: { data: { detail: 'A customer with this email already exists' } },
    })
    wrap(<Customers />)
    fireEvent.click(screen.getByRole('button', { name: '+ Add Customer' }))
    const name = fieldByLabel('Name *')
    fireEvent.change(name, { target: { value: 'Pat Alvarez' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save Changes' }))
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('A customer with this email already exists')
    expect(name).toHaveValue('Pat Alvarez')
  })

  test('Customers: successful create reads back in the list', async () => {
    customersApi.list
      .mockResolvedValueOnce({ data: [] })
      .mockResolvedValue({ data: [{ id: 1, name: 'Pat Alvarez', phone: '', total_orders: 0, lifetime_value: 0, last_purchase_at: null, tags: [] }] })
    customersApi.create.mockResolvedValue({ data: { id: 1 } })
    wrap(<Customers />)
    fireEvent.click(screen.getByRole('button', { name: '+ Add Customer' }))
    fireEvent.change(fieldByLabel('Name *'), { target: { value: 'Pat Alvarez' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save Changes' }))
    expect(await screen.findByText('Pat Alvarez')).toBeInTheDocument()
    expect(customersApi.create).toHaveBeenCalled()
  })

  test('Sales: rejected create shows detail, keeps input', async () => {
    salesApi.list.mockResolvedValue({ data: [] })
    salesApi.create.mockRejectedValue({
      response: { data: { detail: 'Amount must be positive' } },
    })
    wrap(<Sales />)
    fireEvent.click(screen.getByRole('button', { name: '+ Add Sale' }))
    const service = fieldByLabel('Service / Product *')
    fireEvent.change(service, { target: { value: 'AC Installation' } })
    fireEvent.change(fieldByLabel('Amount ($) *'), { target: { value: '1200' } })
    fireEvent.click(screen.getByRole('button', { name: 'Record Sale' }))
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Amount must be positive')
    expect(service).toHaveValue('AC Installation')
  })

  test('Sales: successful create reads back in the list', async () => {
    salesApi.list
      .mockResolvedValueOnce({ data: [] })
      .mockResolvedValue({ data: [{ id: 2, service: 'AC Installation', amount: 1200, cost: 0, profit: 1200, payment_status: 'paid', source: '', sold_at: new Date().toISOString() }] })
    salesApi.create.mockResolvedValue({ data: { id: 2 } })
    wrap(<Sales />)
    fireEvent.click(screen.getByRole('button', { name: '+ Add Sale' }))
    fireEvent.change(fieldByLabel('Service / Product *'), { target: { value: 'AC Installation' } })
    fireEvent.change(fieldByLabel('Amount ($) *'), { target: { value: '1200' } })
    fireEvent.click(screen.getByRole('button', { name: 'Record Sale' }))
    expect(await screen.findByText('AC Installation')).toBeInTheDocument()
  })

  test('Expenses: rejected create shows detail, keeps input', async () => {
    expensesApi.list.mockResolvedValue({ data: [] })
    expensesApi.create.mockRejectedValue({
      response: { data: { detail: 'Expense date is in the future' } },
    })
    wrap(<Expenses />)
    fireEvent.click(screen.getByRole('button', { name: '+ Add Expense' }))
    const desc = fieldByLabel('Description *')
    fireEvent.change(desc, { target: { value: 'Truck fuel' } })
    fireEvent.change(fieldByLabel('Amount ($) *'), { target: { value: '85' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save Changes' }))
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Expense date is in the future')
    expect(desc).toHaveValue('Truck fuel')
  })

  test('Expenses: successful create reads back in the list', async () => {
    expensesApi.list
      .mockResolvedValueOnce({ data: [] })
      .mockResolvedValue({ data: [{ id: 3, description: 'Truck fuel', category: 'misc', amount: 85, vendor: '', expense_date: new Date().toISOString().split('T')[0], is_recurring: false }] })
    expensesApi.create.mockResolvedValue({ data: { id: 3 } })
    wrap(<Expenses />)
    fireEvent.click(screen.getByRole('button', { name: '+ Add Expense' }))
    fireEvent.change(fieldByLabel('Description *'), { target: { value: 'Truck fuel' } })
    fireEvent.change(fieldByLabel('Amount ($) *'), { target: { value: '85' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save Changes' }))
    expect(await screen.findByText('Truck fuel')).toBeInTheDocument()
  })
})
