// Prepared by Twistor Holdings LLC.
//
// TW-1828 finish (TW-1827 follow-up): video playback identity is the
// FEED ENTRY. An original and its fan-out repost share a post id; each
// must play, pause, and report on its own. jsdom has no
// IntersectionObserver or media playback, so both are stubbed here and
// the observer callback is driven by hand.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, render, screen, waitFor } from '@testing-library/react'
import SocVideoScreen from '../SocVideoScreen'
import { normalizePost } from '../../../lib/socialFeed'

const CLIP = 'https://media.example.invalid/ride.mp4'
const base = {
  id: 'post-video-1',
  author_id: 'u-deshawn',
  group_id: null,
  post_type: 'update',
  body: 'Night ride.',
  media_refs: [CLIP],
  visibility: 'metro',
  audience_scope: 'group',
  created_at: '2026-12-09T18:00:00Z',
  reaction_counts: { like: 1, congrats: 0, celebrate: 0 },
  viewer_reactions: [],
  comment_count: 0,
  repost_count: 1,
  viewer_reposted: false,
}

let observerCallback = null

class FakeObserver {
  constructor(cb) {
    observerCallback = cb
  }
  observe() {}
  disconnect() {}
}

describe('SocVideoScreen playback identity (TW-1828 finish)', () => {
  beforeEach(() => {
    observerCallback = null
    vi.stubGlobal('IntersectionObserver', FakeObserver)
    vi.spyOn(window.HTMLMediaElement.prototype, 'play').mockImplementation(function play() {
      this.dataset.state = 'playing'
      return Promise.resolve()
    })
    vi.spyOn(window.HTMLMediaElement.prototype, 'pause').mockImplementation(function pause() {
      this.dataset.state = 'paused'
    })
  })

  afterEach(() => {
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  it('keys each entry separately and plays only the one on screen', async () => {
    const fanout = normalizePost({ ...base, reposted_by_id: 'u-maya', repost_id: 'r-1' })
    const original = normalizePost(base)
    const client = {
      fetchVideoFeed: async () => [fanout, original],
      fetchMyProfile: async () => ({ userId: 'u-tomas', displayName: 'Tomas' }),
    }
    render(<SocVideoScreen client={client} />)
    await waitFor(() =>
      expect(document.querySelectorAll('.soc-video__slide')).toHaveLength(2),
    )
    const slides = [...document.querySelectorAll('.soc-video__slide')]
    expect(slides.map((s) => s.dataset.postId)).toEqual(['post-video-1', 'post-video-1'])
    const keys = slides.map((s) => s.dataset.entryKey)
    expect(new Set(keys).size).toBe(2)
    await waitFor(() => expect(observerCallback).not.toBeNull())

    const videos = slides.map((s) => s.querySelector('video'))
    act(() => {
      observerCallback([
        { target: slides[0], isIntersecting: true, intersectionRatio: 1 },
        { target: slides[1], isIntersecting: false, intersectionRatio: 0 },
      ])
    })
    expect(videos[0].dataset.state).toBe('playing')
    expect(videos[1].dataset.state).toBe('paused')
    expect(screen.getByTestId('active-slide')).toHaveTextContent(keys[0])

    act(() => {
      observerCallback([
        { target: slides[0], isIntersecting: false, intersectionRatio: 0 },
        { target: slides[1], isIntersecting: true, intersectionRatio: 1 },
      ])
    })
    expect(videos[0].dataset.state).toBe('paused')
    expect(videos[1].dataset.state).toBe('playing')
    expect(screen.getByTestId('active-slide')).toHaveTextContent(keys[1])
  })
})
