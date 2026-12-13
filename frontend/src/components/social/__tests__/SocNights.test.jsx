// Prepared by Twistor Holdings LLC.
//
// TW-1828 finish: nights (member events and listings, sibling kinds per
// the TW-1830 settlement), the member event card, the RSVP card (night
// page), and the listing detail, driven through the real components and
// the fixture-backed client.
//
// Pinned: member-event cards carry the host header, the proof line, an
// RSVP action, and the viewer's going-state; listing surfaces carry
// attribution and a source link and NEVER an RSVP or social proof; the
// RSVP card re-reads the server state after each write; cancelling warns
// that the backend takes no new RSVP after, and then offers none.
import { describe, expect, it } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import SocFeedScreen from '../SocFeedScreen'
import SocEventCard, { proofLine } from '../SocEventCard'
import { createFixtureFeedClient } from '../../../lib/socialFeedClient'
import { normalizeNight } from '../../../lib/socialFeed'
import { getStrings } from '../strings'

const s = getStrings('en').feed

async function ready(client = createFixtureFeedClient()) {
  render(<SocFeedScreen client={client} />)
  await screen.findByText('Nights with your people')
  return client
}

function eventCard() {
  return document.querySelector('article.soc-card--event')
}

describe('Nights section and member event card', () => {
  it('renders a member event card in the card form', async () => {
    await ready()
    await waitFor(() => expect(eventCard()).not.toBeNull())
    const card = eventCard()
    expect(within(card).getByText('Alex Rivera')).toBeInTheDocument()
    expect(within(card).getByText(/hosting/)).toBeInTheDocument()
    expect(within(card).getByText('Saturday sunrise run, then coffee')).toBeInTheDocument()
    expect(within(card).getByTestId('event-proof')).toHaveTextContent('Alex Rivera is going')
    expect(within(card).getByTestId('event-going-state')).toHaveTextContent('Not going yet')
    expect(within(card).getByRole('button', { name: "I'm going" })).toBeInTheDocument()
  })

  it("RSVPs from the card and shows the server's going-state", async () => {
    await ready()
    await waitFor(() => expect(eventCard()).not.toBeNull())
    fireEvent.click(within(eventCard()).getByRole('button', { name: "I'm going" }))
    await waitFor(() =>
      expect(within(eventCard()).getByTestId('event-going-state')).toHaveTextContent(
        "You're going",
      ),
    )
    expect(within(eventCard()).queryByRole('button', { name: "I'm going" })).toBeNull()
  })

  it('never puts an RSVP or social proof on a listing', async () => {
    await ready()
    const tonight = document.getElementById('soc-tonight')
    await within(tonight).findByText('Winter Lights at the Botanic Gardens')
    expect(within(tonight).queryByRole('button', { name: "I'm going" })).toBeNull()
    expect(within(tonight).queryByText(/going/)).toBeNull()
  })

  it('a listing night normalizes with no friends, count, or RSVP fields', () => {
    const listing = normalizeNight({
      kind: 'listing',
      id: 'l-1',
      title: 'Story time',
      starts_at: '2026-12-20T18:00:00Z',
      attribution_text: 'Listed by the library',
      primary_source_url: 'https://example.invalid/e/1',
    })
    expect(listing.key).toBe('listing:l-1')
    expect(listing.friendsGoing).toBeUndefined()
    expect(listing.goingCount).toBeUndefined()
    expect(listing.viewerRsvpStatus).toBeUndefined()
  })

  it('names up to two followees, then counts the rest', () => {
    const f = (n) => ({ userId: n, displayName: n })
    expect(proofLine(s, [f('Amy')], 1)).toBe('Amy is going')
    expect(proofLine(s, [f('Amy'), f('Bo')], 2)).toBe('Amy and Bo are going')
    expect(proofLine(s, [f('Amy'), f('Bo')], 5)).toBe(
      'Amy, Bo, and 3 more you follow are going',
    )
    expect(proofLine(s, [], 0)).toBe('')
  })

  it('shows the count, not names, when no followee is going', () => {
    const night = normalizeNight({
      kind: 'member_event',
      id: 'e-1',
      title: 'Alley potluck',
      starts_at: '2026-12-20T01:00:00Z',
      going_count: 6,
      friends_going: [],
      friends_going_count: 0,
    })
    render(<SocEventCard night={night} client={null} />)
    expect(screen.getByTestId('event-proof')).toHaveTextContent('6 going')
  })
})

