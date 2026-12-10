import { useState } from 'react'
import SocAvatar, { initialsOf } from './SocAvatar'
import { fill, getStrings } from './strings'
import './social.css'

export { initialsOf }

/**
 * SocShell (TW-1826): the Twistor Social desktop shell.
 *
 * The founder's layout model is the familiar three-column social
 * home (top bar, left rail, center column, right rail); the
 * expression is ours end to end: Arroz con Leche paper, Indigo Deep
 * structure, Fraunces wordmark, hand-drawn stroke iconography, and
 * Social's own regions in the slots other products give to ads and
 * stories (the safety net sits where sponsored content would).
 *
 * The shell is chrome only. It owns no feed logic: SocFeedScreen
 * passes the center column and the two rails in, plus the member
 * and the notifications state the top bar bell reflects. Below the
 * desktop breakpoint the grid collapses to the single column the
 * member surfaces were built for, center first, rails after.
 *
 * Search is honest chrome: there is no member search endpoint yet
 * (named on TW-1826), so submitting the field says so and points at
 * the local directory instead of pretending to search.
 *
 * Prepared by Twistor Holdings LLC
 */

function Mark() {
  // The night mark: a crescent over a single star, drawn for
  // Twistor Social. Social is the night-out product; the mark is
  // the moon the safety net works under.
  return (
    <svg className="soc-topbar__mark" viewBox="0 0 32 32" aria-hidden="true">
      <path
        d="M21.5 19.5A9.5 9.5 0 1 1 12.5 4.5a7.6 7.6 0 0 0 9 15Z"
        fill="currentColor"
      />
      <circle cx="23.5" cy="6.5" r="1.9" fill="currentColor" />
    </svg>
  )
}

function Icon({ children }) {
  return (
    <svg
      className="soc-topbar__icon"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {children}
    </svg>
  )
}

const ICONS = {
  feed: (
    <>
      <path d="M4 11.2 12 4l8 7.2" />
      <path d="M6.4 9.6V20h11.2V9.6" />
      <path d="M10.4 20v-5.2h3.2V20" />
    </>
  ),
  video: (
    <>
      <rect x="3" y="6" width="18" height="12" rx="3" />
      <path d="M10.4 9.6 15.4 12l-5 2.4Z" />
    </>
  ),
  nights: (
    <path d="M20 14.6A8.2 8.2 0 1 1 9.4 3.8a6.6 6.6 0 0 0 10.6 10.8Z" />
  ),
  groups: (
    <>
      <circle cx="9" cy="9" r="3.2" />
      <path d="M3.4 19.2c.6-3.1 2.9-4.7 5.6-4.7s5 1.6 5.6 4.7" />
      <circle cx="17.2" cy="10" r="2.6" />
      <path d="M16.2 14.8c2.2.2 3.8 1.6 4.3 4" />
    </>
  ),
  safety: (
    <>
      <path d="M12 3l7 2.4V11c0 4.6-2.9 7.8-7 9.6C7.9 18.8 5 15.6 5 11V5.4Z" />
      <path d="m9.2 11.6 2.1 2.1 4.3-4.4" />
    </>
  ),
  bell: (
    <>
      <path d="M18 15.4V11a6 6 0 1 0-12 0v4.4L4.6 18.8h14.8Z" />
      <path d="M10.2 21a2 2 0 0 0 3.6 0" />
    </>
  ),
  search: (
    <>
      <circle cx="11" cy="11" r="6.4" />
      <path d="m15.8 15.8 4.6 4.6" />
    </>
  ),
}

