import { useCallback, useEffect, useMemo, useState } from 'react'
import SocScreen from './SocScreen'
import SocShell from './SocShell'
import SocAvatar from './SocAvatar'
import SocAvatarEditor from './SocAvatarEditor'
import SocComposer from './SocComposer'
import SocPostCard from './SocPostCard'
import SocNotificationsPanel from './SocNotificationsPanel'
import SocTonightRow, { formatListingWhen } from './SocTonightRow'
import SocSafetyCard from './SocSafetyCard'
import SocEventCard, { placeLabel } from './SocEventCard'
import SocNightPage from './SocNightPage'
import SocListingPage from './SocListingPage'
import SocAppealsPanel from './SocAppealsPanel'
import SocProfileEditPanel from './SocProfileEditPanel'
import { fill, getStrings } from './strings'
import SocFeedSkeleton, { SocPendingPost } from './SocFeedSkeleton'
import { getSurfaceStrings } from './surfaceStrings'
import {
  composerFormatFor,
  postsForSurface,
  surfaceSections,
} from '../../lib/socialSurfaces'
import { feedEntryKey } from '../../lib/socialFeed'
import { liveFeedClient } from '../../lib/socialFeedClient'
import { bindThemeMember } from '../../lib/socialTheme'
import './social.css'

/**
 * SocFeedScreen (TW-1823, integrated formats TW-1824, desktop
 * shell TW-1826): the Social home surface — one scrollable feed
 * receiving every format the member can post (quick, update,
 * video), post cards with like / comment / share / repost, a
 * notifications bell, group entry points, a local members rail
 * with follow buttons, and the nights-out listings rail, inside
 * the TW-652 SocScreen shell and the --soc-* tokens. The video tab
 * crosses to the dedicated local video surface; it is the same app
 * and the same posts.
 *
 * TW-1826 wraps the surface in SocShell: a top bar and, at desktop
 * widths, left and right rails. The rails are the same sections
 * this screen always carried (groups, local members, nights) —
 * same state, same handlers, relocated, never forked — plus the
 * member card, the Tonight row in the center column, and the
 * safety card. Below the desktop breakpoint the shell stacks to
 * the single column, center first.
 *
 * TW-1827: feed entries key on feedEntryKey, not the post id. The
 * TW-1824 fan-out serves the root post annotated with its
 * reposter, so an original and a repost of it can share one feed;
 * keyed by post id alone the two cards collided (duplicate React
 * key, state bleeding between them). The demo entry mounts this
 * same screen, so the shell and this fix reach the founder's
 * localhost window unchanged.
 *
 * Data arrives through the client contract (lib/socialFeedClient).
 * Callers may inject a different client, which is how tests and
 * previews use the fixture-backed client; the default is always
 * the live contract, and a failed or off-contract response renders
 * the error state with a retry, never fixture data. Profiles and
 * the member directory ride the TW-1824 proposed contracts: while
 * they are not live, names stay generic and the rail says so.
 *
 * Prepared by Twistor Holdings LLC
 */
function viewFromUrl() {
  try {
    const q = new URLSearchParams(window.location.search)
    if (q.get('night')) return { kind: 'night', id: q.get('night') }
    if (q.get('listing')) return { kind: 'listing', id: q.get('listing') }
  } catch {
    // no URL in this environment
  }
  return { kind: 'feed', id: null }
}

function pushUrl(param, value) {
  try {
    const url = new URL(window.location.href)
    for (const k of ['night', 'listing', 'post']) url.searchParams.delete(k)
    if (param) url.searchParams.set(param, value)
    window.history.pushState({}, '', url)
  } catch {
    // history is a convenience; the view state still changes
  }
}

