/**
 * Feed client (TW-1823).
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
 * Prepared by Twistor Holdings LLC
 */
import api from './api'
import {
  FIXTURE_FEED,
  normalizeComment,
  normalizeComments,
  normalizeFeed,
  normalizeGroups,
  normalizeListings,
  normalizeNotifications,
  normalizePost,
} from './socialFeed'

export const FEED_PATH = '/social/feed'
export const POSTS_PATH = '/social/posts'
export const GROUPS_PATH = '/social/groups'
export const LISTINGS_PATH = '/social/listings'
export const MY_PROFILE_PATH = '/social/profiles/me'
export const NOTIFICATIONS_PATH = '/social/notifications'

function offContract(what) {
  return new Error(`${what} response did not match the TW-1823 contract`)
}

export async function fetchFeed(client = api, { groupId = null } = {}) {
  const params = groupId ? { group_id: groupId } : {}
  const response = await client.get(FEED_PATH, { params })
  const feed = normalizeFeed(response.data)
  if (!feed) throw offContract('feed')
  return feed
}

export async function createPost(client = api, { body, groupId = null }) {
  const payload = groupId
    ? { body, group_id: groupId, visibility: 'group', audience_scope: 'group' }
    : { body, group_id: null, visibility: 'metro', audience_scope: 'group' }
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
    if (err && err.response && err.response.status === 404) {
      return { status: 'not-live', notifications: [] }
    }
    throw err
  }
}

/**
 * The live client as one injectable object, the shape every feed
 * component consumes. Tests and previews inject
 * createFixtureFeedClient() instead; the default is always this.
 */
export const liveFeedClient = {
  fetchFeed: (opts) => fetchFeed(api, opts),
  createPost: (args) => createPost(api, args),
  fetchComments: (postId) => fetchComments(api, postId),
  createComment: (postId, body) => createComment(api, postId, body),
  addReaction: (postId, kind) => addReaction(api, postId, kind),
  removeReaction: (postId, kind) => removeReaction(api, postId, kind),
  fetchGroups: () => fetchGroups(api),
  joinGroup: (groupId) => joinGroup(api, groupId),
  fetchListings: () => fetchListings(api),
  fetchMyProfile: () => fetchMyProfile(api),
  fetchNotifications: () => fetchNotifications(api),
  async markAllNotificationsRead() {
    await api.post(`${NOTIFICATIONS_PATH}/read-all`, {})
    return fetchNotifications(api)
  },
}

/**
 * Explicit fixture-backed client for tests and previews. Implements
 * the whole feed surface in memory against the FIXTURE_FEED wire
 * payloads, including the proposed notifications contract, so the
 * member flow can be exercised end to end before every backend gap
 * closes. Production wiring never uses this client.
 */
export function createFixtureFeedClient() {
  const state = {
    posts: FIXTURE_FEED.posts.map((p) => ({ ...p })),
    comments: Object.fromEntries(
      Object.entries(FIXTURE_FEED.comments).map(([k, v]) => [
        k,
        v.map((c) => ({ ...c })),
      ]),
    ),
    groups: FIXTURE_FEED.groups.map((g) => ({ ...g })),
    notifications: FIXTURE_FEED.notifications.map((n) => ({ ...n })),
    seq: 0,
  }
  const nextId = (prefix) => `${prefix}-fixture-new-${(state.seq += 1)}`
  const now = () => new Date().toISOString()

  function postOut(post) {
    const comments = state.comments[post.id] || []
    return {
      ...post,
      comment_count: comments.filter((c) => c.status === 'published').length,
    }
  }

  return {
    async fetchFeed({ groupId = null } = {}) {
      const rows = groupId
        ? state.posts.filter((p) => p.group_id === groupId)
        : state.posts
      return normalizeFeed(rows.map(postOut))
    },
    async createPost({ body, groupId = null }) {
      const post = {
        id: nextId('post'),
        author_id: FIXTURE_FEED.me.user_id,
        group_id: groupId,
        post_type: 'update',
        body,
        media_refs: [],
        visibility: groupId ? 'group' : 'metro',
        audience_scope: 'group',
        created_at: now(),
        reaction_counts: { like: 0, congrats: 0, celebrate: 0 },
        viewer_reactions: [],
        comment_count: 0,
      }
      state.posts = [post, ...state.posts]
      return normalizePost(postOut(post))
    },
    async fetchComments(postId) {
      return normalizeComments(state.comments[postId] || [])
    },
    async createComment(postId, body) {
      const comment = {
        id: nextId('comment'),
        post_id: postId,
        author_id: FIXTURE_FEED.me.user_id,
        body,
        status: 'published',
        screening_verdict: 'clean',
        created_at: now(),
      }
      state.comments[postId] = [...(state.comments[postId] || []), comment]
      return normalizeComment(comment)
    },
    async addReaction(postId, kind) {
      const post = state.posts.find((p) => p.id === postId)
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
      const post = state.posts.find((p) => p.id === postId)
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
      return normalizeGroups(state.groups)
    },
    async joinGroup(groupId) {
      state.groups = state.groups.map((g) =>
        g.id === groupId
          ? {
              ...g,
              viewer_role: 'member',
              viewer_membership_status: 'active',
              member_count: g.member_count + 1,
            }
          : g,
      )
      return normalizeGroups(state.groups)
    },
    async fetchListings() {
      return normalizeListings(FIXTURE_FEED.listings)
    },
    async fetchMyProfile() {
      return {
        userId: FIXTURE_FEED.me.user_id,
        displayName: FIXTURE_FEED.me.display_name,
      }
    },
    async fetchNotifications() {
      return {
        status: 'ready',
        notifications: normalizeNotifications(state.notifications),
      }
    },
    async markAllNotificationsRead() {
      state.notifications = state.notifications.map((n) => ({ ...n, read: true }))
      return {
        status: 'ready',
        notifications: normalizeNotifications(state.notifications),
      }
    },
  }
}
