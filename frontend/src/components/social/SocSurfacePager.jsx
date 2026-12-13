import { useCallback, useEffect, useLayoutEffect, useRef } from 'react'
import { surfaceAtScroll } from '../../lib/socialSurfaces'
import './social.css'
import './social-pager.css'

/**
 * SocSurfacePager (founder redesign, Dec 13 2026): the mobile home's
 * horizontal swipe between surfaces.
 *
 * - A tab row (role="tablist") that also works as the swipe's
 *   visible state: tap a tab, or swipe the panels, and both move.
 *   Arrow keys move between tabs for keyboard and switch users.
 * - Panels sit side by side in a scroll-snap track, and every panel
 *   STAYS MOUNTED with its own vertical scroller, so a member's place
 *   in Reels, Quick, Posts and Nights survives a swipe away and back
 *   without any saved-offset bookkeeping. Off-screen panels are inert
 *   and aria-hidden so focus and screen readers stay on the one in
 *   view.
 * - Video in a panel that leaves the screen is paused; coming back
 *   resumes the clip that is in view, muted, as the reels feed does.
 *   (The reels screen's own observer watches its vertical scroller
 *   only, so a horizontal move would otherwise leave a clip playing
 *   off screen.)
 * - The member's local context chip is in the tab row on every
 *   surface, so "where am I seeing this from" is always visible.
 *
 * The pager owns no data. SocHome passes the panels and the active
 * surface, and keeps the URL (?s=) in step.
 *
 * Prepared by Twistor Holdings LLC
 */

export function pauseMediaIn(el) {
  if (!el) return
  el.querySelectorAll('video').forEach((v) => {
    try {
      v.pause()
    } catch {
      // a media element that cannot pause is not worth an error
    }
  })
}

export function resumeVisibleMediaIn(el) {
  if (!el || typeof el.getBoundingClientRect !== 'function') return
  const box = el.getBoundingClientRect()
  el.querySelectorAll('video').forEach((v) => {
    const r = v.getBoundingClientRect()
    const visible = Math.max(0, Math.min(r.bottom, box.bottom) - Math.max(r.top, box.top))
    if (r.height > 0 && visible / r.height >= 0.6) {
      const played = v.play && v.play()
      if (played && played.catch) played.catch(() => {})
    }
  })
}

