/**
 * Social surfaces (founder redesign, Dec 13 2026): the four places a
 * member moves between with a horizontal swipe on mobile, or the tab
 * row on desktop.
 *
 *   reels  - the endless vertical video feed (TikTok shape), the
 *            mobile home
 *   quick  - quick text and quick replies (Threads / Twitter shape)
 *   posts  - longer updates and pictures (Facebook shape)
 *   nights - Tonight listings and nights with your people
 *
 * Every surface reads the SAME feed through the same client; a
 * surface is a lens over a post's derived format (socialFeed
 * deriveFormat), never a second data source. Pure helpers only, so
 * the routing and swipe rules are testable without a DOM.
 *
 * Prepared by Twistor Holdings LLC
 */

export const SURFACES = ['reels', 'quick', 'posts', 'nights']
export const DEFAULT_MOBILE_SURFACE = 'reels'
export const DEFAULT_DESKTOP_SURFACE = 'all'
/** Desktop shows every format in one column by default. */
export const DESKTOP_SURFACES = ['all', 'quick', 'posts', 'nights']
export const SURFACE_PARAM = 's'
export const SURFACE_STORAGE_KEY = 'twistor.social.surface'

/** Same breakpoint the shell uses for its three columns. */
export const DESKTOP_MIN_WIDTH = 1100

export function isSurface(value, list = SURFACES) {
  return typeof value === 'string' && list.includes(value)
}

/**
 * The surface a URL names (?s=quick), or the fallback. Unknown
 * values fall back rather than rendering an empty surface.
 */
export function surfaceFromSearch(search, fallback, list = SURFACES) {
  try {
    const value = new URLSearchParams(search || '').get(SURFACE_PARAM)
    return isSurface(value, list) ? value : fallback
  } catch {
    return fallback
  }
}

/**
 * The search string with ?s= set to the surface, other params
 * (post, night, listing) kept. The default surface is written as no
 * param so the plain /social link stays canonical.
 */
export function searchWithSurface(search, surface, defaultSurface) {
  const params = new URLSearchParams(search || '')
  if (!surface || surface === defaultSurface) params.delete(SURFACE_PARAM)
  else params.set(SURFACE_PARAM, surface)
  const out = params.toString()
  return out ? `?${out}` : ''
}

/** The neighbour surface one swipe away, clamped at the ends. */
export function neighbourSurface(current, direction, list = SURFACES) {
  const i = list.indexOf(current)
  if (i === -1) return list[0]
  const next = Math.min(list.length - 1, Math.max(0, i + direction))
  return list[next]
}

/**
 * Which surface a horizontal scroll position has settled on: the
 * nearest whole panel. Width 0 (not laid out yet) keeps panel 0.
 */
export function surfaceAtScroll(scrollLeft, panelWidth, list = SURFACES) {
  if (!panelWidth || panelWidth <= 0) return list[0]
  const i = Math.round(scrollLeft / panelWidth)
  return list[Math.min(list.length - 1, Math.max(0, i))]
}

/**
 * Lens a feed to a surface. 'all' and unknown surfaces pass the feed
 * through untouched; 'nights' carries no posts (it renders the
 * nights reads instead). Order is never changed: ranking stays the
 * server's.
 *
 * Posts is every text and picture post (the Facebook timeline, which
 * carries short statuses too); Quick is the short-text subset. The
 * split is deliberate: format is DERIVED from a post's shape
 * (deriveFormat), not stored, so a short post written as an Update is
 * served back as 'quick'. A Posts lens of 'update' only would make
 * that post vanish from the surface it was written on.
 */
export function postsForSurface(posts, surface) {
  if (!Array.isArray(posts)) return []
  if (surface === 'quick') return posts.filter((p) => p.format === 'quick')
  if (surface === 'posts') return posts.filter((p) => p.format !== 'video')
  if (surface === 'reels') return posts.filter((p) => p.format === 'video')
  if (surface === 'nights') return []
  return posts
}

/** The build's base path (/ in dev and tests, /lbt-os/ on Pages). */
export function buildBase() {
  try {
    const base = import.meta.env?.BASE_URL
    return typeof base === 'string' && base ? base : '/'
  } catch {
    return '/'
  }
}

/**
 * An in-app href that keeps the build's base, so a plain <a> (which
 * the router's basename does not reach) never leaves the app.
 * socialHref('/social/video', '/lbt-os/') -> '/lbt-os/social/video'.
 */
export function socialHref(path, base = buildBase()) {
  const b = base.endsWith('/') ? base.slice(0, -1) : base
  const p = path.startsWith('/') ? path : `/${path}`
  return `${b}${p}`
}

/** The share link for a post: the home with ?post=, base kept. */
export function postShareUrl(origin, postId, base = buildBase()) {
  return `${origin}${socialHref('/social', base)}?post=${encodeURIComponent(postId)}`
}

/** The composer's starting format on each surface. */
export function composerFormatFor(surface) {
  if (surface === 'quick') return 'quick'
  if (surface === 'reels') return 'video'
  return 'update'
}

/** Which blocks of the feed screen a surface shows. */
export function surfaceSections(surface) {
  const nights = surface === 'nights'
  const all = !surface || surface === 'all'
  return {
    composer: !nights,
    tonight: nights || all,
    memberNights: nights || all,
    groupChips: !nights,
    posts: !nights,
  }
}
