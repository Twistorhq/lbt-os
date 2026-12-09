// Prepared by Twistor Holdings LLC.
//
// TW-1828: the safety controls on the member surfaces, driven through
// the real components and the fixture-backed client. Report files with
// a category and the member's words; Block confirms first, then drops
// the person from the feed; the safety card reads and adds trusted
// contacts with four honest states; each unread notification can be
// marked read on its own; and every failure says so instead of faking
// a success.
import { describe, it, expect } from 'vitest'
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react'
import SocFeedScreen from '../SocFeedScreen'
import { createFixtureFeedClient } from '../../../lib/socialFeedClient'

function card(postId) {
  return document.querySelector(`[data-post-id="${postId}"]`)
}

async function ready(client) {
  render(<SocFeedScreen client={client} />)
  await screen.findByText(/LoHi run club is meeting at the Highland bridge/)
}

describe('Post card safety pair (TW-1828)', () => {
  it('files a report with a category and the member words', async () => {
    const calls = []
    const client = {
      ...createFixtureFeedClient(),
      reportPost: async (args) => {
        calls.push(args)
        return { status: 'submitted' }
      },
    }
    await ready(client)
    const c = card('post-fixture-1')
    fireEvent.click(within(c).getByRole('button', { name: 'More' }))
    fireEvent.click(within(c).getByRole('button', { name: 'Report' }))
    const send = within(c).getByRole('button', { name: 'Send report' })
    expect(send).toBeDisabled()
    fireEvent.change(within(c).getByLabelText('What is going on?'), {
      target: { value: 'threats' },
    })
    fireEvent.change(within(c).getByLabelText('Tell the Safety Desk what happened'), {
      target: { value: 'Said they would wait for me outside.' },
    })
    fireEvent.click(send)
    expect(
      await within(c).findByText('Report sent to the Safety Desk. Thank you.'),
    ).toBeInTheDocument()
    expect(calls).toHaveLength(1)
    expect(calls[0]).toMatchObject({
      postId: 'post-fixture-1',
      category: 'threats',
      description: 'Said they would wait for me outside.',
    })
  })

  it('says so when a report does not go through', async () => {
    const client = {
      ...createFixtureFeedClient(),
      reportPost: async () => {
        throw new Error('429')
      },
    }
    await ready(client)
    const c = card('post-fixture-1')
    fireEvent.click(within(c).getByRole('button', { name: 'More' }))
    fireEvent.click(within(c).getByRole('button', { name: 'Report' }))
    fireEvent.change(within(c).getByLabelText('Tell the Safety Desk what happened'), {
      target: { value: 'x' },
    })
    fireEvent.click(within(c).getByRole('button', { name: 'Send report' }))
    expect(
      await within(c).findByText('Your report did not go through. Try again.'),
    ).toBeInTheDocument()
    expect(within(c).queryByText(/Report sent/)).toBeNull()
  })

  it('blocks only after a confirm, then the author leaves the feed', async () => {
    await ready(createFixtureFeedClient())
    const c = card('post-fixture-1')
    fireEvent.click(within(c).getByRole('button', { name: 'More' }))
    fireEvent.click(within(c).getByRole('button', { name: 'Block' }))
    const dialog = within(c).getByRole('alertdialog')
    expect(within(dialog).getByText(/Block Alex Rivera\?/)).toBeInTheDocument()
    fireEvent.click(within(dialog).getByRole('button', { name: 'Block' }))
    await waitFor(() => expect(card('post-fixture-1')).toBeNull())
  })

  it('offers no Block on the member own post', async () => {
    await ready(createFixtureFeedClient())
    const mine = card('post-fixture-2')
    const more = within(mine).queryByRole('button', { name: 'More' })
    if (more) {
      fireEvent.click(more)
      expect(within(mine).queryByRole('button', { name: 'Block' })).toBeNull()
    }
  })
})

describe('Safety card trusted contacts (TW-1828)', () => {
  it('shows the honest empty state, then adds a contact', async () => {
    await ready(createFixtureFeedClient())
    const safety = document.getElementById('soc-safety')
    expect(
      await within(safety).findByText(/No trusted contact yet/),
    ).toBeInTheDocument()
    fireEvent.click(within(safety).getByRole('button', { name: 'Add a trusted contact' }))
    const save = within(safety).getByRole('button', { name: 'Save contact' })
    expect(save).toBeDisabled()
    fireEvent.change(within(safety).getByLabelText('Their name'), {
      target: { value: 'Sam Ortiz' },
    })
    fireEvent.change(within(safety).getByLabelText('Their phone or email'), {
      target: { value: '+13035550100' },
    })
    fireEvent.click(save)
    expect(await within(safety).findByText('Sam Ortiz')).toBeInTheDocument()
    expect(within(safety).getByText('Contact saved.')).toBeInTheDocument()
    // The channel is never shown back.
    expect(within(safety).queryByText(/3035550100/)).toBeNull()
  })

  it('a failed contact read is an error state, not an empty list', async () => {
    const client = {
      ...createFixtureFeedClient(),
      fetchTrustedContacts: async () => {
        throw new Error('down')
      },
    }
    await ready(client)
    const safety = document.getElementById('soc-safety')
    expect(
      await within(safety).findByText(/Your contacts did not load/),
    ).toBeInTheDocument()
    expect(within(safety).queryByText(/No trusted contact yet/)).toBeNull()
  })
})

describe('Notifications read state (TW-1828)', () => {
  it('marks one notification read on its own', async () => {
    await ready(createFixtureFeedClient())
    expect(await screen.findByTestId('notif-badge')).toHaveTextContent('2')
    fireEvent.click(screen.getByRole('button', { name: 'Notifications' }))
    const panel = document.querySelector('.soc-notifs')
    fireEvent.click(within(panel).getAllByRole('button', { name: 'Mark read' })[0])
    await waitFor(() =>
      expect(screen.getByTestId('notif-badge')).toHaveTextContent('1'),
    )
  })

  it('says so when mark-all-read fails, and keeps the badge', async () => {
    const client = {
      ...createFixtureFeedClient(),
      markAllNotificationsRead: async () => {
        throw new Error('down')
      },
    }
    await ready(client)
    await screen.findByTestId('notif-badge')
    fireEvent.click(screen.getByRole('button', { name: 'Notifications' }))
    fireEvent.click(screen.getByRole('button', { name: 'Mark all read' }))
    expect(
      await screen.findByText('That did not go through. Try again.'),
    ).toBeInTheDocument()
    expect(screen.getByTestId('notif-badge')).toHaveTextContent('2')
  })
})

describe('Group join failure (TW-1828)', () => {
  it('names a failed join instead of failing silently', async () => {
    const client = {
      ...createFixtureFeedClient(),
      joinGroup: async () => {
        throw new Error('403')
      },
    }
    await ready(client)
    const groups = document.getElementById('soc-groups')
    fireEvent.click(within(groups).getByRole('button', { name: 'Join' }))
    expect(
      await within(groups).findByText('Joining did not go through. Try again.'),
    ).toBeInTheDocument()
  })
})