export default function SocSurfacePager({
  surfaces,
  active,
  onChange,
  label,
  localLabel,
  // Contained: the pager sits in the page flow (one screen tall)
  // instead of fixed over it, for hosts with their own chrome above
  // (the localhost demo's member switcher).
  contained = false,
}) {
  const trackRef = useRef(null)
  const panelRefs = useRef(new Map())
  const tabRefs = useRef(new Map())
  const settleTimer = useRef(null)
  const programmatic = useRef(false)
  const keys = surfaces.map((x) => x.key)
  const activeIndex = Math.max(0, keys.indexOf(active))

  // Keep the track on the active panel when the surface changes from
  // outside a swipe (a tab tap, the URL, the back button).
  useLayoutEffect(() => {
    const track = trackRef.current
    if (!track) return
    const target = activeIndex * track.clientWidth
    if (Math.abs(track.scrollLeft - target) > 2) {
      programmatic.current = true
      if (typeof track.scrollTo === 'function') track.scrollTo({ left: target, behavior: 'auto' })
      else track.scrollLeft = target
      window.setTimeout(() => {
        programmatic.current = false
      }, 120)
    }
  }, [activeIndex])

  // Media and focus follow the panel in view.
  useEffect(() => {
    panelRefs.current.forEach((el, key) => {
      if (key === active) {
        el.removeAttribute('inert')
        resumeVisibleMediaIn(el)
      } else {
        el.setAttribute('inert', '')
        pauseMediaIn(el)
      }
    })
  }, [active])

  const onScroll = useCallback(() => {
    if (programmatic.current) return
    window.clearTimeout(settleTimer.current)
    settleTimer.current = window.setTimeout(() => {
      const track = trackRef.current
      if (!track) return
      const next = surfaceAtScroll(track.scrollLeft, track.clientWidth, keys)
      if (next !== active) onChange(next, 'swipe')
    }, 90)
  }, [active, keys, onChange])

  useEffect(() => () => window.clearTimeout(settleTimer.current), [])

  // In-page links (#soc-groups, #soc-tonight...) resolve inside the
  // panel they were tapped in. Every text surface is the same screen,
  // so an id can exist once per panel; the browser would jump to the
  // first match, in a panel that is off screen. A target that this
  // panel does not show moves to the surface that does.
  function onClickCapture(event) {
    const link = event.target.closest ? event.target.closest('a[href^="#"]') : null
    if (!link) return
    const id = link.getAttribute('href').slice(1)
    if (!id) return
    const here = panelRefs.current.get(active)
    const find = (el) => {
      if (!el) return null
      for (const node of el.querySelectorAll('[id]')) if (node.id === id) return node
      return null
    }
    let target = find(here)
    if (!target) {
      for (const key of keys) {
        const found = find(panelRefs.current.get(key))
        if (found) {
          target = found
          onChange(key, 'link')
          break
        }
      }
    }
    if (!target) return
    event.preventDefault()
    window.setTimeout(() => {
      if (target.scrollIntoView) target.scrollIntoView({ block: 'start' })
    }, 0)
  }

  function onTabKey(event) {
    let next = null
    if (event.key === 'ArrowRight') next = keys[Math.min(keys.length - 1, activeIndex + 1)]
    if (event.key === 'ArrowLeft') next = keys[Math.max(0, activeIndex - 1)]
    if (event.key === 'Home') next = keys[0]
    if (event.key === 'End') next = keys[keys.length - 1]
    if (!next) return
    event.preventDefault()
    onChange(next, 'key')
    const tab = tabRefs.current.get(next)
    if (tab) tab.focus()
  }

  return (
    <div
      className={contained ? 'soc-pager soc-pager--contained' : 'soc-pager'}
      data-active-surface={active}
    >
      <div className="soc-pager__bar">
        <div className="soc-pager__tabs" role="tablist" aria-label={label} onKeyDown={onTabKey}>
          {surfaces.map((x) => (
            <button
              key={x.key}
              ref={(el) => {
                if (el) tabRefs.current.set(x.key, el)
                else tabRefs.current.delete(x.key)
              }}
              type="button"
              role="tab"
              id={`soc-pager-tab-${x.key}`}
              aria-controls={`soc-pager-panel-${x.key}`}
              aria-selected={x.key === active}
              tabIndex={x.key === active ? 0 : -1}
              title={x.hint}
              className="soc-pager__tab"
              data-surface={x.key}
              onClick={() => onChange(x.key, 'tap')}
            >
              {x.label}
            </button>
          ))}
        </div>
        {localLabel ? (
          <p className="soc-pager__local" data-testid="local-chip">
            {localLabel}
          </p>
        ) : null}
      </div>
      <div
        className="soc-pager__track"
        ref={trackRef}
        onScroll={onScroll}
        onClickCapture={onClickCapture}
        data-testid="pager-track"
      >
        {surfaces.map((x) => (
          <section
            key={x.key}
            ref={(el) => {
              if (el) panelRefs.current.set(x.key, el)
              else panelRefs.current.delete(x.key)
            }}
            id={`soc-pager-panel-${x.key}`}
            role="tabpanel"
            aria-labelledby={`soc-pager-tab-${x.key}`}
            aria-hidden={x.key === active ? undefined : 'true'}
            className={`soc-pager__panel soc-pager__panel--${x.key}`}
            data-surface={x.key}
          >
            {x.render()}
          </section>
        ))}
      </div>
    </div>
  )
}