export default function SocShell({
  locale = 'en',
  me = null,
  unreadCount = 0,
  notifOpen = false,
  onToggleNotifs,
  overlay = null,
  accountMenuExtra = null,
  leftRail = null,
  rightRail = null,
  children,
}) {
  const s = getStrings(locale).feed
  const [searchNote, setSearchNote] = useState(false)
  const [menuOpen, setMenuOpen] = useState(false)

  const navItems = [
    { key: 'feed', label: s.feedTab, href: '/social', icon: ICONS.feed, current: true },
    { key: 'video', label: s.videoTab, href: '/social/video', icon: ICONS.video },
    { key: 'nights', label: s.shellNavNights, href: '#soc-tonight', icon: ICONS.nights },
    { key: 'groups', label: s.groupsTitle, href: '#soc-groups', icon: ICONS.groups },
    { key: 'safety', label: s.shellNavSafety, href: '#soc-safety', icon: ICONS.safety },
  ]

  return (
    <div className="soc-shell">
      <header className="soc-topbar">
        <div className="soc-topbar__brand">
          <a className="soc-topbar__wordmark" href="/social">
            <Mark />
            <span className="soc-topbar__name">
              Twistor <span className="soc-topbar__name-accent">Social</span>
            </span>
          </a>
          <form
            className="soc-topbar__search"
            role="search"
            onSubmit={(e) => {
              e.preventDefault()
              setSearchNote(true)
            }}
          >
            <span className="soc-topbar__search-icon">
              <Icon>{ICONS.search}</Icon>
            </span>
            <input
              type="search"
              className="soc-topbar__search-input"
              placeholder={s.shellSearchPlaceholder}
              aria-label={s.shellSearchLabel}
              onChange={() => setSearchNote(false)}
            />
            {searchNote ? (
              <p className="soc-topbar__search-note" role="status">
                {s.shellSearchNote}
              </p>
            ) : null}
          </form>
        </div>

        <nav className="soc-topbar__nav" aria-label={s.title}>
          {navItems.map((item) => (
            <a
              key={item.key}
              className="soc-topbar__nav-item"
              href={item.href}
              aria-current={item.current ? 'page' : undefined}
            >
              <Icon>{item.icon}</Icon>
              <span className="soc-topbar__nav-label">{item.label}</span>
              {item.current ? <span className="soc-topbar__nav-dot" aria-hidden="true" /> : null}
            </a>
          ))}
        </nav>

        <div className="soc-topbar__actions">
          <button
            type="button"
            className="soc-topbar__bell"
            aria-label={s.notifications}
            aria-expanded={notifOpen}
            onClick={onToggleNotifs}
          >
            <Icon>{ICONS.bell}</Icon>
            {unreadCount > 0 ? (
              <span className="soc-feed__badge soc-topbar__badge" data-testid="notif-badge">
                {unreadCount}
              </span>
            ) : null}
          </button>
          <div className="soc-topbar__account">
            <button
              type="button"
              className="soc-topbar__avatar"
              aria-label={s.shellMenuLabel}
              aria-expanded={menuOpen}
              onClick={() => setMenuOpen((v) => !v)}
            >
              <SocAvatar
                name={me ? me.displayName : ''}
                avatarRef={me ? me.avatarRef : null}
                className="soc-topbar__avatar-face"
              />
            </button>
            {menuOpen ? (
              <div className="soc-topbar__menu">
                {me ? (
                  <p className="soc-topbar__menu-head">
                    <span className="soc-topbar__menu-name">{me.displayName}</span>
                    {me.homeMetro ? (
                      <span className="soc-topbar__menu-meta">
                        {fill(s.shellMetroLine, {
                          metro:
                            me.homeMetro.charAt(0).toUpperCase() + me.homeMetro.slice(1),
                        })}
                      </span>
                    ) : null}
                  </p>
                ) : null}
                <a href="/social" onClick={() => setMenuOpen(false)}>
                  {s.feedTab}
                </a>
                <a href="/social/video" onClick={() => setMenuOpen(false)}>
                  {s.videoTitle}
                </a>
                {accountMenuExtra}
              </div>
            ) : null}
          </div>
        </div>
      </header>

      {overlay ? <div className="soc-shell__overlay">{overlay}</div> : null}

      <div className="soc-shell__grid">
        <aside className="soc-shell__rail soc-shell__rail--left">{leftRail}</aside>
        <div className="soc-shell__center">{children}</div>
        <aside className="soc-shell__rail soc-shell__rail--right">{rightRail}</aside>
      </div>
    </div>
  )
}
