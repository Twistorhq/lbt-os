import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import SocFeedScreen from './SocFeedScreen'
import SocVideoScreen from './SocVideoScreen'
import SocSurfacePager from './SocSurfacePager'
import { fill } from './strings'
import { getSurfaceStrings, metroLabel } from './surfaceStrings'
import { liveFeedClient } from '../../lib/socialFeedClient'
import { withReadCache } from '../../lib/socialReadCache'
import {
  DEFAULT_DESKTOP_SURFACE,
  DEFAULT_MOBILE_SURFACE,
  DESKTOP_MIN_WIDTH,
  DESKTOP_SURFACES,
  SURFACES,
  SURFACE_STORAGE_KEY,
  searchWithSurface,
  socialHref,
  surfaceFromSearch,
} from '../../lib/socialSurfaces'
import './social.css'
import './social-pager.css'
import './social-surfaces.css'

/**
 * SocHome (founder redesign, Dec 13 2026): the /social route.
 *
 * Phone (below the shell's 1100px desktop breakpoint): the home is
 * the endless vertical reels feed, full-bleed. Swiping left or right
 * moves to Quick (quick text and replies), Posts (updates and
 * pictures) and Nights (Tonight and nights with your people). Every
 * surface stays mounted, so the member's place in each survives a
 * swipe away and back. ?s=quick (etc) names the surface, so a link,
 * a refresh, or the back button lands where the member was.
 *
 * Desktop: the existing three-column shell (navigation, feed, local
 * rail) with dark mode, plus a surface tab row in the center column
 * (Everything, Quick, Posts, Nights, and Reels on its own page).
 *
 * Both form factors read through ONE client wrapped in the read cache,
 * so the four mounted surfaces ask the network once, not four times.
 * When the member posts, reposts, follows, joins, blocks or RSVPs on
 * one surface, the others are refreshed the next time they come into
 * view (their scroll restarts at the top, by design, so the new
 * content is what they see). Likes and comments do not refresh other
 * surfaces; the post card that changed updates in place.
 *
 * Every surface is the same screen the route served before (the feed
 * screen, the video screen) through the same client contract: no new
 * endpoint, no fixture data in the live path.
 *
 * Prepared by Twistor Holdings LLC
 */

// Writes that change what another surface would show.
export const REFRESHING_WRITES = new Set([
  'createPost',
  'repostPost',
  'undoRepost',
  'followMember',
  'unfollowMember',
  'joinGroup',
  'blockMember',
  'rsvpEvent',
  'withdrawRsvp',
])

function readSession() {
  try {
    const v = window.sessionStorage.getItem(SURFACE_STORAGE_KEY)
    return SURFACES.includes(v) ? v : null
  } catch {
    return null
  }
}

function writeSession(surface) {
  try {
    window.sessionStorage.setItem(SURFACE_STORAGE_KEY, surface)
  } catch {
    // session-only memory is a convenience
  }
}

function isDesktopNow() {
  try {
    return window.matchMedia(`(min-width: ${DESKTOP_MIN_WIDTH}px)`).matches
  } catch {
    return false
  }
}

export function useIsDesktop() {
  const [desktop, setDesktop] = useState(isDesktopNow)
  useEffect(() => {
    let mq
    try {
      mq = window.matchMedia(`(min-width: ${DESKTOP_MIN_WIDTH}px)`)
    } catch {
      return undefined
    }
    const onChange = () => setDesktop(mq.matches)
    if (mq.addEventListener) mq.addEventListener('change', onChange)
    else if (mq.addListener) mq.addListener(onChange)
    return () => {
      if (mq.removeEventListener) mq.removeEventListener('change', onChange)
      else if (mq.removeListener) mq.removeListener(onChange)
    }
  }, [])
  return desktop
}

function initialSurface(list, fallback) {
  let search = ''
  try {
    search = window.location.search
  } catch {
    search = ''
  }
  const fromUrl = surfaceFromSearch(search, null, list)
  if (fromUrl) return fromUrl
  // A detail link (?night= / ?listing=) belongs to the nights surface.
  if (/[?&](night|listing)=/.test(search) && list.includes('nights')) return 'nights'
  const saved = readSession()
  return saved && list.includes(saved) ? saved : fallback
}

function replaceSurfaceInUrl(surface, defaultSurface) {
  try {
    const url = new URL(window.location.href)
    const next = `${url.pathname}${searchWithSurface(url.search, surface, defaultSurface)}${url.hash}`
    window.history.replaceState(window.history.state, '', next)
  } catch {
    // the surface still changes without a URL
  }
}

