// Prepared by Twistor Holdings LLC.
//
// Founder redesign (Dec 13 2026): member-flow tests for the /social
// home. Mobile (jsdom has no matchMedia, so the home takes its phone
// shape): reels first, swipe surfaces as tabs, place kept per
// surface, URL names the surface, one read per question across the
// mounted surfaces, a write on one surface refreshes the others when
// they come into view, in-page links stay inside the app. Desktop (matchMedia
// stubbed): the three-column shell with the surface tab row.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import SocHome from '../SocHome'
import {
  createFixtureBackend,
  createFixtureFeedClient,
} from '../../../lib/socialFeedClient'
import { FIXTURE_MEMBERS } from '../../../lib/socialFeed'

function countingClient() {
  const raw = createFixtureFeedClient(createFixtureBackend(), FIXTURE_MEMBERS[0].user_id)
  const calls = {}
  const client = {}
  for (const k of Object.keys(raw)) {
    const v = raw[k]
    client[k] =
      typeof v === 'function'
        ? (...a) => {
            calls[k] = (calls[k] || 0) + 1
            return v.apply(raw, a)
          }
        : v
  }
  return { client, calls }
}

const panel = (key) => document.getElementById(`soc-pager-panel-${key}`)
const tab = (key) => screen.getByRole('tab', { name: new RegExp(`^${key}$`, 'i') })

describe('SocHome on a phone', () => {
  beforeEach(() => {
    window.sessionStorage.clear()
  })

  it('opens on Reels with the local context chip and four surface tabs', async () => {
    const { client } = countingClient()
    render(<SocHome client={client} />)
    expect(tab('reels')).toHaveAttribute('aria-selected', 'true')
    expect(screen.getAllByRole('tab').map((t) => t.textContent)).toEqual([
      'Reels',
      'Quick',
      'Posts',
      'Nights',
    ])
    expect(await screen.findByTestId('local-chip')).toHaveTextContent('Local · Denver')
  })

  it('asks each read once across all four mounted surfaces', async () => {
    const { client, calls } = countingClient()
    render(<SocHome client={client} />)
    await waitFor(() => expect(within(panel('quick')).queryByTestId('feed-skeleton')).toBeNull())
    await waitFor(() => expect(within(panel('nights')).queryByTestId('feed-skeleton')).toBeNull())
    expect(calls.fetchFeed).toBe(1)
    expect(calls.fetchMyProfile).toBe(1)
    expect(calls.fetchGroups).toBe(1)
    expect(calls.fetchNights).toBe(1)
    expect(calls.fetchVideoFeed || 0).toBe(0)
  })

  it('tapping a tab moves the surface, names it in the URL, and makes only it interactive', async () => {
    const { client } = countingClient()
    render(<SocHome client={client} />)
    fireEvent.click(tab('posts'))
    expect(tab('posts')).toHaveAttribute('aria-selected', 'true')
    expect(window.location.search).toBe('?s=posts')
    expect(panel('posts')).not.toHaveAttribute('inert')
    expect(panel('reels')).toHaveAttribute('inert')
    expect(panel('reels')).toHaveAttribute('aria-hidden', 'true')
    fireEvent.click(tab('reels'))
    expect(window.location.search).toBe('')
  })

  it('arrow keys move between surfaces', async () => {
    const { client } = countingClient()
    render(<SocHome client={client} />)
    fireEvent.keyDown(tab('reels'), { key: 'ArrowRight' })
    expect(tab('quick')).toHaveAttribute('aria-selected', 'true')
    fireEvent.keyDown(tab('quick'), { key: 'End' })
    expect(tab('nights')).toHaveAttribute('aria-selected', 'true')
  })

  it('keeps every surface mounted, so a scrolled surface keeps its place', async () => {
    const { client } = countingClient()
    render(<SocHome client={client} />)
    fireEvent.click(tab('quick'))
    await within(panel('quick')).findAllByRole('article')
    panel('quick').scrollTop = 300
    fireEvent.click(tab('nights'))
    fireEvent.click(tab('quick'))
    expect(panel('quick').scrollTop).toBe(300)
  })

  it('an in-page link to a block this surface hides moves to the surface that shows it', async () => {
    const { client } = countingClient()
    render(<SocHome client={client} />)
    fireEvent.click(tab('posts'))
    await within(panel('posts')).findAllByRole('article')
    const link = panel('posts').querySelector('a[href="#soc-tonight"]')
    expect(link).not.toBeNull()
    fireEvent.click(link)
    expect(tab('nights')).toHaveAttribute('aria-selected', 'true')
  })

  it('gives every composer its own label target (no duplicate ids)', async () => {
    const { client } = countingClient()
    render(<SocHome client={client} />)
    await within(panel('quick')).findByPlaceholderText('Say it fast...')
    const ids = [...document.querySelectorAll('textarea[id]')].map((t) => t.id)
    expect(new Set(ids).size).toBe(ids.length)
  })

  it('opens on the surface the URL names', async () => {
    window.history.replaceState({}, '', '/social?s=nights')
    const { client } = countingClient()
    render(<SocHome client={client} />)
    expect(tab('nights')).toHaveAttribute('aria-selected', 'true')
  })

  it('a night detail link opens on the Nights surface', async () => {
    window.history.replaceState({}, '', '/social?night=evt-1')
    const { client } = countingClient()
    render(<SocHome client={client} />)
    expect(tab('nights')).toHaveAttribute('aria-selected', 'true')
  })

  it('Quick starts the composer on Quick; Nights has no composer', async () => {
    const { client } = countingClient()
    render(<SocHome client={client} />)
    expect(await within(panel('quick')).findByPlaceholderText('Say it fast...')).toBeInTheDocument()
    await waitFor(() =>
      expect(within(panel('nights')).queryByTestId('feed-skeleton')).toBeNull(),
    )
    expect(within(panel('nights')).queryByPlaceholderText(/Share what you are up to|Say it fast/)).toBeNull()
  })

  it('a post on Quick refreshes Posts the next time it comes into view', async () => {
    const { client, calls } = countingClient()
    render(<SocHome client={client} />)
    fireEvent.click(tab('quick'))
    const box = await within(panel('quick')).findByPlaceholderText('Say it fast...')
    fireEvent.change(box, { target: { value: 'Pickup run at Sloan Lake, 6pm' } })
    fireEvent.click(within(panel('quick')).getByRole('button', { name: 'Post' }))
    await waitFor(() =>
      expect(within(panel('quick')).getByText(/Sloan Lake/)).toBeInTheDocument(),
    )
    const before = calls.fetchFeed
    fireEvent.click(tab('posts'))
    await waitFor(() => expect(calls.fetchFeed).toBeGreaterThan(before))
    expect(await within(panel('posts')).findByText(/Sloan Lake/)).toBeInTheDocument()
  })
})

