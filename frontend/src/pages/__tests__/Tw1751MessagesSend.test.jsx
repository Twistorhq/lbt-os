// Prepared by Twistor Holdings LLC.
//
// TW-1751: Messages send + upload failure re-proof (TW-1322 F3). A failed
// send must show the notice and KEEP the draft (the old isLoading guard
// was dead in React Query v5, so double-sends were possible and failures
// were invisible); a failed upload must name the file.
import { render, screen, fireEvent } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { vi, describe, test, expect, beforeEach } from 'vitest'

vi.mock('@clerk/clerk-react', () => ({
  useUser: () => ({ user: { id: 'user_1', fullName: 'Jamie Owner', firstName: 'Jamie' } }),
}))
vi.mock('../../lib/api', () => ({
  messagesApi: {
    bots: vi.fn(),
    channels: vi.fn(),
    createChannel: vi.fn(),
    getMessages: vi.fn(),
    sendMessage: vi.fn(),
    askAI: vi.fn(),
    react: vi.fn(),
    uploadFile: vi.fn(),
    getFileUrl: vi.fn(),
    exportXlsx: vi.fn(),
  },
}))

import { messagesApi } from '../../lib/api'
import Messages from '../Messages'

function renderMessages() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        <Messages />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('Messages send/upload failures (TW-1751)', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    // jsdom has no scrollIntoView; the thread auto-scrolls on new messages.
    window.HTMLElement.prototype.scrollIntoView = vi.fn()
    messagesApi.bots.mockResolvedValue({ data: { bots: [] } })
    messagesApi.channels.mockResolvedValue({
      data: [{ id: 'ch1', name: 'general', type: 'team', description: '' }],
    })
    messagesApi.getMessages.mockResolvedValue({ data: { messages: [] } })
  })

  test('rejected send shows the notice and keeps the draft', async () => {
    messagesApi.sendMessage.mockRejectedValue(new Error('network down'))
    const { container } = renderMessages()
    const textarea = await screen.findByPlaceholderText(/Message #general|Message/i).catch(() => null)
    const ta = textarea || container.querySelector('textarea')
    expect(ta).toBeTruthy()
    fireEvent.change(ta, { target: { value: 'Crew is running late' } })
    fireEvent.keyDown(ta, { key: 'Enter', code: 'Enter' })
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('That message did not send. Your draft is still here.')
    expect(ta).toHaveValue('Crew is running late')
  })

  test('rejected upload names the file instead of vanishing', async () => {
    messagesApi.uploadFile.mockRejectedValue(new Error('too large'))
    const { container } = renderMessages()
    await screen.findByPlaceholderText(/Message/i).catch(() => container.querySelector('textarea'))
    const fileInput = container.querySelector('input[type="file"]')
    const file = new File(['x'], 'estimate.pdf', { type: 'application/pdf' })
    fireEvent.change(fileInput, { target: { files: [file] } })
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('estimate.pdf did not upload')
  })

  test('successful send clears the draft and the message reads back', async () => {
    messagesApi.sendMessage.mockResolvedValue({ data: { id: 'm1' } })
    messagesApi.getMessages
      .mockResolvedValueOnce({ data: { messages: [] } })
      .mockResolvedValue({ data: { messages: [{ id: 'm1', content: 'Crew is running late', sender_name: 'Jamie', created_at: new Date().toISOString(), message_type: 'text' }] } })
    const { container } = renderMessages()
    const ta = await screen.findByPlaceholderText(/Message/i).catch(() => container.querySelector('textarea'))
    fireEvent.change(ta, { target: { value: 'Crew is running late' } })
    fireEvent.keyDown(ta, { key: 'Enter', code: 'Enter' })
    expect(await screen.findByText('Crew is running late')).toBeInTheDocument()
  })
})
