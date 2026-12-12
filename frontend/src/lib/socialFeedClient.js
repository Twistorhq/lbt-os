/**
 * Feed client (TW-1823, extended TW-1824).
 *
 * The live path to the Social feed surface: the shared api client
 * (base /api/v1, Clerk token already injected by api.js) against the
 * TW-941 backend routes. Responses are normalized through
 * lib/socialFeed; an off-contract response is an error here, never a
 * silent fallback to fixture data.
 *
 * Notifications: GET /social/notifications does not exist yet
 * (backend gap named on TW-1823). fetchNotifications maps its 404 to
 * a typed NOT_LIVE result so the panel can say honestly that the
 * inbox is not live, instead of showing a fake empty inbox or an
 * error. The moment the endpoint lands, the same call returns the
 * normalized list with no UI change.
 *
 * TW-1824 additions ride the same rule. Repost (POST
 * /social/posts/{id}/repost) and the public profile read (GET
 * /social/profiles/{id}, carrying viewer_following) are live on
 * the merged backend, verified in the TW-1824 merge exercise.
 * Follow / unfollow ride the backend's established follows
 * contract (POST /social/follows with { user_id }, DELETE
 * /social/follows/{followee_id}): a failure there is a real
 * failure and throws to the surfaces' error notes, never a
 * NOT_LIVE claim, because against the live backend a 404 from
 * the follows routes names an unavailable member, not a missing
 * endpoint. The local member directory (GET
 * /social/profiles/local) is the one remaining gap: its 404 maps
 * to a typed NOT_LIVE result and any other failure to a typed
 * error result, so the rail renders honest states and lights up
 * unchanged the moment the route lands. Media upload (POST
 * /social/media) keeps the NOT_LIVE typing below. Format is NOT
 * sent on post create: the backend accepts post_type 'update'
 * from members, and format is the presentation contract in
 * lib/socialFeed.
 *
 * Prepared by Twistor Holdings LLC
 */
import axios from 'axios'
import api from './api'
import {
  FIXTURE_FEED,
  FIXTURE_FORMAT_POSTS,
  FIXTURE_MEMBERS,
  normalizeComment,
  normalizeComments,
  normalizeEventDetail,
  normalizeModeration,
  normalizeNights,
  normalizeFeed,
  normalizeGroups,
  normalizeListing,
  normalizeListings,
  normalizeNotifications,
  normalizePost,
  normalizeProfile,
  normalizeProfiles,
} from './socialFeed'

export const FEED_PATH = '/social/feed'
export const POSTS_PATH = '/social/posts'
export const GROUPS_PATH = '/social/groups'
export const LISTINGS_PATH = '/social/listings'
export const PROFILES_PATH = '/social/profiles'
export const FOLLOWS_PATH = '/social/follows'
export const MY_PROFILE_PATH = '/social/profiles/me'
export const NOTIFICATIONS_PATH = '/social/notifications'
export const MEDIA_PATH = '/social/media'
export const SEARCH_PATH = '/social/search'
export const REPORTS_PATH = '/social/reports'
export const BLOCKS_PATH = '/social/blocks'
export const TRUSTED_CONTACTS_PATH = '/social/me/trusted-contacts'
export const SEARCH_MIN_CHARS = 2
export const AVATAR_PATH = '/social/profiles/me/avatar'
export const NIGHTS_PATH = '/social/nights'
export const EVENTS_PATH = '/social/events'
export const RSVPS_PATH = '/social/rsvps'
export const MODERATION_PATH = '/social/me/moderation'
export const APPEALS_PATH = '/social/safety/appeals'
export const DEMO_MEMBERS_PATH = '/social/demo/members'
export const DEMO_BASE_URL = '/api/v1'
export const DEMO_MEMBER_HEADER = 'X-Demo-Member'

function offContract(what) {
  return new Error(`${what} response did not match the TW-1823 contract`)
}

function isNotFound(err) {
  return Boolean(err && err.response && err.response.status === 404)
}

/** A typed error surfaces can recognize as "endpoint not live yet". */
export function notLiveError(what) {
  const err = new Error(`${what} is not live yet`)
  err.code = 'NOT_LIVE'
  err.notLive = true
  return err
}

export async function fetchFeed(client = api, { groupId = null } = {}) {
  const params = groupId ? { group_id: groupId } : {}
  const response = await client.get(FEED_PATH, { params })
  const feed = normalizeFeed(response.data)
  if (!feed) throw offContract('feed')
  return feed
}

/** The local video surface's feed: video-format posts, newest first. */
export async function fetchVideoFeed(client = api) {
  const feed = await fetchFeed(client)
  return feed.filter((p) => p.format === 'video')
}

export async function createPost(
  client = api,
  { body, groupId = null, mediaRefs = [] },
) {
  const payload = groupId
    ? {
        body,
        group_id: groupId,
        media_refs: mediaRefs,
        visibility: 'group',
        audience_scope: 'group',
      }
    : {
        body,
        group_id: null,
        media_refs: mediaRefs,
        visibility: 'metro',
        audience_scope: 'group',
      }
  const response = await client.post(POSTS_PATH, payload)
  const post = normalizePost(response.data)
  if (!post) throw offContract('post create')
  return post
}

export async function fetchComments(client = api, postId) {
  const response = await client.get(`${POSTS_PATH}/${postId}/comments`)
  const comments = normalizeComments(response.data)
  if (!comments) throw offContract('comments')
  return comments
}

export async function createComment(client = api, postId, body) {
  const response = await client.post(`${POSTS_PATH}/${postId}/comments`, { body })
  const comment = normalizeComment(response.data)
  if (!comment) throw offContract('comment create')
  return comment
}

export async function addReaction(client = api, postId, kind) {
  const response = await client.post(`${POSTS_PATH}/${postId}/reactions`, { kind })
  const post = normalizePost(response.data)
  if (!post) throw offContract('reaction add')
  return post
}

export async function removeReaction(client = api, postId, kind) {
  const response = await client.delete(`${POSTS_PATH}/${postId}/reactions/${kind}`)
  const post = normalizePost(response.data)
  if (!post) throw offContract('reaction remove')
  return post
}

export async function fetchGroups(client = api) {
  const response = await client.get(GROUPS_PATH)
  const groups = normalizeGroups(response.data)
  if (!groups) throw offContract('groups')
  return groups
}

export async function joinGroup(client = api, groupId) {
  await client.post(`${GROUPS_PATH}/${groupId}/join`, {})
  return fetchGroups(client)
}

export async function fetchListings(client = api) {
  const response = await client.get(LISTINGS_PATH)
  const listings = normalizeListings(response.data)
  if (!listings) throw offContract('listings')
  return listings
}

export async function fetchMyProfile(client = api) {
  const response = await client.get(MY_PROFILE_PATH)
  const data = response.data || {}
  return {
    userId: typeof data.user_id === 'string' ? data.user_id : '',
    displayName: typeof data.display_name === 'string' ? data.display_name : '',
    bio: typeof data.bio === 'string' ? data.bio : null,
    avatarRef: typeof data.avatar_ref === 'string' ? data.avatar_ref : null,
    homeMetro: typeof data.home_metro === 'string' ? data.home_metro : null,
  }
}