export default function SocHome({ locale = 'en', client = liveFeedClient, contained = false }) {
  const desktop = useIsDesktop()
  const ss = getSurfaceStrings(locale)
  const cached = useMemo(() => {
    const c = withReadCache(client)
    // The live video feed IS the metro feed filtered to video
    // (socialFeedClient fetchVideoFeed). Route it through the cached
    // feed read so reels and the text surfaces share one GET /feed.
    if (c.fetchFeed && c.fetchVideoFeed) {
      c.fetchVideoFeed = () =>
        c.fetchFeed({ groupId: null }).then((feed) => feed.filter((p) => p.format === 'video'))
    }
    return c
  }, [client])
  const [metro, setMetro] = useState(null)

  useEffect(() => {
    let live = true
    if (cached.fetchMyProfile) {
      cached
        .fetchMyProfile()
        .then((p) => {
          if (live && p) setMetro(metroLabel(p.homeMetro))
        })
        .catch(() => {})
    }
    return () => {
      live = false
    }
  }, [cached])

  const localLabel = metro ? fill(ss.localChip, { metro }) : ss.localChipUnknown

  if (desktop) {
    return <DesktopHome locale={locale} client={cached} ss={ss} />
  }
  return (
    <MobileHome
      locale={locale}
      client={cached}
      ss={ss}
      localLabel={localLabel}
      contained={contained}
    />
  )
}

function MobileHome({ locale, client, ss, localLabel, contained }) {
  const [surface, setSurface] = useState(() =>
    initialSurface(SURFACES, DEFAULT_MOBILE_SURFACE),
  )
  const [epochs, setEpochs] = useState({ reels: 0, quick: 0, posts: 0, nights: 0 })
  const stale = useRef(new Set())
  const surfaceRef = useRef(surface)
  surfaceRef.current = surface

  // A content-changing write marks the surfaces not in view as stale.
  useEffect(() => {
    if (!client.readCache) return undefined
    return client.readCache.subscribe((method) => {
      if (!REFRESHING_WRITES.has(method)) return
      for (const key of SURFACES) {
        if (key !== surfaceRef.current) stale.current.add(key)
      }
    })
  }, [client])

  const change = useCallback((next) => {
    if (!SURFACES.includes(next)) return
    if (stale.current.has(next)) {
      stale.current.delete(next)
      setEpochs((prev) => ({ ...prev, [next]: prev[next] + 1 }))
    }
    setSurface(next)
    writeSession(next)
    replaceSurfaceInUrl(next, DEFAULT_MOBILE_SURFACE)
  }, [])

  useEffect(() => {
    function onPop() {
      const next = surfaceFromSearch(window.location.search, null, SURFACES)
      if (next) setSurface(next)
    }
    window.addEventListener('popstate', onPop)
    return () => window.removeEventListener('popstate', onPop)
  }, [])

  const panels = [
    {
      key: 'reels',
      label: ss.reels,
      hint: ss.reelsHint,
      render: () => <SocVideoScreen key={`reels-${epochs.reels}`} locale={locale} client={client} />,
    },
    ...['quick', 'posts', 'nights'].map((key) => ({
      key,
      label: ss[key],
      hint: ss[`${key}Hint`],
      render: () => (
        <SocFeedScreen
          key={`${key}-${epochs[key]}`}
          locale={locale}
          client={client}
          surface={key}
        />
      ),
    })),
  ]

  return (
    <SocSurfacePager
      surfaces={panels}
      active={surface}
      onChange={change}
      label={ss.pagerLabel}
      localLabel={localLabel}
      contained={contained}
    />
  )
}

function DesktopHome({ locale, client, ss }) {
  const [surface, setSurface] = useState(() =>
    initialSurface(DESKTOP_SURFACES, DEFAULT_DESKTOP_SURFACE),
  )

  const [scrollTo, setScrollTo] = useState(null)

  function change(next) {
    setSurface(next)
    replaceSurfaceInUrl(next, DEFAULT_DESKTOP_SURFACE)
  }

  // The shell's in-page links (#soc-tonight, #soc-nights) point at
  // blocks a narrowed surface may hide. Rather than a dead jump, the
  // link widens the column back to Everything and then scrolls.
  function onClickCapture(event) {
    const link = event.target.closest ? event.target.closest('a[href^="#"]') : null
    if (!link) return
    const id = link.getAttribute('href').slice(1)
    if (!id || document.getElementById(id) || surface === 'all') return
    event.preventDefault()
    change('all')
    setScrollTo(id)
  }

  useEffect(() => {
    if (!scrollTo) return
    const el = document.getElementById(scrollTo)
    if (el && el.scrollIntoView) el.scrollIntoView({ block: 'start' })
    setScrollTo(null)
  }, [scrollTo, surface])

  const tabs = (
    <nav className="soc-home-tabs" aria-label={ss.pagerLabel} data-testid="surface-tabs">
      {DESKTOP_SURFACES.map((key) => (
        <button
          key={key}
          type="button"
          className="soc-chip soc-chip--filter"
          aria-pressed={surface === key}
          data-surface={key}
          title={key === 'all' ? undefined : ss[`${key}Hint`]}
          onClick={() => change(key)}
        >
          {ss[key]}
        </button>
      ))}
      <a className="soc-chip soc-chip--filter" href={socialHref('/social/video')} title={ss.reelsHint}>
        {ss.reels}
      </a>
    </nav>
  )

  return (
    <div className="soc-home" onClickCapture={onClickCapture}>
      <SocFeedScreen
        locale={locale}
        client={client}
        surface={surface === 'all' ? null : surface}
        surfaceTabs={tabs}
      />
    </div>
  )
}
