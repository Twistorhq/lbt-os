// Prepared by Twistor Holdings LLC.
//
// Founder redesign (Dec 13 2026): the surface lens on the feed screen
// (quick / posts / nights), skeleton loading, optimistic posting, and
// share on the reels rail. The default (no surface) is the feed
// exactly as before; the existing SocFeed suites pin that.
import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import SocFeedScreen from '../SocFeedScreen'
import SocVideoScreen from '../SocVideoScreen'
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

describe('SocFeedScreen surface lens', () => {
  it('quick shows only quick-format cards and starts the composer on Quick', async () => {
    const { client } = countingClient()
    render(<SocFeedScreen client={client} surface="quick" />)
    expect(await screen.findByPlaceholderText('Say it fast...')).toBeInTheDocument()
    const cards = await waitFor(() => {
      const els = document.querySelectorAll('[data-post-id]')
      expect(els.length).toBeGreaterThan(0)
      return els
    })
    for (const el of cards) expect(el.dataset.format).toBe('quick')
  })

  it('posts shows text and picture cards, never video', async () => {
    const { client } = countingClient()
    render(<SocFeedScreen client={client} surface="posts" />)
    await waitFor(() => expect(document.querySelectorAll('[data-post-id]').length).toBeGreaterThan(0))
    for (const el of document.querySelectorAll('[data-post-id]')) {
      expect(el.dataset.format).not.toBe('video')
    }
  })

  it('nights shows the nights reads with no composer and no post cards', async () => {
    const { client } = countingClient()
    render(<SocFeedScreen client={client} surface="nights" />)
    await waitFor(() => expect(screen.queryByTestId('feed-skeleton')).toBeNull())
    expect(screen.queryByPlaceholderText(/Share what you are up to|Say it fast/)).toBeNull()
    expect(document.querySelector('[data-post-id]')).toBeNull()
    expect(document.getElementById('soc-tonight')).not.toBeNull()
  })

  it('renders a surface tab row a host hands in', async () => {
    const { client } = countingClient()
    render(
      <SocFeedScreen
        client={client}
        surfaceTabs={<nav data-testid="host-tabs">tabs</nav>}
      />,
    )
    expect(await screen.findByTestId('host-tabs')).toBeInTheDocument()
  })
})

describe('Reels rail share', () => {
  it('shares a clip with a link that names the post', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined)
    Object.defineProperty(window.navigator, 'clipboard', {
      value: { writeText },
      configurable: true,
    })
    const { client } = countingClient()
    render(<SocVideoScreen client={client} />)
    const slide = await waitFor(() => {
      const el = document.querySelector('.soc-video__slide')
      expect(el).not.toBeNull()
      return el
    })
    fireEvent.click(within(slide).getByRole('button', { name: 'Share' }))
    await waitFor(() => expect(writeText).toHaveBeenCalledTimes(1))
    expect(writeText.mock.calls[0][0]).toMatch(/\/social\?post=/)
  })
})

describe('SocFeedScreen optimistic posting', () => {
  it('shows a pending card at once, then the real card replaces it', async () => {
    let release
    const { client } = countingClient()
    const realCreate = client.createPost
    client.createPost = (args) =>
      new Promise((resolve, reject) => {
        release = () => realCreate(args).then(resolve, reject)
      })
    render(<SocFeedScreen client={client} />)
    const box = await screen.findByPlaceholderText('Share what you are up to...')
    fireEvent.change(box, { target: { value: 'Sunrise hike at Red Rocks' } })
    fireEvent.click(screen.getByRole('button', { name: 'Post' }))
    const pending = await screen.findByTestId('pending-post')
    expect(pending).toHaveTextContent('Sunrise hike at Red Rocks')
    expect(within(pending).queryByRole('button')).toBeNull()
    release()
    await waitFor(() => expect(screen.queryByTestId('pending-post')).toBeNull())
    expect(document.querySelector('[data-post-id^="post-fixture-new-"]')).not.toBeNull()
  })

  it('removes the pending card when the post fails', async () => {
    const { client } = countingClient()
    client.createPost = () => Promise.reject(new Error('held'))
    render(<SocFeedScreen client={client} />)
    const box = await screen.findByPlaceholderText('Share what you are up to...')
    fireEvent.change(box, { target: { value: 'This one fails' } })
    fireEvent.click(screen.getByRole('button', { name: 'Post' }))
    await waitFor(() => expect(screen.queryByTestId('pending-post')).toBeNull())
    expect(document.querySelector('[data-post-id^="post-fixture-new-"]')).toBeNull()
  })

  it('shows skeleton cards with an accessible status while the feed loads', () => {
    const { client } = countingClient()
    client.fetchFeed = () => new Promise(() => {})
    render(<SocFeedScreen client={client} />)
    expect(screen.getByTestId('feed-skeleton')).toBeInTheDocument()
    expect(screen.getByRole('status')).toHaveTextContent('Loading your feed...')
  })
})