describe('SocHome on desktop', () => {
  const realMatchMedia = window.matchMedia
  beforeEach(() => {
    window.matchMedia = vi.fn().mockImplementation((q) => ({
      matches: /min-width/.test(q),
      media: q,
      addEventListener: () => {},
      removeEventListener: () => {},
    }))
  })
  afterEach(() => {
    window.matchMedia = realMatchMedia
  })

  it('keeps the three-column shell and adds the surface tab row', async () => {
    const { client } = countingClient()
    render(<SocHome client={client} />)
    const tabs = await screen.findByTestId('surface-tabs')
    expect(within(tabs).getAllByRole('button').map((b) => b.textContent)).toEqual([
      'Everything',
      'Quick',
      'Posts',
      'Nights',
    ])
    expect(within(tabs).getByRole('link', { name: 'Reels' })).toHaveAttribute(
      'href',
      '/social/video',
    )
    expect(screen.queryByRole('tablist')).toBeNull()
    expect(document.querySelector('.soc-shell__rail--right')).not.toBeNull()
  })

  it('the Nights tab shows nights and hides the composer', async () => {
    const { client } = countingClient()
    render(<SocHome client={client} />)
    const tabs = await screen.findByTestId('surface-tabs')
    await screen.findByPlaceholderText('Share what you are up to...')
    fireEvent.click(within(tabs).getByRole('button', { name: 'Nights' }))
    expect(window.location.search).toBe('?s=nights')
    expect(screen.queryByPlaceholderText('Share what you are up to...')).toBeNull()
  })
})