export default function SocFeedScreen({
  locale = 'en',
  client = liveFeedClient,
  // Founder redesign (Dec 13 2026): which surface lens this screen
  // shows ('quick' | 'posts' | 'nights'; null or 'all' is the full
  // feed exactly as before), and the surface tab row SocHome hands
  // in for the desktop center column.
  surface = null,
  surfaceTabs = null,
}) {
  const s = getStrings(locale).feed
  const ss = getSurfaceStrings(locale)
  const sections = surfaceSections(surface)
  // Posts sent but not yet answered (optimistic posting).
  const [pending, setPending] = useState([])
  const [state, setState] = useState({ status: 'loading' })
  const [me, setMe] = useState(null)
  const [groups, setGroups] = useState([])
  const [listings, setListings] = useState([])
  const [posts, setPosts] = useState([])
  const [profiles, setProfiles] = useState({})
  const [membersState, setMembersState] = useState({
    status: 'loading',
    members: [],
  })
  const [railNote, setRailNote] = useState(null)
  const [groupFilter, setGroupFilter] = useState(null)
  const [notifState, setNotifState] = useState({ status: 'loading', notifications: [] })
  const [notifOpen, setNotifOpen] = useState(false)
  const [notifNote, setNotifNote] = useState(null)
  const [groupNote, setGroupNote] = useState(null)
  // TW-1828: a shared link (/social?post=<id>) pins that post on top.
  const [shared, setShared] = useState({ status: 'none', post: null })
  // TW-1828 finish: the nights composite read (member events and
  // listings, sibling kinds), the in-app detail view the URL names
  // (?night=<event id> or ?listing=<listing id>), and the account
  // panels (profile edit, appeals) the account menu opens.
  const [nightsState, setNightsState] = useState({ status: 'loading', nights: [] })
  const [view, setView] = useState(() => viewFromUrl())
  const [panel, setPanel] = useState(null)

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

  const loadProfiles = useCallback(
    async (feed) => {
      if (!client.fetchProfile) return
      const ids = [
        ...new Set(
          feed.flatMap((p) => {
            const entryIds = [p.authorId]
            if (p.repostOf) entryIds.push(p.repostOf.authorId)
            // A fan-out entry's chain line names its reposter;
            // resolve that profile too, not just authors (TW-1827).
            if (p.repostedById) entryIds.push(p.repostedById)
            return entryIds
          }),
        ),
      ]
      const found = {}
      await Promise.all(
        ids.map(async (id) => {
          try {
            const res = await client.fetchProfile(id)
            if (res.status === 'ready' && res.profile) {
              found[id] = res.profile
            }
          } catch {
            // A failed profile read leaves the generic label.
          }
        }),
      )
      setProfiles((prev) => ({ ...prev, ...found }))
    },
    [client],
  )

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
        if (profile && profile.userId) {
          bindThemeMember(profile.userId)
          // The member card's follow counts come from the member's own
          // public profile read (ProfileOut carries none). A failed read
          // leaves the counts off; the card never invents them.
          if (client.fetchProfile) {
            client
              .fetchProfile(profile.userId)
              .then((res) => {
                if (live && res && res.status === 'ready' && res.profile) {
                  setMe((prev) =>
                    prev && prev.userId === profile.userId
                      ? {
                          ...prev,
                          followerCount: res.profile.followerCount,
                          followingCount: res.profile.followingCount,
                        }
                      : prev,
                  )
                }
              })
              .catch(() => {})
          }
        }
        setGroups(groupList || [])
        setListings(listingList || [])
        setState({ status: 'ready' })
        loadProfiles(feed)
      } catch {
        if (live) setState({ status: 'error' })
      }
      if (client.fetchLocalMembers) {
        try {
          const members = await client.fetchLocalMembers()
          if (live) {
            setMembersState(members)
            if (members.status === 'ready') {
              setProfiles((prev) => {
                const next = { ...prev }
                for (const m of members.members) next[m.userId] = m
                return next
              })
            }
          }
        } catch {
          if (live) setMembersState({ status: 'error', members: [] })
        }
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

  const loadShared = useCallback(
    async (postId) => {
      if (!postId || !client.fetchPost) return
      setShared({ status: 'loading', post: null })
      try {
        setShared(await client.fetchPost(postId))
      } catch {
        setShared({ status: 'error', post: null })
      }
    },
    [client],
  )

  useEffect(() => {
    let postId = null
    try {
      postId = new URLSearchParams(window.location.search).get('post')
    } catch {
      postId = null
    }
    loadShared(postId)
  }, [loadShared])

  const loadNights = useCallback(async () => {
    if (!client.fetchNights) {
      setNightsState({ status: 'unsupported', nights: [] })
      return
    }
    try {
      setNightsState({ status: 'ready', nights: await client.fetchNights() })
    } catch {
      setNightsState({ status: 'error', nights: [] })
    }
  }, [client])

  useEffect(() => {
    loadNights()
  }, [loadNights])

  useEffect(() => {
    function onPop() {
      setView(viewFromUrl())
    }
    window.addEventListener('popstate', onPop)
    return () => window.removeEventListener('popstate', onPop)
  }, [])

  function openNight(id) {
    pushUrl('night', id)
    setView({ kind: 'night', id })
  }

  function openListing(id) {
    pushUrl('listing', id)
    setView({ kind: 'listing', id })
  }

  function backToFeed() {
    pushUrl(null)
    setView({ kind: 'feed', id: null })
  }

  function openNotification(n) {
    // Tapping a notification lands on its object: the post itself.
    setNotifOpen(false)
    pushUrl('post', n.postId)
    setView({ kind: 'feed', id: null })
    loadShared(n.postId)
  }

  function handleProfileSaved(saved) {
    if (!saved) return
    setMe((prev) => ({ ...(prev || {}), ...saved }))
  }

  const memberNights =
    nightsState.status === 'ready'
      ? nightsState.nights.filter((n) => n.kind === 'member_event')
      : []
  const tonightListings =
    nightsState.status === 'ready'
      ? nightsState.nights
          .filter((n) => n.kind === 'listing')
          .map((n) => ({
            id: n.id,
            title: n.title,
            startsAt: n.startsAt,
            venueName: n.venueLabel,
            city: n.city,
            neighborhood: n.neighborhood,
            bandLabel: n.bandLabel,
            attributionText: n.attributionText,
            sourceUrl: n.sourceUrl,
          }))
      : listings

  const groupNameById = useMemo(() => {
    const map = new Map()
    for (const g of groups) map.set(g.id, g.name)
    return map
  }, [groups])

  const unreadCount =
    notifState.status === 'ready'
      ? notifState.notifications.filter((n) => !n.read).length
      : 0

  async function handlePost({ body, groupId, mediaRefs = [] }) {
    // Optimistic: the member sees their post at once as a pending
    // card (no actions, no fake id). The server's post replaces it
    // when createPost resolves; a failure removes it and the error
    // still reaches the composer, which shows its own message.
    const showsHere = !groupId || groupFilter === groupId
    const pendingId = `pending:${Date.now()}:${Math.random().toString(36).slice(2)}`
    if (showsHere) {
      setPending((prev) => [{ pendingId, body, groupId, mediaRefs }, ...prev])
    }
    let post
    try {
      post = await client.createPost({ body, groupId, mediaRefs })
    } finally {
      setPending((prev) => prev.filter((p) => p.pendingId !== pendingId))
    }
    if (showsHere) {
      setPosts((prev) => [post, ...prev])
    }
    if (groupFilter && groupId !== groupFilter) {
      await loadFeed(groupFilter)
    }
  }

  function handleReposted(repost) {
    // A repost is a metro post by the viewer: it belongs at the top
    // of the unfiltered feed, exactly where the fan-out puts it on
    // every follower's timeline. Dedupe is by entry, not post id:
    // the original may already be in the feed, and the viewer's
    // repost of it is a second entry, not a duplicate (TW-1827).
    if (!groupFilter) {
      setPosts((prev) =>
        prev.some((p) => feedEntryKey(p) === feedEntryKey(repost))
          ? prev
          : [repost, ...prev],
      )
    }
  }

  async function handleProfileUpdated(profile) {
    if (!profile) return
    setProfiles((prev) => ({ ...prev, [profile.userId]: profile }))
    setMembersState((prev) =>
      prev.status === 'ready'
        ? {
            ...prev,
            members: prev.members.map((m) =>
              m.userId === profile.userId ? profile : m,
            ),
          }
        : prev,
    )
    // Following changes what the feed serves (connections posts,
    // repost fan-out), so the feed reloads behind the new state.
    try {
      await loadFeed(groupFilter)
    } catch {
      // Keep the current feed on a reload failure.
    }
  }

  async function handleAvatarSaved(result) {
    // The editor hands back the avatar call's typed result
    // (TW-1829 §3): the member's profile plus whether the picture
    // actually changed. The picture is their face everywhere: the
    // member card, the top bar, and every byline resolve through
    // `me` and the profiles map, so both move here. The feed
    // reloads only on a real change, which is exactly when the
    // server created the announcement post at the top of it; an
    // identical-bytes save posts nothing and reloads nothing.
    const profile = result && result.profile
    if (!profile) return
    setMe((prev) =>
      prev
        ? {
            ...prev,
            displayName: profile.displayName || prev.displayName,
            bio: profile.bio ?? prev.bio,
            avatarRef: profile.avatarRef,
            homeMetro: profile.homeMetro ?? prev.homeMetro,
          }
        : prev,
    )
    setProfiles((prev) => ({ ...prev, [profile.userId]: profile }))
    if (!result.avatarChanged) return
    try {
      await loadFeed(groupFilter)
    } catch {
      // Keep the current feed on a reload failure.
    }
  }

  async function handleRailFollow(member) {
    const following = member.viewerFollowing === true
    setRailNote(null)
    try {
      const result = following
        ? await client.unfollowMember(member.userId)
        : await client.followMember(member.userId)
      if (result.status === 'not-live') {
        setRailNote(s.followNotLive)
      } else if (result.status === 'ready' && result.profile) {
        await handleProfileUpdated(result.profile)
      }
    } catch {
      setRailNote(s.actionFailed)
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
    setPosts((prev) =>
      prev.map((p) => {
        if (p.id !== updated.id) return p
        // The chain annotation belongs to the entry, not the post
        // (TW-1827). A fan-out entry is the root post annotated
        // with its reposter, and SocPostCard builds its update
        // payloads by spreading the card's own post — so an update
        // issued from any entry for a post must land on every
        // entry for that post while each entry keeps its OWN
        // annotation. Pinning only one way let a fan-out card's
        // payload stamp its reposter onto the original entry,
        // changing that entry's key and recreating the duplicate
        // (Rosa's TW-1827 HOLD). Embed entries take the payload
        // whole: their repostOf embed is part of the update (the
        // repost path bumps the embed's counts through it).
        if (p.repostOf) return updated
        return {
          ...updated,
          repostedById: p.repostedById,
          repostedByName: p.repostedByName,
        }
      }),
    )
    // TW-1828: the pinned shared post takes the same update.
    setShared((prev) =>
      prev.post && prev.post.id === updated.id
        ? {
            ...prev,
            post: prev.post.repostOf
              ? updated
              : {
                  ...updated,
                  repostedById: prev.post.repostedById,
                  repostedByName: prev.post.repostedByName,
                },
          }
        : prev,
    )
  }

  function handleRepostUndone(rootId) {
    // TW-1828: the viewer's own repost entry leaves their timeline,
    // in either shape: a direct repost post (repostOf embed) or a
    // fan-out entry of the root annotated with the viewer (TW-1827).
    const mine = me ? me.userId : null
    setPosts((prev) =>
      prev.filter((p) => {
        if (!mine) return true
        if (p.repostOf) return !(p.repostOf.id === rootId && p.authorId === mine)
        return !(p.id === rootId && p.repostedById === mine)
      }),
    )
  }

  async function handleJoin(groupId) {
    setGroupNote(null)
    try {
      const updated = await client.joinGroup(groupId)
      if (updated) setGroups(updated)
      return updated
    } catch (err) {
      // TW-1828: a failed join says so; the list stays as it was.
      setGroupNote(s.joinFailed)
      throw err
    }
  }

  // The search dropdown's actions ride the same handlers as the
  // rails, so a follow or join from search updates every surface.
  async function handleSearchFollow(member) {
    const result =
      member.viewerFollowing === true
        ? await client.unfollowMember(member.userId)
        : await client.followMember(member.userId)
    if (result && result.status === 'ready' && result.profile) {
      await handleProfileUpdated(result.profile)
      return result.profile
    }
    throw new Error('follow did not resolve')
  }

  async function handleSearchJoin(groupId) {
    return handleJoin(groupId)
  }

  async function handleMarkAllRead() {
    if (!client.markAllNotificationsRead) return
    setNotifNote(null)
    try {
      setNotifState(await client.markAllNotificationsRead())
    } catch {
      setNotifNote(s.actionFailed)
    }
  }

  async function handleMarkRead(notificationId) {
    if (!client.markNotificationRead) return
    setNotifNote(null)
    try {
      setNotifState(await client.markNotificationRead(notificationId))
    } catch {
      setNotifNote(s.actionFailed)
    }
  }

  async function handleBlocked(userId) {
    // A block severs follows both ways and hides the pair from each
    // other; the feed and the directory re-read behind it.
    setPosts((prev) =>
      prev.filter(
        (p) => p.authorId !== userId && (!p.repostOf || p.repostOf.authorId !== userId),
      ),
    )
    setMembersState((prev) =>
      prev.status === 'ready'
        ? { ...prev, members: prev.members.filter((m) => m.userId !== userId) }
        : prev,
    )
    try {
      await loadFeed(groupFilter)
    } catch {
      // keep the filtered feed
    }
    // A block hides nights the blocked member hosts (the server's
    // _can_view_event binds blocks with the host); re-read them so the
    // screen matches without a refresh.
    loadNights()
  }

  // The surface lens: same feed, same order, filtered by format.
  const visiblePosts = postsForSurface(posts, surface || 'all')

  const myGroups = groups.filter((g) => g.viewerMembershipStatus === 'active')
  const discoverGroups = groups.filter((g) => g.viewerMembershipStatus !== 'active')

  // TW-1826 rails: the sections this screen always carried, moved
  // into the shell's columns. Same state, same handlers.
  const leftRail =
    state.status === 'ready' ? (
      <>
        {me ? (
          <section className="soc-member-card" aria-label={me.displayName}>
            <SocAvatar
              name={me.displayName}
              avatarRef={me.avatarRef}
              className="soc-member-card__avatar"
            />
            <p className="soc-member-card__name">{me.displayName}</p>
            {(() => {
              const meta = [
                me.homeMetro
                  ? fill(s.shellMetroLine, {
                      metro:
                        me.homeMetro.charAt(0).toUpperCase() + me.homeMetro.slice(1),
                    })
                  : '',
                typeof me.followerCount === 'number'
                  ? fill(s.memberFollowers, { count: me.followerCount })
                  : '',
                typeof me.followingCount === 'number'
                  ? fill(s.shellFollowingCount, { count: me.followingCount })
                  : '',
              ].filter(Boolean)
              return meta.length > 0 ? (
                <p className="soc-member-card__meta">{meta.join(' · ')}</p>
              ) : null
            })()}
            {me.bio ? <p className="soc-member-card__bio">{me.bio}</p> : null}
            <SocAvatarEditor
              locale={locale}
              me={me}
              client={client}
              onAvatarSaved={handleAvatarSaved}
            />
          </section>
        ) : null}

        <nav className="soc-rail-nav" aria-label={s.shellShortcuts}>
          <h2 className="soc-section-title">{s.shellShortcuts}</h2>
          <ul className="soc-rail-nav__list">
            <li>
              <a href="#soc-people">{s.membersTitle}</a>
            </li>
            <li>
              <a href="#soc-groups">{s.groupsTitle}</a>
            </li>
            <li>
              <a href="/social/video">{s.videoTitle}</a>
            </li>
            <li>
              <a href="#soc-safety">{s.safetyCardTitle}</a>
            </li>
          </ul>
        </nav>

        <section className="soc-feed__rail" id="soc-groups" aria-label={s.groupsTitle}>
          <h2 className="soc-section-title">{s.groupsTitle}</h2>
          {groups.length === 0 ? (
            <p className="soc-body">{s.groupsEmpty}</p>
          ) : (
            <>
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
                      onClick={() => handleJoin(g.id).catch(() => {})}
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
              {groupNote ? (
                <p className="soc-card__share-note" role="alert">
                  {groupNote}
                </p>
              ) : null}
            </>
          )}
        </section>

        <section className="soc-feed__rail" aria-label={s.shellYourNights}>
          <h2 className="soc-section-title">{s.shellYourNights}</h2>
          {listings.length === 0 ? (
            <p className="soc-body">{s.nightsEmpty}</p>
          ) : (
            <ul className="soc-rail-nights">
              {listings.map((l) => (
                <li key={l.id} className="soc-rail-nights__item">
                  {l.sourceUrl ? (
                    <a
                      className="soc-rail-nights__link"
                      href={l.sourceUrl}
                      target="_blank"
                      rel="noreferrer"
                    >
                      {l.title}
                    </a>
                  ) : (
                    <span className="soc-rail-nights__link">{l.title}</span>
                  )}
                  <span className="soc-rail-nights__meta">
                    {[l.venueName, l.neighborhood || l.city]
                      .filter(Boolean)
                      .join(' · ')}
                  </span>
                  {l.attributionText ? (
                    <span className="soc-rail-nights__attribution">
                      {l.attributionText}
                    </span>
                  ) : null}
                </li>
              ))}
            </ul>
          )}
        </section>
      </>
    ) : null

  const rightRail =
    state.status === 'ready' ? (
      <>
        <section className="soc-feed__rail" id="soc-people" aria-label={s.membersTitle}>
          <h2 className="soc-section-title">{s.membersTitle}</h2>
          {membersState.status === 'not-live' ? (
            <p className="soc-body">{s.membersNotLive}</p>
          ) : membersState.status === 'error' ? (
            <p className="soc-body">{s.membersError}</p>
          ) : membersState.status === 'ready' &&
            membersState.members.length === 0 ? (
            <p className="soc-body">{s.membersEmpty}</p>
          ) : (
            <ul className="soc-feed__groups">
              {membersState.members.map((m) => (
                <li key={m.userId} className="soc-group-row">
                  <SocAvatar
                    name={m.displayName}
                    avatarRef={m.avatarRef}
                    className="soc-group-row__avatar"
                  />
                  <div>
                    <p className="soc-group-row__name">{m.displayName}</p>
                    <p className="soc-group-row__meta">
                      {[
                        m.homeMetro
                          ? fill(s.shellMetroLine, { metro: placeLabel(m.homeMetro) })
                          : '',
                        fill(s.memberFollowers, { count: m.followerCount }),
                      ]
                        .filter(Boolean)
                        .join(' · ')}
                    </p>
                    {m.bio ? (
                      <p className="soc-group-row__desc">{m.bio}</p>
                    ) : null}
                  </div>
                  <button
                    type="button"
                    className={
                      m.viewerFollowing
                        ? 'soc-btn soc-btn--text'
                        : 'soc-btn soc-btn--primary'
                    }
                    aria-pressed={m.viewerFollowing === true}
                    onClick={() => handleRailFollow(m)}
                  >
                    {m.viewerFollowing ? s.following : s.follow}
                  </button>
                </li>
              ))}
            </ul>
          )}
          {railNote ? (
            <p className="soc-card__share-note" role="status">
              {railNote}
            </p>
          ) : null}
        </section>

        <section className="soc-feed__rail" aria-label={s.happeningTitle}>
          <h2 className="soc-section-title">{s.happeningTitle}</h2>
          {listings.length === 0 ? (
            <p className="soc-body">{s.happeningEmpty}</p>
          ) : (
            <ul className="soc-feed__nights">
              {listings.map((l) => (
                <li key={l.id} className="soc-night-row">
                  <p className="soc-night-row__title">{l.title}</p>
                  <p className="soc-night-row__meta">
                    {[
                      formatListingWhen(l.startsAt, locale),
                      l.venueName,
                      l.neighborhood || l.city,
                      l.bandLabel,
                    ]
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

        <SocSafetyCard locale={locale} client={client} />
      </>
    ) : null

  return (
    <SocScreen title={s.title} wide themed>
      <SocShell
        locale={locale}
        me={me}
        unreadCount={unreadCount}
        notifOpen={notifOpen}
        onToggleNotifs={() => setNotifOpen((v) => !v)}
        client={client}
        onFollow={handleSearchFollow}
        onJoin={handleSearchJoin}
        accountMenuExtra={
          me ? (
            <>
              <SocAvatarEditor
                locale={locale}
                me={me}
                client={client}
                onAvatarSaved={handleAvatarSaved}
              />
              {client.saveMyProfile ? (
                <button
                  type="button"
                  className="soc-topbar__menu-item"
                  data-action="open-profile-edit"
                  data-closes-menu="true"
                  onClick={() => {
                    setNotifOpen(false)
                    setPanel('profile')
                  }}
                >
                  {s.profileEditTitle}
                </button>
              ) : null}
              {client.fetchMyModeration ? (
                <button
                  type="button"
                  className="soc-topbar__menu-item"
                  data-action="open-appeals"
                  data-closes-menu="true"
                  onClick={() => {
                    setNotifOpen(false)
                    setPanel('appeals')
                  }}
                >
                  {s.appealsTitle}
                </button>
              ) : null}
            </>
          ) : null
        }
        overlay={
          notifOpen ? (
            <SocNotificationsPanel
              locale={locale}
              state={notifState}
              onClose={() => setNotifOpen(false)}
              onMarkAllRead={handleMarkAllRead}
              onMarkRead={handleMarkRead}
              onOpen={client.fetchPost ? openNotification : null}
              note={notifNote}
            />
          ) : panel === 'profile' ? (
            <SocProfileEditPanel
              locale={locale}
              client={client}
              onClose={() => setPanel(null)}
              onSaved={handleProfileSaved}
            />
          ) : panel === 'appeals' ? (
            <SocAppealsPanel locale={locale} client={client} onClose={() => setPanel(null)} />
          ) : null
        }
        leftRail={leftRail}
        rightRail={rightRail}
      >
        <p className="soc-feed__scope">{s.scopeLocal}</p>
        <nav className="soc-feed__tabs" aria-label={s.title}>
          <span className="soc-chip soc-chip--filter" aria-current="page">
            {s.feedTab}
          </span>
          <a className="soc-chip soc-chip--filter" href="/social/video">
            {s.videoTab}
          </a>
        </nav>

        {surfaceTabs}

        {state.status === 'loading' ? <SocFeedSkeleton label={s.loading} /> : null}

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

        {state.status === 'ready' && view.kind === 'night' ? (
          <SocNightPage
            locale={locale}
            client={client}
            eventId={view.id}
            onBack={backToFeed}
            onChanged={loadNights}
          />
        ) : null}

        {state.status === 'ready' && view.kind === 'listing' ? (
          <SocListingPage
            locale={locale}
            client={client}
            listingId={view.id}
            onBack={backToFeed}
          />
        ) : null}

        {state.status === 'ready' && view.kind === 'feed' ? (
          <div>
            {sections.composer ? (
              <SocComposer
                locale={locale}
                groups={groups}
                client={client}
                onPost={handlePost}
                defaultFormat={composerFormatFor(surface)}
              />
            ) : null}

            {sections.tonight ? (
              <SocTonightRow
                locale={locale}
                listings={tonightListings}
                onOpen={client.fetchListing ? openListing : null}
              />
            ) : null}

            {sections.memberNights && nightsState.status !== 'unsupported' ? (
              <section className="soc-nights" id="soc-nights" aria-label={s.nightsTitle}>
                <h2 className="soc-section-title">{s.nightsTitle}</h2>
                {nightsState.status === 'loading' ? (
                  <p className="soc-body" role="status">
                    {s.nightLoading}
                  </p>
                ) : null}
                {nightsState.status === 'error' ? (
                  <p className="soc-body" role="alert">
                    {s.nightsError}
                  </p>
                ) : null}
                {nightsState.status === 'ready' && memberNights.length === 0 ? (
                  <p className="soc-body">{s.memberNightsEmpty}</p>
                ) : null}
                {memberNights.map((n) => (
                  <SocEventCard
                    key={n.key}
                    locale={locale}
                    night={n}
                    client={client}
                    onOpen={openNight}
                    onChanged={loadNights}
                  />
                ))}
              </section>
            ) : null}

            {sections.groupChips && myGroups.length > 0 ? (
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

            {shared.status === 'ready' && shared.post ? (
              <section className="soc-feed__shared" aria-label={s.sharedPostTitle}>
                <h2 className="soc-section-title">{s.sharedPostTitle}</h2>
                <SocPostCard
                  locale={locale}
                  post={shared.post}
                  me={me}
                  groupName={
                    shared.post.groupId ? groupNameById.get(shared.post.groupId) : null
                  }
                  profiles={profiles}
                  client={client}
                  onPostUpdated={handlePostUpdated}
                  onReposted={handleReposted}
                  onRepostUndone={handleRepostUndone}
                  onProfileUpdated={handleProfileUpdated}
                  onBlocked={handleBlocked}
                />
              </section>
            ) : null}
            {shared.status === 'unavailable' ? (
              <p className="soc-body" role="status">
                {s.sharedPostUnavailable}
              </p>
            ) : null}
            {shared.status === 'error' ? (
              <p className="soc-body" role="alert">
                {s.sharedPostError}
              </p>
            ) : null}

            {sections.posts
              ? pending.map((p) => (
                  <SocPendingPost key={p.pendingId} post={p} me={me} label={ss.postPending} />
                ))
              : null}

            {!sections.posts ? null : visiblePosts.length === 0 ? (
              <section className="soc-feed__empty">
                <h2 className="soc-section-title">{s.emptyTitle}</h2>
                <p className="soc-body">{s.emptyBody}</p>
              </section>
            ) : (
              <div className="soc-feed__list">
                {visiblePosts.map((post) => (
                  <SocPostCard
                    key={feedEntryKey(post)}
                    locale={locale}
                    post={post}
                    me={me}
                    groupName={post.groupId ? groupNameById.get(post.groupId) : null}
                    profiles={profiles}
                    client={client}
                    onPostUpdated={handlePostUpdated}
                    onReposted={handleReposted}
                    onRepostUndone={handleRepostUndone}
                    onProfileUpdated={handleProfileUpdated}
                    onBlocked={handleBlocked}
                  />
                ))}
              </div>
            )}
          </div>
        ) : null}
      </SocShell>
    </SocScreen>
  )
}