/**
 * Profile picture save and clear (TW-1829, Dre's contract,
 * docs/evidence/TW-1829-profile-pictures.tdd.md §3 on his branch;
 * it superseded the PUT/JSON shape the frontend first proposed).
 *
 * Save: POST /social/profiles/me/avatar, multipart form, field
 * `file` — one call uploads through the media pipeline, sets the
 * avatar, and creates the announcement post when the picture
 * actually changed (content-hash dedupe server-side: identical
 * bytes store nothing and post nothing). Clear: DELETE the same
 * path; it never posts. Both answer 200 with the envelope
 * { profile: ProfileOut, avatar_changed, announcement_post },
 * announcement_post non-null exactly when the picture changed on
 * a save. The result here is the typed shape the surfaces render:
 * { status: 'ready', profile, avatarChanged, announcementPost },
 * or { status: 'not-live', ... } on a 404. The route's own 404
 * means "no profile yet", but the editor only mounts for a
 * member whose /profiles/me read already answered, so a 404 in
 * the editor's reach is the route not being on the backend yet;
 * the not-live typing stays honest in every reachable state.
 * Other failures (400 bad bytes, 403 refused, 500 storage) throw.
 */
function avatarEnvelope(data) {
  if (!data || typeof data !== 'object') throw offContract('avatar save')
  const profile = normalizeProfile(data.profile)
  if (!profile) throw offContract('avatar save')
  return {
    status: 'ready',
    profile,
    avatarChanged: data.avatar_changed === true,
    announcementPost: data.announcement_post
      ? normalizePost(data.announcement_post)
      : null,
  }
}

const AVATAR_NOT_LIVE = {
  status: 'not-live',
  profile: null,
  avatarChanged: false,
  announcementPost: null,
}

export async function updateMyAvatar(client = api, file) {
  const form = new FormData()
  form.append('file', file)
  try {
    const response = await client.post(AVATAR_PATH, form)
    return avatarEnvelope(response.data)
  } catch (err) {
    if (isNotFound(err)) return { ...AVATAR_NOT_LIVE }
    throw err
  }
}

export async function removeMyAvatar(client = api) {
  try {
    const response = await client.delete(AVATAR_PATH)
    return avatarEnvelope(response.data)
  } catch (err) {
    if (isNotFound(err)) return { ...AVATAR_NOT_LIVE }
    throw err
  }
}

/**
 * Returns { status: 'ready', notifications } when the endpoint is
 * live, or { status: 'not-live', notifications: [] } while the
 * backend has no member inbox. Other failures throw.
 */
export async function fetchNotifications(client = api) {
  try {
    const response = await client.get(NOTIFICATIONS_PATH)
    const notifications = normalizeNotifications(response.data)
    if (!notifications) throw offContract('notifications')
    return { status: 'ready', notifications }
  } catch (err) {
    if (isNotFound(err)) {
      return { status: 'not-live', notifications: [] }
    }
    throw err
  }
}

/**
 * Public profile read (TW-1824, live on the merged backend). Same
 * typed-result shape as the notifications inbox: { status:
 * 'ready', profile } or { status: 'not-live', profile: null } on
 * a 404, which on this live route names a member who is blocked,
 * banned, or has no profile yet.
 */
export async function fetchProfile(client = api, userId) {
  try {
    const response = await client.get(`${PROFILES_PATH}/${userId}`)
    const profile = normalizeProfile(response.data)
    if (!profile) throw offContract('profile')
    return { status: 'ready', profile }
  } catch (err) {
    if (isNotFound(err)) return { status: 'not-live', profile: null }
    throw err
  }
}

/**
 * The local member directory (TW-1824). Always resolves to one of
 * three typed results so the metro rail renders an honest state:
 * { status: 'ready', members } when the route serves the
 * directory (rows in the public profile shape, viewer_following
 * included), { status: 'not-live', members: [] } while the route
 * is missing (404), and { status: 'error', members: [] } for any
 * other failure. Today the missing route actually answers 422 —
 * the request falls into /profiles/{user_id} and fails UUID
 * validation — and an unexpected status must land on the rail's
 * error state, never a crash and never a fake empty directory.
 * When the real route lands, this same call returns 'ready' with
 * no client change.
 */
export async function fetchLocalMembers(client = api) {
  try {
    const response = await client.get(`${PROFILES_PATH}/local`)
    const members = normalizeProfiles(response.data)
    if (!members) return { status: 'error', members: [] }
    return { status: 'ready', members }
  } catch (err) {
    if (isNotFound(err)) return { status: 'not-live', members: [] }
    return { status: 'error', members: [] }
  }
}

/**
 * Follow / unfollow (TW-1824 reconciliation): the calls ride the
 * backend's established follows contract — POST /social/follows
 * with { user_id } to follow, DELETE /social/follows/{followee_id}
 * to unfollow — then re-read the public profile, whose
 * viewer_following is the state every surface renders. No
 * NOT_LIVE mapping: the endpoint is live, so a failure throws and
 * the surfaces show their failure notes. A 404 on these routes
 * names a member who is blocked, banned, or gone; calling that
 * "not live" would be a false claim about the endpoint.
 */
async function setFollow(client, userId, follow) {
  if (follow) {
    await client.post(FOLLOWS_PATH, { user_id: userId })
  } else {
    await client.delete(`${FOLLOWS_PATH}/${userId}`)
  }
  return fetchProfile(client, userId)
}

export async function followMember(client = api, userId) {
  return setFollow(client, userId, true)
}

export async function unfollowMember(client = api, userId) {
  return setFollow(client, userId, false)
}

/**
 * Repost with follower fan-out (TW-1824, live on the merged
 * backend). On success the server has created the repost AND
 * pushed it onto the feeds of everyone who follows the viewer;
 * the client just renders what comes back. A 404 maps to the
 * typed NOT_LIVE result, the shape the surfaces already render
 * for a target that answers as unavailable.
 */
export async function repostPost(client = api, postId) {
  try {
    const response = await client.post(`${POSTS_PATH}/${postId}/repost`, {})
    const post = normalizePost(response.data)
    if (!post) throw offContract('repost')
    return { status: 'ready', post }
  } catch (err) {
    if (isNotFound(err)) return { status: 'not-live', post: null }
    throw err
  }
}

/**
 * Media upload (TW-1824): one file in, one media ref out, the ref
 * the posts contract already accepts in media_refs. The endpoint
 * is live on the merged backend; its response key alignment
 * (media_ref vs the ref read here) is Dre's alias round, recorded
 * on TW-1824. A 404 throws a NOT_LIVE error so the composer can
 * say uploads are not live instead of faking an attachment.
 */
export async function uploadMedia(client = api, file) {
  const form = new FormData()
  form.append('file', file)
  try {
    const response = await client.post(MEDIA_PATH, form)
    const ref =
      response.data && typeof response.data.ref === 'string'
        ? response.data.ref
        : null
    if (!ref) throw offContract('media upload')
    return ref
  } catch (err) {
    if (isNotFound(err)) throw notLiveError('Media upload')
    throw err
  }
}

