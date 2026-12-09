// Prepared by Twistor Holdings LLC.
//
// TW-1824: member-flow tests for the integrated formats — one
// composer with a format choice (quick / update / video), a
// mixed-format feed, TikTok-style repost with follower fan-out,
// follow affordances with a real feed effect, and the local video
// surface. The fan-out and follow proofs run two fixture clients
// over ONE shared fixture backend, so one member's action is
// asserted in another member's served feed, not in local state.
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react'
import SocFeedScreen from '../SocFeedScreen'
import SocVideoScreen from '../SocVideoScreen'
import {
  createFixtureBackend,
  createFixtureFeedClient,
} from '../../../lib/socialFeedClient'
import { FIXTURE_MEMBERS, deriveFormat, normalizePost } from '../../../lib/socialFeed'

const ME_ID = FIXTURE_MEMBERS[0].user_id
const BB_ID = FIXTURE_MEMBERS[2].user_id

function card(container, postId) {
  return container.querySelector(`[data-post-id="${postId}"]`)
}

describe('integrated formats (TW-1824)', () => {
  beforeEach(() => {
    Object.defineProperty(window.navigator, 'clipboard', {
      value: { writeText: vi.fn().mockResolvedValue(undefined) },
      configurable: true,
    })
  })

  it('derives format from shape and normalizes a repost payload', () => {
    const repost = normalizePost({
      id: 'r1',
      author_id: 'u2',
      body: '',
      reposted_by_id: 'u2',
      reposted_by_name: 'Alex Rivera',
      repost_count: 0,
      repost_of: {
        id: 'p1',
        author_id: 'u1',
        body: 'Original words.',
        media_refs: ['https://example.invalid/clips/a.mp4'],
        repost_count: 3,
      },
    })
    expect(repost.format).toBe('video')
    expect(repost.repostOf.id).toBe('p1')
    expect(repost.repostOf.repostCount).toBe(3)
    expect(deriveFormat({ mediaRefs: [], body: 'short', repostOf: null })).toBe(
      'quick',
    )
    expect(
      deriveFormat({ mediaRefs: [], body: 'x'.repeat(300), repostOf: null }),
    ).toBe('update')
  })

  it('renders the mixed-format feed: video playable, quick compact', async () => {
    const view = render(<SocFeedScreen client={createFixtureFeedClient()} />)
    const videoCard = await waitFor(() => {
      const el = card(view.container, 'post-fixture-3')
      expect(el).not.toBeNull()
      return el
    })
    expect(videoCard.dataset.format).toBe('video')
    expect(videoCard.querySelector('video')).not.toBeNull()
    expect(videoCard.querySelector('video').getAttribute('src')).toContain(
      'highland-loop.mp4',
    )
    const quickCard = card(view.container, 'post-fixture-4')
    expect(quickCard.dataset.format).toBe('quick')
    expect(quickCard.className).toContain('soc-card--quick')
  })

  it('composer format choice changes the cap: quick refuses 281 chars', async () => {
    render(<SocFeedScreen client={createFixtureFeedClient()} />)
    await screen.findByText(/LoHi run club is meeting/)
    fireEvent.click(screen.getByRole('button', { name: 'Quick' }))
    const box = screen.getByPlaceholderText('Say it fast...')
    fireEvent.change(box, { target: { value: 'x'.repeat(281) } })
    expect(
      await screen.findByText('Quick posts can be up to 280 characters.'),
    ).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Post' })).toBeDisabled()
    fireEvent.change(box, { target: { value: 'Bridge sprints at dawn.' } })
    expect(screen.getByRole('button', { name: 'Post' })).not.toBeDisabled()
    fireEvent.click(screen.getByRole('button', { name: 'Post' }))
    const newCard = await waitFor(() => {
      const el = document.querySelector('[data-post-id^="post-fixture-new-"]')
      expect(el).not.toBeNull()
      return el
    })
    expect(newCard.dataset.format).toBe('quick')
  })

  it('posts a video through the media-first composer shape', async () => {
    render(<SocFeedScreen client={createFixtureFeedClient()} />)
    await screen.findByText(/LoHi run club is meeting/)
    fireEvent.click(screen.getByRole('button', { name: 'Video' }))
    const postBtn = screen.getByRole('button', { name: 'Post' })
    expect(postBtn).toBeDisabled()
    const input = screen.getByLabelText('Add a video')
    fireEvent.change(input, {
      target: {
        files: [new File(['clip'], 'night-run.mp4', { type: 'video/mp4' })],
      },
    })
    expect(
      await screen.findByText('Video attached: night-run.mp4'),
    ).toBeInTheDocument()
    fireEvent.change(screen.getByPlaceholderText('Tell the story of your clip...'), {
      target: { value: 'Night run through the lights on 16th.' },
    })
    expect(postBtn).not.toBeDisabled()
    fireEvent.click(postBtn)
    const newCard = await waitFor(() => {
      const el = document.querySelector('[data-post-id^="post-fixture-new-"]')
      expect(el).not.toBeNull()
      return el
    })
    expect(newCard.dataset.format).toBe('video')
    expect(newCard.querySelector('video').getAttribute('src')).toContain(
      'night-run.mp4',
    )
  })

  it('fans a repost out to a follower who could not see the original', async () => {
    const backend = createFixtureBackend()
    const meClient = createFixtureFeedClient(backend, ME_ID)
    const bbClient = createFixtureFeedClient(backend, BB_ID)

    // Client level: Blair is in no group and does not follow Alex,
    // so the LoHi group post is not in her feed; it is in mine.
    const bbBefore = await bbClient.fetchFeed()
    expect(bbBefore.map((p) => p.id)).not.toContain('post-fixture-1')
    const myFeed = await meClient.fetchFeed()
    expect(myFeed.map((p) => p.id)).toContain('post-fixture-1')

    // I repost it from my feed UI.
    const myView = render(<SocFeedScreen client={meClient} />)
    const myCard = await waitFor(() => {
      const el = card(myView.container, 'post-fixture-1')
      expect(el).not.toBeNull()
      return el
    })
    fireEvent.click(within(myCard).getByRole('button', { name: /Repost/ }))
    expect(
      await within(myView.container).findByText('You reposted'),
    ).toBeInTheDocument()

    // Blair's feed now carries the repost, chain line and all.
    const bbView = render(<SocFeedScreen client={bbClient} />)
    const chain = await within(bbView.container).findByTestId('repost-chain')
    expect(chain.textContent).toContain('Jordan Reyes reposted')
    const bbFeed = await bbClient.fetchFeed()
    const fanned = bbFeed.find((p) => p.repostOf && p.repostOf.id === 'post-fixture-1')
    expect(fanned).toBeTruthy()
    expect(fanned.repostedByName).toBe('Jordan Reyes')
  })

  it('following a member brings their connections post into the feed', async () => {
    const backend = createFixtureBackend()
    const meClient = createFixtureFeedClient(backend, ME_ID)
    const before = await meClient.fetchFeed()
    expect(before.map((p) => p.id)).not.toContain('post-fixture-5')

    const view = render(<SocFeedScreen client={meClient} />)
    const rail = await within(view.container).findByText('Casey Nguyen')
    const row = rail.closest('li')
    expect(within(row).getByRole('button', { name: 'Follow' })).toBeInTheDocument()
    fireEvent.click(within(row).getByRole('button', { name: 'Follow' }))
    await waitFor(() =>
      expect(
        within(row).getByRole('button', { name: 'Following' }),
      ).toBeInTheDocument(),
    )
    expect(
      await within(view.container).findByText(/Porch session at my place Friday/),
    ).toBeInTheDocument()
  })

  it('follows from a card byline and flips the button state', async () => {
    const view = render(<SocFeedScreen client={createFixtureFeedClient()} />)
    const bbCard = await waitFor(() => {
      const el = card(view.container, 'post-fixture-4')
      expect(el).not.toBeNull()
      return el
    })
    expect(within(bbCard).getByText('Blair Thompson')).toBeInTheDocument()
    fireEvent.click(within(bbCard).getByRole('button', { name: 'Follow' }))
    await waitFor(() =>
      expect(
        within(bbCard).getByRole('button', { name: 'Following' }),
      ).toBeInTheDocument(),
    )
  })

  it('says honestly that reposts are not live when the endpoint is missing', async () => {
    const base = createFixtureFeedClient()
    const notLiveClient = {
      ...base,
      repostPost: async () => ({ status: 'not-live', post: null }),
    }
    const view = render(<SocFeedScreen client={notLiveClient} />)
    const target = await waitFor(() => {
      const el = card(view.container, 'post-fixture-1')
      expect(el).not.toBeNull()
      return el
    })
    fireEvent.click(within(target).getByRole('button', { name: /Repost/ }))
    expect(
      await within(view.container).findByText(/Reposts are not live yet/),
    ).toBeInTheDocument()
  })

  it('shows a members-rail error state, never a silent empty (Rosa nit 2)', async () => {
    const failing = {
      ...createFixtureFeedClient(),
      fetchLocalMembers: async () => {
        throw new Error('directory exploded')
      },
    }
    render(<SocFeedScreen client={failing} />)
    expect(
      await screen.findByText('The local member list did not load. Try again in a bit.'),
    ).toBeInTheDocument()
  })

  it('attaches a photo through uploadMedia and posts it on the card', async () => {
    render(<SocFeedScreen client={createFixtureFeedClient()} />)
    await screen.findByText(/LoHi run club is meeting/)
    fireEvent.change(screen.getByLabelText('Add a photo'), {
      target: {
        files: [new File(['img'], 'porch.png', { type: 'image/png' })],
      },
    })
    expect(await screen.findByText('Photo attached: porch.png')).toBeInTheDocument()
    fireEvent.change(screen.getByPlaceholderText('Share what you are up to...'), {
      target: { value: 'The porch, golden hour.' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Post' }))
    const newCard = await waitFor(() => {
      const el = document.querySelector('[data-post-id^="post-fixture-new-"]')
      expect(el).not.toBeNull()
      return el
    })
    const img = newCard.querySelector('img')
    expect(img).not.toBeNull()
    expect(img.getAttribute('src')).toContain('porch.png')
  })

  it('resolves video byline names on first load, with a follow state (Rosa nit 1)', async () => {
    const view = render(<SocVideoScreen client={createFixtureFeedClient()} />)
    const scroller = await screen.findByTestId('video-scroller')
    const slide = scroller.querySelector(
      '.soc-video__slide[data-post-id="post-fixture-3"]',
    )
    expect(
      await within(slide).findByText('Alex Rivera'),
    ).toBeInTheDocument()
    // The viewer already follows Alex in the fixture graph.
    expect(
      within(slide).getByRole('button', { name: 'Following' }),
    ).toBeInTheDocument()
    expect(view.container.querySelector('.soc-video__follow')).not.toBeNull()
  })

  it('runs the local video surface: slides, rail like, comments', async () => {
    const view = render(<SocVideoScreen client={createFixtureFeedClient()} />)
    const scroller = await screen.findByTestId('video-scroller')
    const slides = scroller.querySelectorAll('.soc-video__slide')
    expect(slides.length).toBe(2)
    expect(slides[0].dataset.postId).toBe('post-fixture-3')
    expect(slides[0].querySelector('video').getAttribute('src')).toContain(
      'highland-loop.mp4',
    )
    const likeBtn = slides[0].querySelector('[data-reaction="like"]')
    fireEvent.click(likeBtn)
    await waitFor(() =>
      expect(
        view.container
          .querySelector('.soc-video__slide')
          .querySelector('[data-reaction="like"]')
          .getAttribute('aria-pressed'),
      ).toBe('true'),
    )
    fireEvent.click(
      within(slides[0]).getByRole('button', { name: /Comment/ }),
    )
    const input = await screen.findByPlaceholderText('Add a comment...')
    fireEvent.change(input, { target: { value: 'That light is unreal.' } })
    fireEvent.click(screen.getByRole('button', { name: 'Reply' }))
    expect(await screen.findByText('That light is unreal.')).toBeInTheDocument()
  })
})
