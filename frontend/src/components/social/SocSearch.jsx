import { useEffect, useId, useRef, useState } from 'react'
import { fill, getStrings } from './strings'
import { formatListingWhen } from './SocTonightRow'
import SocAvatar from './SocAvatar'
import { placeLabel } from './SocEventCard'
import './social.css'

const DEBOUNCE_MS = 250
const MIN_CHARS = 2

/**
 * SocSearch (TW-1828): the top-bar search, now real. It calls the
 * session-gated GET /social/search through the injected client and
 * shows one dropdown grouped People / Groups / Nights.
 *
 * Every result does a real thing, nothing is decorative:
 * - a person: Follow / Following, the same follows contract the
 *   rails use (onFollow re-reads the public profile);
 * - a group: Join (or the Joined / Requested state), the same join
 *   route the groups rail uses;
 * - a night: opens the listing's own source page, attribution shown.
 *
 * Keyboard: Up / Down move through results, Enter runs the result's
 * action, Escape closes. States stay distinct: idle (under two
 * characters), loading, error, and a true empty result.
 *
 * Prepared by Twistor Holdings LLC
 */
export default function SocSearch({ locale = 'en', client = null, onFollow, onJoin }) {
  const s = getStrings(locale).feed
  const listId = useId()
  const [query, setQuery] = useState('')
  const [state, setState] = useState({ status: 'idle' })
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(-1)
  const [note, setNote] = useState(null)
  const seq = useRef(0)
  const rootRef = useRef(null)

  const canSearch = Boolean(client && typeof client.searchSocial === 'function')

  useEffect(() => {
    const q = query.trim()
    if (!canSearch || q.length < MIN_CHARS) {
      setState({ status: 'idle' })
      return undefined
    }
    const mine = (seq.current += 1)
    setState({ status: 'loading' })
    const timer = setTimeout(async () => {
      const result = await client.searchSocial(q)
      if (mine === seq.current) {
        setState(result)
        setActive(-1)
      }
    }, DEBOUNCE_MS)
    return () => clearTimeout(timer)
  }, [query, client, canSearch])

  useEffect(() => {
    function onDoc(e) {
      if (rootRef.current && !rootRef.current.contains(e.target)) setOpen(false)
    }
    document.addEventListener('mousedown', onDoc)
    return () => document.removeEventListener('mousedown', onDoc)
  }, [])

  const ready = state.status === 'ready'
  const items = ready
    ? [
        ...state.people.map((p) => ({ kind: 'person', key: `p-${p.userId}`, data: p })),
        ...state.groups.map((g) => ({ kind: 'group', key: `g-${g.id}`, data: g })),
        ...state.nights.map((n) => ({ kind: 'night', key: `n-${n.id}`, data: n })),
      ]
    : []

  async function runAction(item) {
    setNote(null)
    try {
      if (item.kind === 'person' && onFollow) {
        const updated = await onFollow(item.data)
        if (updated && ready) {
          setState((prev) => ({
            ...prev,
            people: prev.people.map((p) => (p.userId === updated.userId ? updated : p)),
          }))
        }
      } else if (item.kind === 'group' && onJoin) {
        const groups = await onJoin(item.data.id)
        if (Array.isArray(groups) && ready) {
          const byId = new Map(groups.map((g) => [g.id, g]))
          setState((prev) => ({
            ...prev,
            groups: prev.groups.map((g) => byId.get(g.id) || g),
          }))
        }
      } else if (item.kind === 'night' && item.data.sourceUrl) {
        window.open(item.data.sourceUrl, '_blank', 'noopener,noreferrer')
      }
    } catch {
      setNote(s.actionFailed)
    }
  }

  function onKeyDown(e) {
    if (e.key === 'Escape') {
      setOpen(false)
      return
    }
    if (!items.length) return
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      setOpen(true)
      setActive((i) => (i + 1) % items.length)
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      setOpen(true)
      setActive((i) => (i <= 0 ? items.length - 1 : i - 1))
    } else if (e.key === 'Enter' && active >= 0) {
      e.preventDefault()
      runAction(items[active])
    }
  }

  function optionId(i) {
    return `${listId}-opt-${i}`
  }

  function groupState(g) {
    if (g.viewerMembershipStatus === 'active') return s.joined
    if (g.viewerMembershipStatus === 'pending' || g.viewerMembershipStatus === 'invited') {
      return s.requested
    }
    return null
  }

  let index = -1
  function renderItem(item) {
    index += 1
    const i = index
    const isActive = i === active
    const common = {
      id: optionId(i),
      role: 'option',
      'aria-selected': isActive,
      className: isActive
        ? 'soc-search__option soc-search__option--active'
        : 'soc-search__option',
      onMouseEnter: () => setActive(i),
    }
    if (item.kind === 'person') {
      const p = item.data
      return (
        <li key={item.key} {...common}>
          <SocAvatar name={p.displayName} avatarRef={p.avatarRef} className="soc-card__avatar" />
          <span className="soc-search__main">
            <span className="soc-search__name">{p.displayName}</span>
            <span className="soc-search__meta">
              {[
                p.homeMetro ? fill(s.shellMetroLine, { metro: placeLabel(p.homeMetro) }) : '',
                fill(s.memberFollowers, { count: p.followerCount }),
              ]
                .filter(Boolean)
                .join(' · ')}
            </span>
            {p.bio ? <span className="soc-search__attribution">{p.bio}</span> : null}
          </span>
          <button
            type="button"
            tabIndex={-1}
            className={p.viewerFollowing ? 'soc-btn soc-btn--secondary soc-btn--sm' : 'soc-btn soc-btn--primary soc-btn--sm'}
            aria-pressed={p.viewerFollowing === true}
            onClick={() => runAction(item)}
          >
            {p.viewerFollowing ? s.following : s.follow}
          </button>
        </li>
      )
    }
    if (item.kind === 'group') {
      const g = item.data
      const stateLabel = groupState(g)
      return (
        <li key={item.key} {...common}>
          <span className="soc-search__main">
            <span className="soc-search__name">{g.name}</span>
            <span className="soc-search__meta">
              {fill(s.memberCount, { count: g.memberCount })}
              {g.bandLabel ? ` · ${g.bandLabel}` : ''}
            </span>
          </span>
          {stateLabel ? (
            <span className="soc-chip">{stateLabel}</span>
          ) : (
            <button
              type="button"
              tabIndex={-1}
              className="soc-btn soc-btn--primary soc-btn--sm"
              onClick={() => runAction(item)}
            >
              {s.join}
            </button>
          )}
        </li>
      )
    }
    const n = item.data
    return (
      <li key={item.key} {...common}>
        <span className="soc-search__main">
          {n.sourceUrl ? (
            <a
              className="soc-search__name soc-search__link"
              href={n.sourceUrl}
              target="_blank"
              rel="noreferrer"
              tabIndex={-1}
            >
              {n.title}
            </a>
          ) : (
            <span className="soc-search__name">{n.title}</span>
          )}
          <span className="soc-search__meta">
            {[formatListingWhen(n.startsAt, locale), n.venueName, n.neighborhood || n.city]
              .filter(Boolean)
              .join(' · ')}
          </span>
          {n.attributionText ? (
            <span className="soc-search__attribution">{n.attributionText}</span>
          ) : null}
        </span>
      </li>
    )
  }

  const showPanel = open && query.trim().length >= MIN_CHARS

  return (
    <div className="soc-topbar__search" role="search" ref={rootRef}>
      <span className="soc-topbar__search-icon" aria-hidden="true">
        <svg
          className="soc-topbar__icon"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.7"
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <circle cx="11" cy="11" r="6.4" />
          <path d="m15.8 15.8 4.6 4.6" />
        </svg>
      </span>
      <input
        type="search"
        className="soc-topbar__search-input"
        placeholder={s.shellSearchPlaceholder}
        aria-label={s.shellSearchLabel}
        role="combobox"
        aria-expanded={showPanel}
        aria-controls={listId}
        aria-autocomplete="list"
        aria-activedescendant={showPanel && active >= 0 ? optionId(active) : undefined}
        value={query}
        disabled={!canSearch}
        onChange={(e) => {
          setQuery(e.target.value)
          setOpen(true)
        }}
        onFocus={() => setOpen(true)}
        onKeyDown={onKeyDown}
      />
      {showPanel ? (
        <div className="soc-search__panel" data-testid="search-panel">
          {state.status === 'loading' ? (
            <p className="soc-search__state" role="status">
              {s.searchLoading}
            </p>
          ) : null}
          {state.status === 'error' ? (
            <p className="soc-search__state" role="alert">
              {s.searchError}
            </p>
          ) : null}
          {ready && items.length === 0 ? (
            <p className="soc-search__state" role="status">
              {fill(s.searchEmpty, { query: query.trim() })}
            </p>
          ) : null}
          {ready && items.length > 0 ? (
            <ul id={listId} role="listbox" aria-label={s.shellSearchLabel} className="soc-search__list">
              {state.people.length > 0 ? (
                <li role="presentation" className="soc-search__group">
                  {s.searchPeople}
                </li>
              ) : null}
              {items.filter((it) => it.kind === 'person').map(renderItem)}
              {state.groups.length > 0 ? (
                <li role="presentation" className="soc-search__group">
                  {s.searchGroups}
                </li>
              ) : null}
              {items.filter((it) => it.kind === 'group').map(renderItem)}
              {state.nights.length > 0 ? (
                <li role="presentation" className="soc-search__group">
                  {s.searchNights}
                </li>
              ) : null}
              {items.filter((it) => it.kind === 'night').map(renderItem)}
            </ul>
          ) : null}
          {note ? (
            <p className="soc-search__state" role="alert">
              {note}
            </p>
          ) : null}
        </div>
      ) : null}
    </div>
  )
}