/**
 * Member search (TW-1828): GET /social/search?q=. Resolves to a
 * typed result so the top bar renders honest states:
 * { status: 'ready', people, groups, nights } on success (each list
 * normalized through the same normalizers the feed uses), or
 * { status: 'error' } for any failure. A query under the minimum
 * never leaves the client.
 */
export async function searchSocial(client = api, query) {
  const q = (query || '').trim()
  if (q.length < SEARCH_MIN_CHARS) {
    return { status: 'idle', people: [], groups: [], nights: [] }
  }
  try {
    const response = await client.get(SEARCH_PATH, { params: { q } })
    const data = response.data || {}
    const people = normalizeProfiles(data.people)
    const groups = normalizeGroups(data.groups)
    const nights = normalizeListings(data.nights)
    if (!people || !groups || !nights) return { status: 'error' }
    return { status: 'ready', people, groups, nights }
  } catch {
    return { status: 'error' }
  }
}

/**
 * Undo a repost (DELETE /social/posts/{id}/repost, TW-1824 route).
 * Resolves to the ROOT post as the server now counts it, so the
 * card's Repost toggle is a real toggle, never a 409 on a second tap.
 */
export async function undoRepost(client = api, postId) {
  const response = await client.delete(`${POSTS_PATH}/${postId}/repost`)
  const post = normalizePost(response.data)
  if (!post) throw offContract('repost undo')
  return post
}

/**
 * One post by id (GET /social/posts/{id}): the read behind a shared
 * link (/social?post=<id>). The same view rules as the feed bind;
 * a post the viewer may not see answers not-found, typed here so
 * the screen can say the post is unavailable.
 */
export async function fetchPost(client = api, postId) {
  try {
    const response = await client.get(`${POSTS_PATH}/${postId}`)
    const post = normalizePost(response.data)
    if (!post) return { status: 'error', post: null }
    return { status: 'ready', post }
  } catch (err) {
    if (isNotFound(err)) return { status: 'unavailable', post: null }
    return { status: 'error', post: null }
  }
}

/** Mark one inbox row read (POST /social/notifications/{id}/read). */
export async function markNotificationRead(client = api, notificationId) {
  await client.post(`${NOTIFICATIONS_PATH}/${notificationId}/read`, {})
  return fetchNotifications(client)
}

/**
 * Report a post (POST /social/reports): lands in rsn_reports, the
 * queue the Safety Desk triages. Throws on failure so the card can
 * say the report did not go through; never a fake success.
 */
export async function reportPost(client = api, { postId, authorId, category, description }) {
  const response = await client.post(REPORTS_PATH, {
    target_type: 'post',
    target_id: postId,
    subject_user_id: authorId || null,
    category,
    description,
  })
  return response.data
}

/** Block a member (POST /social/blocks). Blocking severs follows both ways. */
export async function blockMember(client = api, userId) {
  const response = await client.post(BLOCKS_PATH, { user_id: userId })
  return response.data
}

/** Trusted contacts (TW-1496 routes): the safety net's people. */
export async function fetchTrustedContacts(client = api) {
  const response = await client.get(TRUSTED_CONTACTS_PATH)
  if (!Array.isArray(response.data)) throw offContract('trusted contacts')
  return response.data.map((row) => ({
    id: String(row.id),
    contactName: typeof row.contact_name === 'string' ? row.contact_name : '',
    relationship: typeof row.relationship === 'string' ? row.relationship : '',
  }))
}

export async function addTrustedContact(client = api, { name, channel, relationship }) {
  await client.post(TRUSTED_CONTACTS_PATH, {
    contact_name: name,
    contact_channel: channel,
    relationship: relationship || null,
  })
  return fetchTrustedContacts(client)
}

/**
 * Nights (TW-1828 finish): GET /social/nights, the composite list of
 * member events and listings (sibling kinds, TW-1830). Throws on an
 * off-contract body; the surfaces render their own error state.
 */
export async function fetchNights(client = api) {
  const response = await client.get(NIGHTS_PATH)
  const nights = normalizeNights(response.data)
  if (!nights) throw offContract('nights')
  return nights
}

/**
 * One member event (GET /social/events/{id}), the night page's read.
 * Typed result: ready, unavailable (404: invisible answers exactly
 * like missing), or error.
 */
export async function fetchEvent(client = api, eventId) {
  try {
    const response = await client.get(`${EVENTS_PATH}/${eventId}`)
    const event = normalizeEventDetail(response.data)
    if (!event) return { status: 'error', event: null }
    return { status: 'ready', event }
  } catch (err) {
    if (isNotFound(err)) return { status: 'unavailable', event: null }
    return { status: 'error', event: null }
  }
}

/**
 * One listing (GET /social/listings/{listing_id}), the listing detail's
 * read. Typed: ready, unavailable (404), or error.
 */
export async function fetchListing(client = api, listingId) {
  try {
    const response = await client.get(`${LISTINGS_PATH}/${encodeURIComponent(listingId)}`)
    const listing = normalizeListing(response.data)
    if (!listing) return { status: 'error', listing: null }
    return { status: 'ready', listing }
  } catch (err) {
    if (isNotFound(err)) return { status: 'unavailable', listing: null }
    return { status: 'error', listing: null }
  }
}

/** The backend's refusal text, when it sent one (409 / 403). */
function refusal(err) {
  const detail = err && err.response && err.response.data && err.response.data.detail
  return typeof detail === 'string' ? detail : ''
}

/**
 * RSVP to a member event (POST /social/events/{id}/rsvps), then
 * re-read the event so the screen shows the server's state (going,
 * requested, or waitlist), never an assumed one. A refusal resolves
 * to { status: 'refused', reason } with the server's reason text so
 * the screen can say why; other failures throw.
 */
export async function rsvpEvent(client = api, eventId) {
  try {
    await client.post(`${EVENTS_PATH}/${eventId}/rsvps`, { event_id: eventId })
  } catch (err) {
    const code = err && err.response && err.response.status
    if (code === 409 || code === 403) return { status: 'refused', reason: refusal(err) }
    throw err
  }
  return fetchEvent(client, eventId)
}

/**
 * The gated venue reveal (POST /social/events/{id}/reveal). Only the
 * point is kept: the check-in needs the venue's latitude and longitude
 * to compute the on-device verdict, and nothing else from the reveal
 * leaves this function. A refusal (403) resolves to null.
 */
export async function revealVenuePoint(client = api, eventId) {
  try {
    const response = await client.post(`${EVENTS_PATH}/${eventId}/reveal`, {})
    const d = response && response.data
    if (!d || typeof d.latitude !== 'number' || typeof d.longitude !== 'number') return null
    return { latitude: d.latitude, longitude: d.longitude }
  } catch (err) {
    const code = err && err.response && err.response.status
    if (code === 403 || code === 404) return null
    throw err
  }
}

