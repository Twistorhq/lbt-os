import { useCallback, useEffect, useMemo, useState } from 'react'
import SocScreen from './SocScreen'
import SocComposer from './SocComposer'
import SocPostCard from './SocPostCard'
import SocNotificationsPanel from './SocNotificationsPanel'
import { fill, getStrings } from './strings'
import { liveFeedClient } from '../../lib/socialFeedClient'
import './social.css'

/**
 * SocFeedScreen (TW-1823): the Social home surface — a scrollable
 * card feed like the founder directed (Dec 9, 2026): composer on
 * top, post cards with like / comment / share, a notifications
 * bell, group entry points, and the nights-out listings rail, all
 * inside the TW-652 SocScreen shell and the --soc-* tokens.
 *
 * Data arrives through the TW-1823 client contract
 * (lib/socialFeedClient). Callers may inject a different client,
 * which is how tests and previews use the fixture-backed client;
 * the default is always the live contract, and a failed or
 * off-contract response renders the error state with a retry,
 * never fixture data.
 *
 * Prepared by Twistor Holdings LLC
 */
export default function SocFeedScreen({ locale = 'en', client = liveFeedClient }) {
  const s = getStrings(locale).feed
  const [state, setState] = useState({ status: 'loading' })
  const [me, setMe] = useState(null)
  const [groups, setGroups] = useState([])
  const [listings, setListings] = useState([])
  const [posts, setPosts] = useState([])
  const [groupFilter, setGroupFilter] = useState(null)
  const [notifState, setNotifState] = useState({ status: 'loading', notifications: [] })
  const [notifOpen, setNotifOpen] = useState(false)

  const loadFeed = useCallback(
    async (filter) => {
      const feed = await client.fetchFeed({ groupId: filter })
      setPosts(feed)
    },
    [client],
  )

  const load = useCallback(async () => {
    setState({ status: 'loading' })
    try {
      const [feed, profile, groupList, listingList] = await Promise.all([
        client.fetchFeed({ groupId: null }),
        client.fetchMyProfile().catch(() => null),
        client.fetchGroups().catch(() => []),
        client.fetchListings().catch(() => []),
      ])
      setPosts(feed)
      setMe(profile)
      setGroups(groupList || [])
      setListings(listingList || [])
      setState({ status: 'ready' })
    } catch {
      setState({ status: 'error' })
    }
  }, [client])

  useEffect(() => {
    let live = true
    ;(async () => {
      try {
        const [feed, profile, groupList, listingList] = await Promise.all([
          client.fetchFeed({ groupId: null }),
          client.fetchMyProfile().catch(() => null),
          client.fetchGroups().catch(() => []),
          client.fetchListings().catch(() => []),
        ])
        if (!live) return
        setPosts(feed)
        setMe(profile)
        setGroups(groupList || [])
        setListings(listingList || [])
        setState({ status: 'ready' })
      } catch {
        if (live) setState({ status: 'error' })
      }
      try {
        const notifs = await client.fetchNotifications()
        if (live) setNotifState(notifs)
      } catch {
        // A failed inbox read is an error state, never a fake
        // true-empty inbox (Rosa TW-1823 finding 2).
        if (live) setNotifState({ status: 'error', notifications: [] })
      }
    })()
    return () => {
      live = false
    }
  }, [client])

  const groupNameById = useMemo(() => {
    const map = new Map()
    for (const g of groups) map.set(g.id, g.name)
    return map
  }, [groups])

  const unreadCount =
    notifState.status === 'ready'
      ? notifState.notifications.filter((n) => !n.read).length
      : 0

  async function handlePost({ body, groupId }) {
    const post = await client.createPost({ body, groupId })
    if (!groupId || groupFilter === groupId) {
      setPosts((prev) => [post, ...prev])
    }
    if (groupFilter && groupId !== groupFilter) {
      await loadFeed(groupFilter)
    }
  }

  async function selectFilter(next) {
    setGroupFilter(next)
    try {
      await loadFeed(next)
    } catch {
      setState({ status: 'error' })
    }
  }

  function handlePostUpdated(updated) {
    setPosts((prev) => prev.map((p) => (p.id === updated.id ? updated : p)))
  }

  async function handleJoin(groupId) {
    try {
      const updated = await client.joinGroup(groupId)
      if (updated) setGroups(updated)
    } catch {
      // Join failures keep the current list; the member can retry.
    }
  }

  async function handleMarkAllRead() {
    if (!client.markAllNotificationsRead) return
    try {
      setNotifState(await client.markAllNotificationsRead())
    } catch {
      // Leave the unread state as-is on failure.
    }
  }

  const myGroups = groups.filter((g) => g.viewerMembershipStatus === 'active')
  const discoverGroups = groups.filter((g) => g.viewerMembershipStatus !== 'active')

  return (
    <SocScreen title={s.title}>
      <div className="soc-feed__toolbar">
        <button
          type="button"
          className="soc-btn soc-btn--text soc-feed__bell"
          aria-label={s.notifications}
          aria-expanded={notifOpen}
          onClick={() => setNotifOpen((v) => !v)}
        >
          {s.notifications}
          {unreadCount > 0 ? (
            <span className="soc-feed__badge" data-testid="notif-badge">
              {unreadCount}
            </span>
          ) : null}
        </button>
      </div>

      {notifOpen ? (
        <SocNotificationsPanel
          locale={locale}
          state={notifState}
          onClose={() => setNotifOpen(false)}
          onMarkAllRead={handleMarkAllRead}
        />
      ) : null}

      {state.status === 'loading' ? (
        <p className="soc-body" role="status">
          {s.loading}
        </p>
      ) : null}

      {state.status === 'error' ? (
        <section aria-labelledby="soc-feed-error-title">
          <h2 id="soc-feed-error-title" className="soc-section-title">
            {s.errorTitle}
          </h2>
          <p className="soc-body">{s.errorBody}</p>
          <button type="button" className="soc-btn soc-btn--primary" onClick={load}>
            {s.retry}
          </button>
        </section>
      ) : null}

      {state.status === 'ready' ? (
        <div>
          <SocComposer locale={locale} groups={groups} onPost={handlePost} />

          {myGroups.length > 0 ? (
            <div className="soc-feed__chips" role="group" aria-label={s.groupsTitle}>
              <button
                type="button"
                className="soc-chip soc-chip--filter"
                aria-pressed={groupFilter === null}
                onClick={() => selectFilter(null)}
              >
                {s.metroTag}
              </button>
              {myGroups.map((g) => (
                <button
                  key={g.id}
                  type="button"
                  className="soc-chip soc-chip--filter"
                  aria-pressed={groupFilter === g.id}
                  onClick={() => selectFilter(g.id)}
                >
                  {g.name}
                </button>
              ))}
            </div>
          ) : null}

          {posts.length === 0 ? (
            <section className="soc-feed__empty">
              <h2 className="soc-section-title">{s.emptyTitle}</h2>
              <p className="soc-body">{s.emptyBody}</p>
            </section>
          ) : (
            <div className="soc-feed__list">
              {posts.map((post) => (
                <SocPostCard
                  key={post.id}
                  locale={locale}
                  post={post}
                  me={me}
                  groupName={post.groupId ? groupNameById.get(post.groupId) : null}
                  client={client}
                  onPostUpdated={handlePostUpdated}
                />
              ))}
            </div>
          )}

          {groups.length > 0 ? (
            <section className="soc-feed__rail" aria-label={s.groupsTitle}>
              <h2 className="soc-section-title">{s.groupsTitle}</h2>
              <ul className="soc-feed__groups">
                {groups.map((g) => (
                  <li key={g.id} className="soc-group-row">
                    <div>
                      <p className="soc-group-row__name">{g.name}</p>
                      <p className="soc-group-row__meta">
                        {fill(s.memberCount, { count: g.memberCount })}
                        {g.bandLabel ? ` · ${g.bandLabel}` : ''}
                      </p>
                      {g.description ? (
                        <p className="soc-group-row__desc">{g.description}</p>
                      ) : null}
                    </div>
                    {g.viewerMembershipStatus === 'active' ? (
                      <span className="soc-chip">{s.joined}</span>
                    ) : g.viewerMembershipStatus === 'pending' ||
                      g.viewerMembershipStatus === 'invited' ? (
                      <span className="soc-chip">{s.requested}</span>
                    ) : (
                      <button
                        type="button"
                        className="soc-btn soc-btn--primary"
                        onClick={() => handleJoin(g.id)}
                      >
                        {s.join}
                      </button>
                    )}
                  </li>
                ))}
              </ul>
              {discoverGroups.length > 0 ? (
                <p className="soc-body">{s.groupsDiscover}</p>
              ) : null}
            </section>
          ) : null}

          <section className="soc-feed__rail" aria-label={s.nightsTitle}>
            <h2 className="soc-section-title">{s.nightsTitle}</h2>
            {listings.length === 0 ? (
              <p className="soc-body">{s.nightsEmpty}</p>
            ) : (
              <ul className="soc-feed__nights">
                {listings.map((l) => (
                  <li key={l.id} className="soc-night-row">
                    <p className="soc-night-row__title">{l.title}</p>
                    <p className="soc-night-row__meta">
                      {[l.venueName, l.neighborhood || l.city, l.bandLabel]
                        .filter(Boolean)
                        .join(' · ')}
                    </p>
                    {l.attributionText ? (
                      <p className="soc-night-row__attribution">{l.attributionText}</p>
                    ) : null}
                    {l.sourceUrl ? (
                      <a
                        className="soc-night-row__link"
                        href={l.sourceUrl}
                        target="_blank"
                        rel="noreferrer"
                      >
                        {l.venueName || l.title}
                      </a>
                    ) : null}
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      ) : null}
    </SocScreen>
  )
}
