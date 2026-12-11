import { useState } from 'react'
import SocAvatar, { initialsOf } from './SocAvatar'
import { fill, getStrings } from './strings'
import SocSearch from './SocSearch'
import { useSocialTheme } from '../../lib/socialTheme'
import './social.css'
import { appPath } from '../../lib/appPath'

export { initialsOf }

/**
 * SocShell (TW-1826): the Twistor Social desktop shell.
 *
 * The founder's layout model is the familiar three-column social
 * home (top bar, left rail, center column, right rail); the
 * expression is ours end to end: Arroz con Leche paper (or the
 * graphite night theme, TW-1828), light blue actions, Fraunces wordmark, hand-drawn stroke iconography, and
 * Social's own regions in the slots other products give to ads and
 * stories (the safety net sits where sponsored content would).
 *
 * The shell is chrome only. It owns no feed logic: SocFeedScreen
 * passes the center column and the two rails in, plus the member
 * and the notifications state the top bar bell reflects. Below the
 * desktop breakpoint the grid collapses to the single column the
 * member surfaces were built for, center first, rails after.
 *
 * Search is real (TW-1828): SocSearch calls GET /social/search and
 * every result carries a working action. The theme toggle (TW-1828)
 * sits beside the bell: light or dark, saved per member, first visit
 * following the device setting.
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
  sun: (
    <>
      <circle cx="12" cy="12" r="4" />
      <path d="M12 2.8v2.4M12 18.8v2.4M2.8 12h2.4M18.8 12h2.4M5.5 5.5l1.7 1.7M16.8 16.8l1.7 1.7M5.5 18.5l1.7-1.7M16.8 7.2l1.7-1.7" />
    </>
  ),
  moon: <path d="M20 14.6A8.2 8.2 0 1 1 9.4 3.8a6.6 6.6 0 0 0 10.6 10.8Z" />,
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
  client = null,
  onFollow,
  onJoin,
  children,
}) {
  const s = getStrings(locale).feed
  const [menuOpen, setMenuOpen] = useState(false)
  const [theme, setTheme] = useSocialTheme()
  const dark = theme === 'dark'

  const navItems = [
    { key: 'feed', label: s.feedTab, href: appPath('/social'), icon: ICONS.feed, current: true },
    { key: 'video', label: s.videoTab, href: appPath('/social/video'), icon: ICONS.video },
    { key: 'nights', label: s.shellNavNights, href: '#soc-tonight', icon: ICONS.nights },
    { key: 'groups', label: s.groupsTitle, href: '#soc-groups', icon: ICONS.groups },
    { key: 'safety', label: s.shellNavSafety, href: '#soc-safety', icon: ICONS.safety },
  ]

  return (
    <div className="soc-shell">
      <header className="soc-topbar">
        <div className="soc-topbar__brand">
          <a className="soc-topbar__wordmark" href={appPath('/social')}>
            <Mark />
            <span className="soc-topbar__name">
              Twistor <span className="soc-topbar__name-accent">Social</span>
            </span>
          </a>
          <SocSearch
            locale={locale}
            client={client}
            onFollow={onFollow}
            onJoin={onJoin}
          />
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
            className="soc-topbar__bell soc-topbar__theme"
            aria-label={s.themeToggleLabel}
            aria-pressed={dark}
            title={dark ? s.themeLight : s.themeDark}
            data-testid="theme-toggle"
            onClick={() => setTheme(dark ? 'light' : 'dark')}
          >
            <Icon>{dark ? ICONS.sun : ICONS.moon}</Icon>
          </button>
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
                <a href={appPath('/social')} onClick={() => setMenuOpen(false)}>
                  {s.feedTab}
                </a>
                <a href={appPath('/social/video')} onClick={() => setMenuOpen(false)}>
                  {s.videoTitle}
                </a>
                <button
                  type="button"
                  className="soc-topbar__menu-item"
                  aria-pressed={dark}
                  onClick={() => setTheme(dark ? 'light' : 'dark')}
                >
                  {dark ? s.themeLight : s.themeDark}
                </button>
                {/* Items marked data-closes-menu (panel openers) close the
                    menu on tap; the avatar editor's controls do not. */}
                <div
                  className="soc-topbar__menu-extra"
                  onClick={(e) => {
                    if (e.target.closest && e.target.closest('[data-closes-menu]')) {
                      setMenuOpen(false)
                    }
                  }}
                >
                  {accountMenuExtra}
                </div>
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