/**
 * Check in on arrival (POST /social/events/{id}/checkins) with the
 * on-device geofence verdict. Sends no coordinates. A refusal (403 or
 * 409) resolves to { status: 'refused', reason }.
 */
export async function checkInToEvent(client = api, eventId, { accuracyBucket }) {
  try {
    const response = await client.post(`${EVENTS_PATH}/${eventId}/checkins`, {
      event_id: eventId,
      proof_type: 'geo_soft',
      within_geofence: true,
      accuracy_bucket: accuracyBucket,
      observed_at: new Date().toISOString(),
    })
    return { status: 'checked_in', checkin: response.data }
  } catch (err) {
    const code = err && err.response && err.response.status
    if (code === 403 || code === 409) return { status: 'refused', reason: refusal(err) }
    throw err
  }
}

/**
 * Answer a welfare check (POST /social/events/{id}/welfare). The
 * server decides whether a trusted contact is notified; the result
 * carries its honest notify status (sent, queued, no_contact_on_file)
 * or null when nothing escalated.
 */
export async function respondWelfare(client = api, eventId, response) {
  try {
    const res = await client.post(`${EVENTS_PATH}/${eventId}/welfare`, {
      event_id: eventId,
      response,
      help_action: 'none',
    })
    const esc = res && res.data && res.data.escalation
    return {
      status: 'recorded',
      notifyStatus: esc && typeof esc.notify_status === 'string' ? esc.notify_status : null,
    }
  } catch (err) {
    const code = err && err.response && err.response.status
    if (code === 403 || code === 409) return { status: 'refused', reason: refusal(err) }
    throw err
  }
}

/** Withdraw the member's own RSVP (POST /social/rsvps/{id}/withdraw). */
export async function withdrawRsvp(client = api, rsvpId, eventId) {
  await client.post(`${RSVPS_PATH}/${rsvpId}/withdraw`, {})
  return fetchEvent(client, eventId)
}

/** The member's own moderation actions and appeal positions. */
export async function fetchMyModeration(client = api) {
  const response = await client.get(MODERATION_PATH)
  const actions = normalizeModeration(response.data)
  if (!actions) throw offContract('moderation')
  return actions
}

/**
 * File an appeal (POST /social/safety/appeals), then re-read the
 * moderation list so the new position (pending) comes from the
 * server. A 409 (pending, cooldown, or cap) resolves to refused with
 * the server's reason; the list re-read shows the honest state.
 */
export async function fileAppeal(client = api, { targetType, targetId, statement }) {
  try {
    await client.post(APPEALS_PATH, {
      target_type: targetType,
      target_id: targetId,
      statement,
    })
  } catch (err) {
    const code = err && err.response && err.response.status
    if (code === 409) {
      return { status: 'refused', reason: refusal(err), actions: await fetchMyModeration(client) }
    }
    throw err
  }
  return { status: 'filed', actions: await fetchMyModeration(client) }
}

/**
 * Save the member's own profile fields (TW-1828 finish). The write
 * path is PUT /social/profiles/me, which REPLACES the whole row, so
 * the current row is read first and only the edited fields change:
 * the picture (TW-1829 owns it), locale, and the standing setting are
 * carried through untouched. Resolves to the fresh profile read.
 */
export async function saveMyProfile(client = api, edits) {
  const current = (await client.get(MY_PROFILE_PATH)).data || {}
  const payload = {
    display_name: edits.displayName,
    bio: edits.bio ? edits.bio : null,
    avatar_ref: typeof current.avatar_ref === 'string' ? current.avatar_ref : null,
    home_metro: edits.homeMetro ? edits.homeMetro : null,
    locale: current.locale === 'es' ? 'es' : 'en',
    show_attendance_default:
      typeof edits.showAttendance === 'boolean'
        ? edits.showAttendance
        : current.show_attendance_default !== false,
    show_standing_default: current.show_standing_default !== false,
  }
  await client.put(MY_PROFILE_PATH, payload)
  return fetchMyProfile(client)
}

/** The member's own editable fields, for the edit form's first paint. */
export async function fetchMyProfileSettings(client = api) {
  const data = (await client.get(MY_PROFILE_PATH)).data || {}
  return {
    displayName: typeof data.display_name === 'string' ? data.display_name : '',
    bio: typeof data.bio === 'string' ? data.bio : '',
    homeMetro: typeof data.home_metro === 'string' ? data.home_metro : '',
    showAttendance: data.show_attendance_default !== false,
  }
}

/**
 * The live client as one injectable object, the shape every feed
 * component consumes. Tests and previews inject a fixture-backed
 * client instead; the default is always this.
 */
export const liveFeedClient = {
  fetchFeed: (opts) => fetchFeed(api, opts),
  fetchVideoFeed: () => fetchVideoFeed(api),
  createPost: (args) => createPost(api, args),
  fetchComments: (postId) => fetchComments(api, postId),
  createComment: (postId, body) => createComment(api, postId, body),
  addReaction: (postId, kind) => addReaction(api, postId, kind),
  removeReaction: (postId, kind) => removeReaction(api, postId, kind),
  fetchGroups: () => fetchGroups(api),
  joinGroup: (groupId) => joinGroup(api, groupId),
  fetchListings: () => fetchListings(api),
  fetchMyProfile: () => fetchMyProfile(api),
  updateMyAvatar: (file) => updateMyAvatar(api, file),
  removeMyAvatar: () => removeMyAvatar(api),
  fetchNotifications: () => fetchNotifications(api),
  fetchProfile: (userId) => fetchProfile(api, userId),
  fetchLocalMembers: () => fetchLocalMembers(api),
  followMember: (userId) => followMember(api, userId),
  unfollowMember: (userId) => unfollowMember(api, userId),
  repostPost: (postId) => repostPost(api, postId),
  uploadMedia: (file) => uploadMedia(api, file),
  searchSocial: (q) => searchSocial(api, q),
  fetchNights: () => fetchNights(api),
  fetchListing: (id) => fetchListing(api, id),
  fetchEvent: (id) => fetchEvent(api, id),
  rsvpEvent: (id) => rsvpEvent(api, id),
  withdrawRsvp: (rsvpId, eventId) => withdrawRsvp(api, rsvpId, eventId),
  revealVenuePoint: (id) => revealVenuePoint(api, id),
  checkInToEvent: (id, verdict) => checkInToEvent(api, id, verdict),
  respondWelfare: (id, response) => respondWelfare(api, id, response),
  fetchMyModeration: () => fetchMyModeration(api),
  fileAppeal: (args) => fileAppeal(api, args),
  saveMyProfile: (edits) => saveMyProfile(api, edits),
  fetchMyProfileSettings: () => fetchMyProfileSettings(api),
  undoRepost: (postId) => undoRepost(api, postId),
  fetchPost: (postId) => fetchPost(api, postId),
  markNotificationRead: (id) => markNotificationRead(api, id),
  reportPost: (args) => reportPost(api, args),
  blockMember: (userId) => blockMember(api, userId),
  fetchTrustedContacts: () => fetchTrustedContacts(api),
  addTrustedContact: (args) => addTrustedContact(api, args),
  async markAllNotificationsRead() {
    await api.post(`${NOTIFICATIONS_PATH}/read-all`, {})
    return fetchNotifications(api)
  },
}