describe('Blocks bind on nights', () => {
  it('a night hosted by a member you block leaves the screen without a refresh', async () => {
    await ready()
    await waitFor(() => expect(eventCard()).not.toBeNull())
    const post = document.querySelector('[data-post-id="post-fixture-1"]')
    fireEvent.click(within(post).getByRole('button', { name: 'More' }))
    fireEvent.click(within(post).getByRole('button', { name: 'Block' }))
    fireEvent.click(within(within(post).getByRole('alertdialog')).getByRole('button', { name: 'Block' }))
    await waitFor(() => expect(eventCard()).toBeNull())
    expect(await screen.findByText(/No nights from your groups yet/)).toBeInTheDocument()
  })
})

describe('RSVP card (night page)', () => {
  it('opens from the card, RSVPs, then cancels with the honest warning', async () => {
    await ready()
    await waitFor(() => expect(eventCard()).not.toBeNull())
    fireEvent.click(within(eventCard()).getByRole('button', { name: 'Details' }))
    const going = await screen.findByRole('button', { name: "I'm going" })
    expect(window.location.search).toBe('?night=event-fixture-1')
    fireEvent.click(going)
    expect(await screen.findByTestId('rsvp-state')).toHaveTextContent("You're going")

    fireEvent.click(screen.getByRole('button', { name: "Can't make it" }))
    const dialog = screen.getByRole('alertdialog')
    expect(
      within(dialog).getByText("If you cancel, you can't RSVP to this night again."),
    ).toBeInTheDocument()
    fireEvent.click(within(dialog).getByRole('button', { name: 'Cancel my RSVP' }))
    await waitFor(() =>
      expect(screen.getByTestId('rsvp-state')).toHaveTextContent(/can't make it/),
    )
    expect(screen.queryByRole('button', { name: "I'm going" })).toBeNull()
  })

  it('an invisible night answers as unavailable, not an error', async () => {
    window.history.replaceState({}, '', '/?night=missing-event')
    render(<SocFeedScreen client={createFixtureFeedClient()} />)
    expect(await screen.findByText('This night is not available to you.')).toBeInTheDocument()
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('a refused RSVP says why and keeps the server state', async () => {
    const base = createFixtureFeedClient()
    const client = {
      ...base,
      rsvpEvent: async () => ({ status: 'refused', reason: 'RSVP has not opened for your standing tier yet' }),
    }
    window.history.replaceState({}, '', '/?night=event-fixture-1')
    render(<SocFeedScreen client={client} />)
    fireEvent.click(await screen.findByRole('button', { name: "I'm going" }))
    expect(await screen.findByText('RSVPs are not open for you yet.')).toBeInTheDocument()
  })
})

describe('Listing detail', () => {
  it('shows attribution and the source link as its only outbound action', async () => {
    await ready()
    const tonight = document.getElementById('soc-tonight')
    fireEvent.click(
      await within(tonight).findByRole('button', {
        name: /Winter Lights at the Botanic Gardens/,
      }),
    )
    const link = await screen.findByRole('link', { name: 'See it on the source' })
    expect(link).toHaveAttribute('href', 'https://example.invalid/listing-fixture-1')
    const detail = document.querySelector('section[data-listing-id]')
    expect(within(detail).getByText('Listed by Denver Botanic Gardens')).toBeInTheDocument()
    expect(within(detail).queryByRole('button', { name: "I'm going" })).toBeNull()
    expect(within(detail).queryByText(/going/)).toBeNull()
  })
})
