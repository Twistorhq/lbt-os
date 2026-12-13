// Prepared by Twistor Holdings LLC.
// Founder redesign (Dec 13 2026): surface routing, swipe math, the
// format lenses, and the share link. Pure helpers, no DOM.
import { describe, expect, it } from 'vitest'
import {
  SURFACES,
  composerFormatFor,
  neighbourSurface,
  postShareUrl,
  postsForSurface,
  searchWithSurface,
  socialHref,
  surfaceAtScroll,
  surfaceFromSearch,
  surfaceSections,
} from '../socialSurfaces'

const feed = [
  { id: 'v1', format: 'video' },
  { id: 'q1', format: 'quick' },
  { id: 'u1', format: 'update' },
  { id: 'q2', format: 'quick' },
  { id: 'v2', format: 'video' },
]

describe('surface list', () => {
  it('is reels first, then the text surfaces, then nights', () => {
    expect(SURFACES).toEqual(['reels', 'quick', 'posts', 'nights'])
  })
})

describe('surfaceFromSearch', () => {
  it('reads ?s= when it names a surface', () => {
    expect(surfaceFromSearch('?s=quick', 'reels')).toBe('quick')
    expect(surfaceFromSearch('?post=abc&s=nights', 'reels')).toBe('nights')
  })
  it('falls back on a missing or unknown surface', () => {
    expect(surfaceFromSearch('', 'reels')).toBe('reels')
    expect(surfaceFromSearch('?s=stories', 'reels')).toBe('reels')
    expect(surfaceFromSearch(undefined, 'reels')).toBe('reels')
  })
  it('honours a narrower list (desktop has no reels tab)', () => {
    expect(surfaceFromSearch('?s=reels', 'all', ['all', 'quick'])).toBe('all')
  })
})

describe('searchWithSurface', () => {
  it('writes the surface and keeps other params', () => {
    expect(searchWithSurface('?post=p1', 'quick', 'reels')).toBe('?post=p1&s=quick')
  })
  it('drops the param for the default surface so /social stays canonical', () => {
    expect(searchWithSurface('?s=quick', 'reels', 'reels')).toBe('')
    expect(searchWithSurface('?s=quick&post=p1', 'reels', 'reels')).toBe('?post=p1')
  })
})

describe('swipe math', () => {
  it('moves one surface and clamps at both ends', () => {
    expect(neighbourSurface('reels', 1)).toBe('quick')
    expect(neighbourSurface('reels', -1)).toBe('reels')
    expect(neighbourSurface('nights', 1)).toBe('nights')
    expect(neighbourSurface('posts', -1)).toBe('quick')
  })
  it('settles on the nearest whole panel', () => {
    expect(surfaceAtScroll(0, 390)).toBe('reels')
    expect(surfaceAtScroll(390 * 2 - 100, 390)).toBe('posts')
    expect(surfaceAtScroll(390 * 2 + 150, 390)).toBe('posts')
    expect(surfaceAtScroll(390 * 9, 390)).toBe('nights')
  })
  it('keeps panel 0 before layout', () => {
    expect(surfaceAtScroll(500, 0)).toBe('reels')
  })
})

describe('postsForSurface', () => {
  it('quick is the short-text subset, order kept', () => {
    expect(postsForSurface(feed, 'quick').map((p) => p.id)).toEqual(['q1', 'q2'])
  })
  it('posts is every text and picture post, order kept, no video', () => {
    expect(postsForSurface(feed, 'posts').map((p) => p.id)).toEqual(['q1', 'u1', 'q2'])
  })
  it('reels is video only', () => {
    expect(postsForSurface(feed, 'reels').map((p) => p.id)).toEqual(['v1', 'v2'])
  })
  it('nights carries no posts; all and null pass the feed through', () => {
    expect(postsForSurface(feed, 'nights')).toEqual([])
    expect(postsForSurface(feed, 'all')).toBe(feed)
    expect(postsForSurface(feed, null)).toBe(feed)
  })
  it('never throws on a missing feed', () => {
    expect(postsForSurface(undefined, 'quick')).toEqual([])
  })
})

describe('surfaceSections and composer format', () => {
  it('nights shows the nights reads and no composer or posts', () => {
    expect(surfaceSections('nights')).toEqual({
      composer: false,
      tonight: true,
      memberNights: true,
      groupChips: false,
      posts: false,
    })
  })
  it('the full feed keeps every section it had before the redesign', () => {
    expect(surfaceSections(null)).toEqual({
      composer: true,
      tonight: true,
      memberNights: true,
      groupChips: true,
      posts: true,
    })
  })
  it('quick and posts drop the nights blocks', () => {
    expect(surfaceSections('quick').tonight).toBe(false)
    expect(surfaceSections('posts').memberNights).toBe(false)
  })
  it('starts the composer on the surface format', () => {
    expect(composerFormatFor('quick')).toBe('quick')
    expect(composerFormatFor('posts')).toBe('update')
    expect(composerFormatFor(null)).toBe('update')
  })
})

describe('links keep the build base', () => {
  it('root base', () => {
    expect(socialHref('/social/video', '/')).toBe('/social/video')
  })
  it('GitHub Pages base', () => {
    expect(socialHref('/social/video', '/lbt-os/')).toBe('/lbt-os/social/video')
    expect(socialHref('social', '/lbt-os')).toBe('/lbt-os/social')
  })
  it('share link names the post and keeps the base', () => {
    expect(postShareUrl('https://x.test', 'a b', '/lbt-os/')).toBe(
      'https://x.test/lbt-os/social?post=a%20b',
    )
  })
})