/**
 * The demo client (TW-1825): the SAME injectable client shape as
 * liveFeedClient, bound to a dedicated axios instance pointed at
 * the local FastAPI backend. Vite dev proxies /api to
 * http://localhost:8000, so the relative base /api/v1 reaches the
 * real router mounted at /api/v1 exactly like production. Demo
 * auth is the X-Demo-Member header selecting the acting member
 * (no header = the backend's primary demo member; an unknown id
 * answers 401 from the backend). Production Clerk auth is not in
 * this path, and no fixture data is: every response is the real
 * wire shape from Dre's seeded store behind the real router, so
 * the normalizers above run unchanged. An injected httpClient is
 * accepted only so tests can pin the wiring; the demo page uses
 * the default axios instance.
 */
export function createDemoAxios(memberId = null) {
  const headers = {}
  if (memberId) headers[DEMO_MEMBER_HEADER] = memberId
  return axios.create({ baseURL: DEMO_BASE_URL, headers })
}

/**
 * The switchable demo members: GET /social/demo/members
 * (demo-mode only on the backend). Returns the normalized list
 * [{ userId, displayName, homeMetro }]. Any failure — backend
 * down, 404, off-contract body — throws; the demo page renders a
 * labeled error state and never invents members.
 */
export async function fetchDemoMembers(client = createDemoAxios()) {
  const response = await client.get(DEMO_MEMBERS_PATH)
  const rows = response.data
  if (!Array.isArray(rows)) throw offContract('demo members')
  return rows.map((row) => {
    if (
      !row ||
      typeof row.user_id !== 'string' ||
      typeof row.display_name !== 'string'
    ) {
      throw offContract('demo members')
    }
    return {
      userId: row.user_id,
      displayName: row.display_name,
      homeMetro: typeof row.home_metro === 'string' ? row.home_metro : '',
    }
  })
}

/**
 * A demo feed client for one member, mirroring liveFeedClient
 * method for method. Switching members means building a new
 * client (new X-Demo-Member header) and re-mounting the screens,
 * so every read and write lands as the selected member.
 */
export function createDemoFeedClient(memberId = null, httpClient = null) {
  const client = httpClient || createDemoAxios(memberId)
  return {
    fetchFeed: (opts) => fetchFeed(client, opts),
    fetchVideoFeed: () => fetchVideoFeed(client),
    createPost: (args) => createPost(client, args),
    fetchComments: (postId) => fetchComments(client, postId),
    createComment: (postId, body) => createComment(client, postId, body),
    addReaction: (postId, kind) => addReaction(client, postId, kind),
    removeReaction: (postId, kind) => removeReaction(client, postId, kind),
    fetchGroups: () => fetchGroups(client),
    joinGroup: (groupId) => joinGroup(client, groupId),
    fetchListings: () => fetchListings(client),
    fetchMyProfile: () => fetchMyProfile(client),
    updateMyAvatar: (file) => updateMyAvatar(client, file),
    removeMyAvatar: () => removeMyAvatar(client),
    fetchNotifications: () => fetchNotifications(client),
    fetchProfile: (userId) => fetchProfile(client, userId),
    fetchLocalMembers: () => fetchLocalMembers(client),
    followMember: (userId) => followMember(client, userId),
    unfollowMember: (userId) => unfollowMember(client, userId),
    repostPost: (postId) => repostPost(client, postId),
    uploadMedia: (file) => uploadMedia(client, file),
    searchSocial: (q) => searchSocial(client, q),
    fetchNights: () => fetchNights(client),
    fetchListing: (id) => fetchListing(client, id),
    fetchEvent: (id) => fetchEvent(client, id),
    rsvpEvent: (id) => rsvpEvent(client, id),
    withdrawRsvp: (rsvpId, eventId) => withdrawRsvp(client, rsvpId, eventId),
    revealVenuePoint: (id) => revealVenuePoint(client, id),
    checkInToEvent: (id, verdict) => checkInToEvent(client, id, verdict),
    respondWelfare: (id, response) => respondWelfare(client, id, response),
    fetchMyModeration: () => fetchMyModeration(client),
    fileAppeal: (args) => fileAppeal(client, args),
    saveMyProfile: (edits) => saveMyProfile(client, edits),
    fetchMyProfileSettings: () => fetchMyProfileSettings(client),
    undoRepost: (postId) => undoRepost(client, postId),
    fetchPost: (postId) => fetchPost(client, postId),
    markNotificationRead: (id) => markNotificationRead(client, id),
    reportPost: (args) => reportPost(client, args),
    blockMember: (userId) => blockMember(client, userId),
    fetchTrustedContacts: () => fetchTrustedContacts(client),
    addTrustedContact: (args) => addTrustedContact(client, args),
    async markAllNotificationsRead() {
      await client.post(`${NOTIFICATIONS_PATH}/read-all`, {})
      return fetchNotifications(client)
    },
  }
}

/**
 * The fixture backend (TW-1824): one shared in-memory Social world
 * in the exact backend wire shapes — members, a follow graph, posts
 * (including reposts), comments, groups, per-member notifications.
 * Several fixture clients can view the same backend as different
 * members, which is what makes the repost fan-out and the follow
 * effect provable: an action by one member changes what another
 * member's feed serves.
 *
 * Feed rule, the fan-out contract in miniature. A post reaches
 * member M's feed when:
 *  - it is a repost and M is the reposter or follows the reposter
 *    (the TikTok fan-out: a repost lands on every follower's
 *    timeline, whatever container the original lives in), or
 *  - it is a group post and M is an active member of the group, or
 *  - it is a connections post and M is the author or follows the
 *    author, or
 *  - it is a metro post (the member's local ecosystem).
 * Group membership in the fixture is stated for the default viewer
 * (the TW-1823 groups carry his membership); other viewers are in
 * no fixture group. Reaction state is shared across viewers in the
 * fixture (a fixture-only simplification; the wire counts are what
 * the proofs assert on).
 */
export function createFixtureBackend() {
  const members = Object.fromEntries(
    FIXTURE_MEMBERS.map((m) => [m.user_id, { ...m }]),
  )
  const meId = FIXTURE_FEED.me.user_id
  const idOf = (suffix) =>
    FIXTURE_MEMBERS.find((m) => m.user_id.endsWith(suffix)).user_id
  return {
    members,
    posts: [
      ...FIXTURE_FORMAT_POSTS.map((p) => ({ ...p })),
      ...FIXTURE_FEED.posts.map((p) => ({ ...p })),
    ],
    comments: Object.fromEntries(
      Object.entries(FIXTURE_FEED.comments).map(([k, v]) => [
        k,
        v.map((c) => ({ ...c })),
      ]),
    ),
    groups: FIXTURE_FEED.groups.map((g) => ({ ...g })),
    notificationsByMember: {
      [meId]: FIXTURE_FEED.notifications.map((n) => ({ ...n })),
      [idOf('bb')]: [
        {
          id: 'notif-fixture-bb-1',
          kind: 'like',
          text: 'A member liked your post.',
          post_id: 'post-fixture-4',
          created_at: '2026-12-09T17:50:00Z',
          read: false,
        },
      ],
    },
    follows: {
      [meId]: new Set([idOf('aa')]),
      [idOf('aa')]: new Set(),
      [idOf('bb')]: new Set([meId]),
      [idOf('cc')]: new Set(),
    },
    seq: 0,
    // TW-1828 finish fixtures: one member-hosted night in LoHi Run
    // Club with two going RSVPs, and one active strike on the default
    // viewer for the appeal screen. Fixture data, labeled as such.
    events: [
      {
        id: 'event-fixture-1',
        group_id: FIXTURE_FEED.groups[0] ? FIXTURE_FEED.groups[0].id : null,
        group_name: FIXTURE_FEED.groups[0] ? FIXTURE_FEED.groups[0].name : 'Group',
        host_user_id: idOf('aa'),
        title: 'Saturday sunrise run, then coffee',
        description: 'Easy pace, everyone finishes together. Coffee after.',
        starts_at: '2026-12-31T14:00:00Z',
        ends_at: '2026-12-31T16:00:00Z',
        venue_type: 'venue',
        venue_name: 'Highland Bridge',
        coarse_area: 'denver',
        capacity: 20,
        status: 'published',
        rsvps: [
          { id: 'rsvp-fixture-1', user_id: idOf('aa'), status: 'going' },
          { id: 'rsvp-fixture-2', user_id: idOf('bb'), status: 'going' },
        ],
      },
    ],
    moderation: {
      [meId]: [
        {
          id: 'sanction-fixture-1',
          target_type: 'sanction',
          level: 'strike',
          reason_category: 'harassment',
          scope: null,
          group_name: null,
          created_at: '2026-12-01T18:00:00Z',
          expires_at: null,
          appeals: [],
        },
      ],
    },
  }
}

/**
 * Explicit fixture-backed client for tests and previews. Implements
 * the whole feed surface in memory against the fixture backend,
 * including the TW-1824 contracts (repost fan-out, profile
 * read, follows, media upload, local members), so the member flow
 * can be exercised end to end before every backend gap closes.
 * Production wiring never uses this client.
 */
export function createFixtureFeedClient(
  backend = createFixtureBackend(),
  memberId = FIXTURE_FEED.me.user_id,
) {
  const nextId = (prefix) => `${prefix}-fixture-new-${(backend.seq += 1)}`
  const now = () => new Date().toISOString()
  const myFollows = () => backend.follows[memberId] || new Set()

  // The fixture's stand-in for the media pipeline's ref: derived
  // from the file name, which is what makes identical "bytes"
  // (the same file picked twice) dedupe in the avatar flow.
  function refForFixtureFile(file) {
    const name = (file && file.name) || ''
    if (/\.(mp4|webm|mov|m4v)$/i.test(name)) {
      return `https://example.invalid/uploads/${name}`
    }
    if (/\.(png|jpe?g|gif|webp|avif)$/i.test(name)) {
      return `https://example.invalid/uploads/${name}`
    }
    throw new Error('unsupported media file')
  }

  function isActiveGroupMember(groupId) {
    if (memberId !== FIXTURE_FEED.me.user_id) return false
    const g = backend.groups.find((row) => row.id === groupId)
    return Boolean(g) && g.viewer_membership_status === 'active'
  }

  function isBlockedPair(otherId) {
    return (backend.blocks || []).some(
      ([a, b]) =>
        (a === memberId && b === otherId) || (a === otherId && b === memberId),
    )
  }

  function visibleInFeed(post) {
    if (isBlockedPair(post.author_id)) return false
    if (post.repost_of_id) {
      return post.author_id === memberId || myFollows().has(post.author_id)
    }
    if (post.group_id) return isActiveGroupMember(post.group_id)
    if (post.visibility === 'connections') {
      return post.author_id === memberId || myFollows().has(post.author_id)
    }
    return true
  }

  function postOut(post) {
    const comments = backend.comments[post.id] || []
    const reposts = backend.posts.filter((p) => p.repost_of_id === post.id)
    const out = {
      ...post,
      comment_count: comments.filter((c) => c.status === 'published').length,
      repost_count: reposts.length,
      viewer_reposted: reposts.some((p) => p.author_id === memberId),
    }
    if (post.repost_of_id) {
      const original = backend.posts.find((p) => p.id === post.repost_of_id)
      if (original) {
        out.repost_of = postOut(original)
        out.reposted_by_id = post.author_id
        const reposter = backend.members[post.author_id]
        out.reposted_by_name = reposter ? reposter.display_name : null
      }
    }
    return out
  }

  function profileOut(member) {
    const followerCount = Object.values(backend.follows).filter((set) =>
      set.has(member.user_id),
    ).length
    return {
      ...member,
      follower_count: followerCount,
      following_count: (backend.follows[member.user_id] || new Set()).size,
      viewer_following: myFollows().has(member.user_id),
    }
  }

  async function fetchFeedImpl({ groupId = null } = {}) {
    let rows = backend.posts.filter(visibleInFeed)
    if (groupId) rows = rows.filter((p) => p.group_id === groupId)
    return normalizeFeed(rows.map(postOut))
  }

  return {
    fetchFeed: fetchFeedImpl,
    async fetchVideoFeed() {
      const feed = await fetchFeedImpl()
      return feed.filter((p) => p.format === 'video')
    },
    async createPost({ body, groupId = null, mediaRefs = [] }) {
      const post = {
        id: nextId('post'),
        author_id: memberId,
        group_id: groupId,
        post_type: 'update',
        body,
        media_refs: mediaRefs,
        visibility: groupId ? 'group' : 'metro',
        audience_scope: 'group',
        created_at: now(),
        reaction_counts: { like: 0, congrats: 0, celebrate: 0 },
        viewer_reactions: [],
        comment_count: 0,
      }
      backend.posts = [post, ...backend.posts]
      return normalizePost(postOut(post))
    },
    async fetchComments(postId) {
      return normalizeComments(backend.comments[postId] || [])
    },
    async createComment(postId, body) {
      const comment = {
        id: nextId('comment'),
        post_id: postId,
        author_id: memberId,
        body,
        status: 'published',
        screening_verdict: 'clean',
        created_at: now(),
      }
      backend.comments[postId] = [...(backend.comments[postId] || []), comment]
      return normalizeComment(comment)
    },
    async addReaction(postId, kind) {
      const post = backend.posts.find((p) => p.id === postId)
      if (!post.viewer_reactions.includes(kind)) {
        post.viewer_reactions = [...post.viewer_reactions, kind]
        post.reaction_counts = {
          ...post.reaction_counts,
          [kind]: (post.reaction_counts[kind] || 0) + 1,
        }
      }
      return normalizePost(postOut(post))
    },
    async removeReaction(postId, kind) {
      const post = backend.posts.find((p) => p.id === postId)
      if (post.viewer_reactions.includes(kind)) {
        post.viewer_reactions = post.viewer_reactions.filter((k) => k !== kind)
        post.reaction_counts = {
          ...post.reaction_counts,
          [kind]: Math.max(0, (post.reaction_counts[kind] || 0) - 1),
        }
      }
      return normalizePost(postOut(post))
    },
    async fetchGroups() {
      return normalizeGroups(backend.groups)
    },
    async joinGroup(groupId) {
      backend.groups = backend.groups.map((g) =>
        g.id === groupId
          ? {
              ...g,
              viewer_role: 'member',
              viewer_membership_status: 'active',
              member_count: g.member_count + 1,
            }
          : g,
      )
      return normalizeGroups(backend.groups)
    },
    async fetchListings() {
      return normalizeListings(FIXTURE_FEED.listings)
    },
    async fetchMyProfile() {
      const me = backend.members[memberId]
      return {
        userId: memberId,
        displayName: me ? me.display_name : '',
        bio: me ? me.bio : null,
        avatarRef: me ? me.avatar_ref : null,
        homeMetro: me ? me.home_metro : null,
      }
    },
    async updateMyAvatar(file) {
      // The fixture backend stands in for Dre's route with the
      // documented behavior (TW-1829 §3): the ref is derived the
      // way the fixture's upload derives it (the real pipeline
      // content-hashes the bytes), identical bytes dedupe to a
      // no-change answer, and a real change moves avatar_ref and
      // creates the announcement post at the top of the feed.
      const me = backend.members[memberId]
      if (!me) return { ...AVATAR_NOT_LIVE }
      const ref = refForFixtureFile(file)
      if (ref === me.avatar_ref) {
        return {
          status: 'ready',
          profile: normalizeProfile(profileOut(me)),
          avatarChanged: false,
          announcementPost: null,
        }
      }
      me.avatar_ref = ref
      const announcement = {
        id: nextId('post'),
        author_id: memberId,
        group_id: null,
        post_type: 'profile_picture',
        body: 'New profile picture',
        media_refs: [ref],
        visibility: 'metro',
        audience_scope: 'group',
        created_at: now(),
        reaction_counts: { like: 0, congrats: 0, celebrate: 0 },
        viewer_reactions: [],
        comment_count: 0,
      }
      backend.posts = [announcement, ...backend.posts]
      return {
        status: 'ready',
        profile: normalizeProfile(profileOut(me)),
        avatarChanged: true,
        announcementPost: normalizePost(postOut(announcement)),
      }
    },
    async removeMyAvatar() {
      // DELETE clears the picture and never posts (TW-1829 §3).
      const me = backend.members[memberId]
      if (!me) return { ...AVATAR_NOT_LIVE }
      const had = Boolean(me.avatar_ref)
      me.avatar_ref = null
      return {
        status: 'ready',
        profile: normalizeProfile(profileOut(me)),
        avatarChanged: had,
        announcementPost: null,
      }
    },
    async fetchNotifications() {
      return {
        status: 'ready',
        notifications: normalizeNotifications(
          backend.notificationsByMember[memberId] || [],
        ),
      }
    },
    async markAllNotificationsRead() {
      const rows = backend.notificationsByMember[memberId] || []
      backend.notificationsByMember[memberId] = rows.map((n) => ({
        ...n,
        read: true,
      }))
      return {
        status: 'ready',
        notifications: normalizeNotifications(
          backend.notificationsByMember[memberId],
        ),
      }
    },
    async fetchProfile(userId) {
      const member = backend.members[userId]
      if (!member) return { status: 'not-live', profile: null }
      return { status: 'ready', profile: normalizeProfile(profileOut(member)) }
    },
    async fetchLocalMembers() {
      const members = Object.values(backend.members)
        .filter((m) => m.user_id !== memberId)
        .map((m) => profileOut(m))
      return { status: 'ready', members: normalizeProfiles(members) }
    },
    async followMember(userId) {
      if (!backend.follows[memberId]) backend.follows[memberId] = new Set()
      backend.follows[memberId].add(userId)
      const member = backend.members[userId]
      return {
        status: 'ready',
        profile: member ? normalizeProfile(profileOut(member)) : null,
      }
    },
    async unfollowMember(userId) {
      if (backend.follows[memberId]) backend.follows[memberId].delete(userId)
      const member = backend.members[userId]
      return {
        status: 'ready',
        profile: member ? normalizeProfile(profileOut(member)) : null,
      }
    },
    async repostPost(postId) {
      const target = backend.posts.find((p) => p.id === postId)
      if (!target) return { status: 'not-live', post: null }
      const carriedId = target.repost_of_id || target.id
      const existing = backend.posts.find(
        (p) => p.repost_of_id === carriedId && p.author_id === memberId,
      )
      if (existing) {
        return { status: 'ready', post: normalizePost(postOut(existing)) }
      }
      const repost = {
        id: nextId('repost'),
        author_id: memberId,
        group_id: null,
        post_type: 'update',
        body: '',
        media_refs: [],
        visibility: 'metro',
        audience_scope: 'group',
        created_at: now(),
        reaction_counts: { like: 0, congrats: 0, celebrate: 0 },
        viewer_reactions: [],
        comment_count: 0,
        repost_of_id: carriedId,
      }
      backend.posts = [repost, ...backend.posts]
      return { status: 'ready', post: normalizePost(postOut(repost)) }
    },
    async searchSocial(query) {
      const q = (query || '').trim().toLowerCase()
      if (q.length < SEARCH_MIN_CHARS) {
        return { status: 'idle', people: [], groups: [], nights: [] }
      }
      const hit = (...fields) =>
        fields.some((f) => typeof f === 'string' && f.toLowerCase().includes(q))
      const people = Object.values(backend.members)
        .filter((m) => m.user_id !== memberId)
        .filter((m) => !isBlockedPair(m.user_id))
        .filter((m) => hit(m.display_name))
        .map((m) => normalizeProfile(profileOut(m)))
      const groups = normalizeGroups(
        backend.groups.filter((g) => hit(g.name, g.description, g.category)),
      )
      const nights = normalizeListings(
        FIXTURE_FEED.listings.filter((l) =>
          hit(l.title, l.venue_name, l.neighborhood, l.city),
        ),
      )
      return { status: 'ready', people, groups, nights }
    },
    async undoRepost(postId) {
      const target = backend.posts.find((p) => p.id === postId)
      const rootId = target ? target.repost_of_id || target.id : postId
      backend.posts = backend.posts.filter(
        (p) => !(p.repost_of_id === rootId && p.author_id === memberId),
      )
      const root = backend.posts.find((p) => p.id === rootId)
      if (!root) throw new Error('not found')
      return normalizePost(postOut(root))
    },
    async fetchPost(postId) {
      const post = backend.posts.find((p) => p.id === postId)
      if (!post || !visibleInFeed(post)) return { status: 'unavailable', post: null }
      return { status: 'ready', post: normalizePost(postOut(post)) }
    },
    async fetchNights() {
      const following = myFollows()
      const events = backend.events
        .filter((e) => !isBlockedPair(e.host_user_id))
        .map((e) => {
        const going = e.rsvps.filter((r) => r.status === 'going')
        const friends = going
          .filter((r) => r.user_id !== memberId && following.has(r.user_id))
          .map((r) => ({
            user_id: r.user_id,
            display_name: (backend.members[r.user_id] || {}).display_name || 'Member',
          }))
        const mine = e.rsvps.find((r) => r.user_id === memberId)
        return {
          kind: 'member_event',
          id: e.id,
          title: e.title,
          starts_at: e.starts_at,
          ends_at: e.ends_at,
          venue_label: e.venue_name,
          city: e.coarse_area,
          group_id: e.group_id,
          group_name: e.group_name,
          host_display_name: (backend.members[e.host_user_id] || {}).display_name,
          is_host: e.host_user_id === memberId,
          going_count: going.length,
          friends_going: friends,
          friends_going_count: friends.length,
          viewer_rsvp_status: mine ? mine.status : null,
        }
      })
      const listings = FIXTURE_FEED.listings.map((l) => ({
        kind: 'listing',
        id: l.listing_id,
        title: l.title,
        starts_at: l.starts_at,
        ends_at: l.ends_at,
        venue_label: l.venue_name,
        city: l.city,
        neighborhood: l.neighborhood,
        band_label: l.band_label,
        attribution_text: l.attribution_text,
        primary_source_url: l.primary_source_url,
      }))
      return normalizeNights(
        [...events, ...listings].sort((a, b) =>
          String(a.starts_at).localeCompare(String(b.starts_at)),
        ),
      )
    },
    async fetchListing(listingId) {
      const row = FIXTURE_FEED.listings.find((l) => l.listing_id === listingId)
      if (!row) return { status: 'unavailable', listing: null }
      return { status: 'ready', listing: normalizeListing(row) }
    },
    async fetchEvent(eventId) {
      const e = backend.events.find((x) => x.id === eventId)
      if (!e) return { status: 'unavailable', event: null }
      const [card] = (await this.fetchNights()).filter((n) => n.id === eventId)
      const mine = e.rsvps.find((r) => r.user_id === memberId)
      return {
        status: 'ready',
        event: normalizeEventDetail({
          id: e.id,
          title: e.title,
          description: e.description,
          starts_at: e.starts_at,
          ends_at: e.ends_at,
          capacity: e.capacity,
          going_count: card.goingCount,
          venue_type: e.venue_type,
          venue_name: e.venue_name,
          coarse_area: e.coarse_area,
          status: e.status,
          is_host: e.host_user_id === memberId,
          viewer_rsvp: mine ? { id: mine.id, status: mine.status } : null,
          group_id: e.group_id,
          group_name: e.group_name,
          host_display_name: card.hostName,
          friends_going: card.friendsGoing.map((f) => ({
            user_id: f.userId,
            display_name: f.displayName,
          })),
          friends_going_count: card.friendsGoingCount,
          has_ended: false,
        }),
      }
    },
    async rsvpEvent(eventId) {
      const e = backend.events.find((x) => x.id === eventId)
      if (!e) return { status: 'unavailable', event: null }
      const mine = e.rsvps.find((r) => r.user_id === memberId)
      if (mine && mine.status === 'declined') {
        return { status: 'refused', reason: 'existing RSVP is declined' }
      }
      if (!mine) e.rsvps.push({ id: nextId('rsvp'), user_id: memberId, status: 'going' })
      return this.fetchEvent(eventId)
    },
    async withdrawRsvp(rsvpId, eventId) {
      const e = backend.events.find((x) => x.id === eventId)
      const mine = e && e.rsvps.find((r) => r.id === rsvpId)
      if (mine) mine.status = 'declined'
      return this.fetchEvent(eventId)
    },
    async fetchMyModeration() {
      const rows = (backend.moderation && backend.moderation[memberId]) || []
      return normalizeModeration({
        actions: rows.map((a) => {
          const pending = a.appeals.some((x) => x.status === 'submitted')
          return {
            ...a,
            appeal: {
              state: pending ? 'pending' : 'eligible',
              can_file: !pending,
              appeals_decided: 0,
              appeals_max: 2,
              next_eligible_at: null,
            },
            my_appeals: a.appeals,
          }
        }),
      })
    },
    async fileAppeal({ targetId, statement }) {
      const rows = (backend.moderation && backend.moderation[memberId]) || []
      const row = rows.find((a) => a.id === targetId)
      if (!row) throw new Error('not found')
      if (row.appeals.some((x) => x.status === 'submitted')) {
        return {
          status: 'refused',
          reason: 'an appeal is already pending for this target',
          actions: await this.fetchMyModeration(),
        }
      }
      row.appeals.push({
        id: nextId('appeal'),
        status: 'submitted',
        statement,
        created_at: now(),
        sla_due_at: null,
        decided_at: null,
      })
      return { status: 'filed', actions: await this.fetchMyModeration() }
    },
    async fetchMyProfileSettings() {
      const m = backend.members[memberId] || {}
      return {
        displayName: m.display_name || '',
        bio: m.bio || '',
        homeMetro: m.home_metro || 'denver',
        showAttendance: m.show_attendance_default !== false,
      }
    },
    async saveMyProfile(edits) {
      const m = backend.members[memberId]
      m.display_name = edits.displayName
      m.bio = edits.bio || null
      m.home_metro = edits.homeMetro || null
      m.show_attendance_default = edits.showAttendance !== false
      return { userId: memberId, displayName: m.display_name, bio: m.bio, homeMetro: m.home_metro }
    },
    async markNotificationRead(id) {
      const rows = backend.notificationsByMember[memberId] || []
      backend.notificationsByMember[memberId] = rows.map((n) =>
        n.id === id ? { ...n, read: true } : n,
      )
      return {
        status: 'ready',
        notifications: normalizeNotifications(
          backend.notificationsByMember[memberId],
        ),
      }
    },
    async reportPost({ postId, authorId, category, description }) {
      backend.reports = [
        ...(backend.reports || []),
        { id: nextId('report'), postId, authorId, category, description },
      ]
      return { status: 'submitted' }
    },
    async blockMember(userId) {
      backend.blocks = [...(backend.blocks || []), [memberId, userId]]
      if (backend.follows[memberId]) backend.follows[memberId].delete(userId)
      if (backend.follows[userId]) backend.follows[userId].delete(memberId)
      return { blocked_id: userId }
    },
    async fetchTrustedContacts() {
      return (backend.trustedContacts || []).map((c) => ({ ...c }))
    },
    async addTrustedContact({ name, relationship }) {
      backend.trustedContacts = [
        ...(backend.trustedContacts || []),
        {
          id: nextId('contact'),
          contactName: name,
          relationship: relationship || '',
        },
      ]
      return backend.trustedContacts.map((c) => ({ ...c }))
    },
    async uploadMedia(file) {
      return refForFixtureFile(file)
    },
  }
}
