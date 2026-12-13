/**
 * Feed contract (TW-1823): the client-side shape of the Social card
 * feed, normalized from the TW-941 backend payloads
 * (backend/app/social service._post_out / _comment_out / _group_out /
 * _listing_card). A payload that does not match the contract
 * normalizes to null and the surface shows its error state; nothing
 * here invents data the server did not send.
 *
 * Two honest gaps ride along with this contract, both named on
 * TW-1823 for the backend lane:
 *  - The feed payload carries author_id only. Until a public profile
 *    read exists, other members' cards are labeled generically; the
 *    viewer's own posts resolve through /social/profiles/me.
 *  - There is no member notifications endpoint yet. The
 *    notification shape below is the proposed contract; the live
 *    client reports NOT_LIVE on a 404 and the panel says so.
 *
 * TW-1824 adds the integrated-format layer the founder directed
 * (Dec 9, 2026): one app, the member picks the format.
 *  - Formats: 'quick' (Twitter/Threads-style short post), 'update'
 *    (Facebook-style long-form), 'video' (media-first). The wire
 *    has no format field today — members create post_type 'update'
 *    posts — so format is a presentation contract derived from the
 *    post's own shape: a video media ref makes a video post, a body
 *    at or under QUICK_MAX_CHARS with no media is a quick post,
 *    everything else is an update. The composer enforces the same
 *    shapes at writing time (quick caps at QUICK_MAX_CHARS), so
 *    what a member writes in a format is what the feed renders.
 *  - Repost (TikTok-style fan-out): a repost is its own post whose
 *    payload carries repost_of (the original post, embedded) and
 *    reposted_by_id. The server fans a repost out to the feeds of
 *    everyone who follows the reposter; that fan-out is what makes
 *    local content spread hyper-local. The original carries
 *    repost_count and viewer_reposted. Proposed wire shape; the
 *    live client reports NOT_LIVE until Dre's endpoint lands.
 *  - Profiles and follows: the proposed public profile read carries
 *    viewer_following so cards and rails can render Follow /
 *    Following truthfully. NOT_LIVE until the endpoint lands.
 *
 * Prepared by Twistor Holdings LLC
 */

export const REACTION_KINDS = ['like', 'congrats', 'celebrate']

export const POST_FORMATS = ['quick', 'update', 'video']

/** A quick post is a short post: at or under this many characters. */
export const QUICK_MAX_CHARS = 280

/**
 * The fixed body the backend writes on a profile-picture
 * announcement post (TW-1829 §3). The announcement card's own
 * line ("{name} updated their profile picture") carries the same
 * news, so the card does not print the boilerplate a second time;
 * any other body a future version writes renders as written.
 */
export const PROFILE_PIC_ANNOUNCEMENT_BODY = 'New profile picture'

function isRecord(value) {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function str(value) {
  return typeof value === 'string' ? value : null
}

function count(value) {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0
    ? Math.floor(value)
    : 0
}

/** True when a media ref points at a directly playable video file. */
export function isVideoRef(ref) {
  return (
    typeof ref === 'string' &&
    /^https?:\/\//i.test(ref) &&
    /\.(mp4|webm|mov|m4v)(\?.*)?$/i.test(ref)
  )
}

/**
 * The integrated format of a normalized post (TW-1824): derived
 * from the post's own shape, never from a label the payload did
 * not earn. A repost wears the format of the post it carries.
 */
export function deriveFormat(post) {
  const carried = post.repostOf || post
  if (carried.mediaRefs.some(isVideoRef)) return 'video'
  if (
    carried.mediaRefs.length === 0 &&
    carried.body.trim().length <= QUICK_MAX_CHARS
  ) {
    return 'quick'
  }
  return 'update'
}

/**
 * The identity of one feed ENTRY (TW-1827). A repost fans out to
 * followers' timelines as the root post annotated with its
 * reposter (TW-1824 live shape): the same post id can appear in
 * one feed twice, once as itself and once carried by a repost, so
 * the post id alone does not identify an entry. A direct repost
 * post (the repostOf embed shape) already carries its own id and
 * keys by it. Lists, dedupe, and update matching key on this.
 */
export function feedEntryKey(post) {
  if (!post) return ''
  if (post.repostedById && !post.repostOf) {
    return `${post.id}::reposted::${post.repostedById}`
  }
  return post.id
}

/** Normalize one backend post payload; null when off-contract. */
export function normalizePost(raw) {
  if (!isRecord(raw)) return null
  const id = str(raw.id)
  const body = str(raw.body)
  if (!id || body === null) return null
  const rawCounts = isRecord(raw.reaction_counts) ? raw.reaction_counts : {}
  const reactionCounts = {}
  for (const kind of REACTION_KINDS) reactionCounts[kind] = count(rawCounts[kind])
  const viewerReactions = Array.isArray(raw.viewer_reactions)
    ? raw.viewer_reactions.filter((k) => REACTION_KINDS.includes(k))
    : []
  const post = {
    id,
    authorId: str(raw.author_id) || '',
    authorName: str(raw.author_name),
    groupId: str(raw.group_id),
    postType: str(raw.post_type) || 'update',
    body,
    mediaRefs: Array.isArray(raw.media_refs)
      ? raw.media_refs.filter((r) => typeof r === 'string')
      : [],
    visibility: str(raw.visibility) || 'group',
    createdAt: str(raw.created_at),
    reactionCounts,
    viewerReactions,
    commentCount: count(raw.comment_count),
    repostCount: count(raw.repost_count),
    viewerReposted: raw.viewer_reposted === true,
    repostedById: str(raw.reposted_by_id),
    repostedByName: str(raw.reposted_by_name),
    repostOf: null,
  }
  if (isRecord(raw.repost_of)) {
    // One level only: a repost of a repost carries the original.
    const original = normalizePost({ ...raw.repost_of, repost_of: null })
    if (original) post.repostOf = original
  }
  post.format = deriveFormat(post)
  return post
}

/**
 * Normalize one public profile payload (proposed contract,
 * TW-1824); null when off-contract. viewer_following is true or
 * false when the server says, null when it does not — the UI never
 * guesses a follow state.
 */
export function normalizeProfile(raw) {
  if (!isRecord(raw)) return null
  const userId = str(raw.user_id)
  if (!userId) return null
  return {
    userId,
    displayName: str(raw.display_name) || '',
    bio: str(raw.bio),
    avatarRef: str(raw.avatar_ref),
    homeMetro: str(raw.home_metro),
    followerCount: count(raw.follower_count),
    followingCount: count(raw.following_count),
    viewerFollowing:
      raw.viewer_following === true
        ? true
        : raw.viewer_following === false
          ? false
          : null,
  }
}

export function normalizeProfiles(raw) {
  if (!Array.isArray(raw)) return null
  return raw.map(normalizeProfile).filter((p) => p !== null)
}

/** Normalize a feed list; null when the payload is not a list. */
export function normalizeFeed(raw) {
  if (!Array.isArray(raw)) return null
  return raw.map(normalizePost).filter((p) => p !== null)
}

/** Normalize one backend comment payload; null when off-contract. */
export function normalizeComment(raw) {
  if (!isRecord(raw)) return null
  const id = str(raw.id)
  if (!id) return null
  return {
    id,
    postId: str(raw.post_id) || '',
    authorId: str(raw.author_id) || '',
    // A held or removed comment arrives as a tombstone with body null
    // for its own author (backend pattern 03); keep that distinction.
    body: typeof raw.body === 'string' ? raw.body : null,
    status: str(raw.status) || 'published',
    createdAt: str(raw.created_at),
  }
}

export function normalizeComments(raw) {
  if (!Array.isArray(raw)) return null
  return raw.map(normalizeComment).filter((c) => c !== null)
}

/** Normalize one backend group payload; null when off-contract. */
export function normalizeGroup(raw) {
  if (!isRecord(raw)) return null
  const id = str(raw.id)
  const name = str(raw.name)
  if (!id || !name) return null
  return {
    id,
    name,
    description: str(raw.description),
    category: str(raw.category) || '',
    memberCount: count(raw.member_count),
    bandLabel: str(raw.band_label),
    viewerRole: str(raw.viewer_role),
    viewerMembershipStatus: str(raw.viewer_membership_status),
  }
}

export function normalizeGroups(raw) {
  if (!Array.isArray(raw)) return null
  return raw.map(normalizeGroup).filter((g) => g !== null)
}

/** Normalize one backend event listing card; null when off-contract. */
export function normalizeListing(raw) {
  if (!isRecord(raw)) return null
  const id = str(raw.listing_id)
  const title = str(raw.title)
  if (!id || !title) return null
  return {
    id,
    title,
    startsAt: str(raw.starts_at),
    venueName: str(raw.venue_name),
    city: str(raw.city),
    neighborhood: str(raw.neighborhood),
    category: str(raw.category),
    bandLabel: str(raw.band_label),
    attributionText: str(raw.attribution_text),
    sourceUrl: str(raw.primary_source_url),
  }
}

export function normalizeListings(raw) {
  if (!Array.isArray(raw)) return null
  return raw.map(normalizeListing).filter((l) => l !== null)
}

/**
 * Proposed member-notification contract (backend gap, TW-1823).
 * kind: 'like' | 'comment' | 'group' | 'event' | 'safety'.
 */
export function normalizeNotification(raw) {
  if (!isRecord(raw)) return null
  const id = str(raw.id)
  const kind = str(raw.kind)
  const text = str(raw.text)
  if (!id || !kind || !text) return null
  return {
    id,
    kind,
    text,
    postId: str(raw.post_id),
    createdAt: str(raw.created_at),
    read: raw.read === true,
  }
}

export function normalizeNotifications(raw) {
  if (!Array.isArray(raw)) return null
  return raw.map(normalizeNotification).filter((n) => n !== null)
}

/** True when a media ref is a directly renderable image URL. */
export function isImageRef(ref) {
  return (
    typeof ref === 'string' &&
    /^https?:\/\//i.test(ref) &&
    /\.(png|jpe?g|gif|webp|avif)(\?.*)?$/i.test(ref)
  )
}

/**
 * Fixture payloads in the exact backend wire shape, for tests and
 * explicit previews only (the standing-client rule: fixture use is
 * visible at the call site; production wiring never uses these).
 */
export const FIXTURE_FEED = {
  me: {
    user_id: '00000000-0000-4000-8000-0000000000me',
    display_name: 'Jordan Reyes',
    bio: null,
    avatar_ref: null,
    home_metro: 'denver',
    locale: 'en',
  },
  posts: [
    {
      id: 'post-fixture-1',
      author_id: '00000000-0000-4000-8000-0000000000aa',
      group_id: 'group-fixture-1',
      post_type: 'update',
      body: 'LoHi run club is meeting at the Highland bridge Saturday at 8. Easy pace, coffee after. New faces welcome.',
      media_refs: [],
      visibility: 'group',
      audience_scope: 'group',
      created_at: '2026-12-09T15:30:00Z',
      reaction_counts: { like: 4, congrats: 0, celebrate: 1 },
      viewer_reactions: [],
      comment_count: 1,
    },
    {
      id: 'post-fixture-2',
      author_id: '00000000-0000-4000-8000-0000000000me',
      group_id: null,
      post_type: 'update',
      body: 'First night out with the Capitol Hill crew was a good one. Checked in, stayed together, home safe.',
      media_refs: [],
      visibility: 'metro',
      audience_scope: 'group',
      created_at: '2026-12-09T02:15:00Z',
      reaction_counts: { like: 9, congrats: 2, celebrate: 0 },
      viewer_reactions: ['like'],
      comment_count: 0,
    },
  ],
  comments: {
    'post-fixture-1': [
      {
        id: 'comment-fixture-1',
        post_id: 'post-fixture-1',
        author_id: '00000000-0000-4000-8000-0000000000bb',
        body: 'In. Bringing a friend who just moved here.',
        status: 'published',
        screening_verdict: 'clean',
        created_at: '2026-12-09T16:05:00Z',
      },
    ],
  },
  groups: [
    {
      id: 'group-fixture-1',
      name: 'LoHi Run Club',
      slug: 'lohi-run-club',
      description: 'Saturday miles, all paces.',
      category: 'outdoors',
      metro: 'denver',
      visibility: 'public',
      meetup_min_tier: 'none',
      min_age_band: '18_plus',
      band_label: '18+',
      created_by: '00000000-0000-4000-8000-0000000000aa',
      created_at: '2026-11-20T18:00:00Z',
      member_count: 132,
      viewer_role: 'member',
      viewer_membership_status: 'active',
    },
    {
      id: 'group-fixture-2',
      name: 'Capitol Hill Night Owls',
      slug: 'capitol-hill-night-owls',
      description: 'Late shows, gallery nights, and getting home together.',
      category: 'nightlife',
      metro: 'denver',
      visibility: 'public',
      meetup_min_tier: 'none',
      min_age_band: '21_plus',
      band_label: '21+',
      created_by: '00000000-0000-4000-8000-0000000000cc',
      created_at: '2026-11-28T18:00:00Z',
      member_count: 87,
      viewer_role: null,
      viewer_membership_status: null,
    },
  ],
  listings: [
    {
      listing_id: 'listing-fixture-1',
      title: 'Winter Lights at the Botanic Gardens',
      starts_at: '2026-12-31T23:00:00Z',
      ends_at: '2027-01-01T02:00:00Z',
      venue_name: 'Denver Botanic Gardens',
      city: 'Denver',
      neighborhood: 'Cheesman Park',
      category: 'festival',
      min_age_band: 'all_ages',
      band_label: 'All ages',
      attribution_text: 'Listed by Denver Botanic Gardens',
      primary_source_url: 'https://example.invalid/listing-fixture-1',
    },
  ],
  notifications: [
    {
      id: 'notif-fixture-1',
      kind: 'comment',
      text: 'A member commented on the post you are following in LoHi Run Club.',
      post_id: 'post-fixture-1',
      created_at: '2026-12-09T16:06:00Z',
      read: false,
    },
    {
      id: 'notif-fixture-2',
      kind: 'group',
      text: 'Capitol Hill Night Owls is open for new members.',
      post_id: null,
      created_at: '2026-12-09T12:00:00Z',
      read: false,
    },
  ],
}

/**
 * TW-1824 fixture additions: the integrated-format posts and the
 * local member set the follow / repost fan-out proofs run against.
 * Kept out of FIXTURE_FEED.posts so the TW-1823 feed fixtures stay
 * byte-identical; the fixture backend merges these in.
 *
 * The cast, all Denver metro:
 *  - me  Jordan Reyes (the viewer in TW-1823 fixtures)
 *  - aa  Alex Rivera — LoHi Run Club poster; the viewer follows Alex
 *  - bb  Blair Thompson — follows the viewer, in no fixture group
 *  - cc  Casey Nguyen — follows nobody; posts to connections only
 */
export const FIXTURE_MEMBERS = [
  {
    user_id: '00000000-0000-4000-8000-0000000000me',
    display_name: 'Jordan Reyes',
    bio: null,
    avatar_ref: null,
    home_metro: 'denver',
  },
  {
    user_id: '00000000-0000-4000-8000-0000000000aa',
    display_name: 'Alex Rivera',
    bio: 'LoHi run club, Saturday miles.',
    avatar_ref: null,
    home_metro: 'denver',
  },
  {
    user_id: '00000000-0000-4000-8000-0000000000bb',
    display_name: 'Blair Thompson',
    bio: 'New to Denver. Coffee first.',
    avatar_ref: null,
    home_metro: 'denver',
  },
  {
    user_id: '00000000-0000-4000-8000-0000000000cc',
    display_name: 'Casey Nguyen',
    bio: 'Porch sessions and night markets.',
    avatar_ref: null,
    home_metro: 'denver',
  },
]

export const FIXTURE_FORMAT_POSTS = [
  {
    id: 'post-fixture-3',
    author_id: '00000000-0000-4000-8000-0000000000aa',
    group_id: null,
    post_type: 'update',
    body: 'Sunset laps around the Highland loop. The light over the bridge at golden hour is the whole reason we run this route.',
    media_refs: ['https://example.invalid/clips/highland-loop.mp4'],
    visibility: 'metro',
    audience_scope: 'group',
    created_at: '2026-12-09T17:20:00Z',
    reaction_counts: { like: 12, congrats: 1, celebrate: 3 },
    viewer_reactions: [],
    comment_count: 0,
  },
  {
    id: 'post-fixture-4',
    author_id: '00000000-0000-4000-8000-0000000000bb',
    group_id: null,
    post_type: 'update',
    body: 'Coffee line at Huckleberry is short right now.',
    media_refs: [],
    visibility: 'metro',
    audience_scope: 'group',
    created_at: '2026-12-09T17:45:00Z',
    reaction_counts: { like: 2, congrats: 0, celebrate: 0 },
    viewer_reactions: [],
    comment_count: 0,
  },
  {
    id: 'post-fixture-5',
    author_id: '00000000-0000-4000-8000-0000000000cc',
    group_id: null,
    post_type: 'update',
    body: 'Porch session at my place Friday: two guitars, a cooler, and the good string lights. People I am connected with are welcome; bring a chair.',
    media_refs: [],
    visibility: 'connections',
    audience_scope: 'connections',
    created_at: '2026-12-09T18:05:00Z',
    reaction_counts: { like: 3, congrats: 0, celebrate: 1 },
    viewer_reactions: [],
    comment_count: 0,
  },
  {
    id: 'post-fixture-6',
    author_id: '00000000-0000-4000-8000-0000000000aa',
    group_id: null,
    post_type: 'update',
    body: 'Bridge sprints at dawn, thirty seconds on, ninety off. Filmed the last set so you can see the form we are after.',
    media_refs: ['https://example.invalid/clips/bridge-sprints.mp4'],
    visibility: 'metro',
    audience_scope: 'group',
    created_at: '2026-12-09T18:30:00Z',
    reaction_counts: { like: 7, congrats: 0, celebrate: 2 },
    viewer_reactions: [],
    comment_count: 0,
  },
]


/**
 * Nights (TW-1828 finish): the composite read over two SIBLING kinds
 * (TW-1830 settlement). Every card keeps its kind, and `key` is
 * kind:id so a member event and a listing can never collide. Shared
 * fields first; kind-specific fields only on their kind. A listing
 * card never carries friendsGoing, goingCount, or an RSVP status: the
 * fields are ABSENT (undefined), not empty, so no surface can imply
 * social proof or an RSVP that does not exist.
 */
export function normalizeNight(raw) {
  if (!isRecord(raw)) return null
  const kind = str(raw.kind)
  const id = str(raw.id)
  const title = str(raw.title)
  if (!id || !title || (kind !== 'member_event' && kind !== 'listing')) return null
  const shared = {
    kind,
    id,
    key: `${kind}:${id}`,
    title,
    startsAt: str(raw.starts_at),
    endsAt: str(raw.ends_at),
    venueLabel: str(raw.venue_label),
    city: str(raw.city),
  }
  if (kind === 'listing') {
    return {
      ...shared,
      neighborhood: str(raw.neighborhood),
      bandLabel: str(raw.band_label),
      attributionText: str(raw.attribution_text),
      sourceUrl: str(raw.primary_source_url),
    }
  }
  return {
    ...shared,
    groupId: str(raw.group_id),
    groupName: str(raw.group_name),
    hostName: str(raw.host_display_name),
    isHost: raw.is_host === true,
    goingCount: count(raw.going_count),
    friendsGoing: normalizeFriendsGoing(raw.friends_going),
    friendsGoingCount: count(raw.friends_going_count),
    viewerRsvpStatus: str(raw.viewer_rsvp_status),
  }
}

export function normalizeNights(raw) {
  if (!Array.isArray(raw)) return null
  return raw.map(normalizeNight).filter((n) => n !== null)
}

function normalizeFriendsGoing(raw) {
  if (!Array.isArray(raw)) return []
  return raw
    .filter((f) => isRecord(f) && str(f.user_id) && str(f.display_name))
    .map((f) => ({ userId: str(f.user_id), displayName: str(f.display_name) }))
}

/** Member-event detail (GET /social/events/{id}) for the night page. */
export function normalizeEventDetail(raw) {
  if (!isRecord(raw)) return null
  const id = str(raw.id)
  const title = str(raw.title)
  if (!id || !title) return null
  const rsvp = isRecord(raw.viewer_rsvp)
    ? { id: str(raw.viewer_rsvp.id), status: str(raw.viewer_rsvp.status) }
    : null
  return {
    kind: 'member_event',
    id,
    title,
    description: str(raw.description),
    startsAt: str(raw.starts_at),
    endsAt: str(raw.ends_at),
    rsvpOpensAt: str(raw.rsvp_opens_at),
    capacity: typeof raw.capacity === 'number' ? raw.capacity : null,
    goingCount: count(raw.going_count),
    venueType: str(raw.venue_type),
    venueLabel: str(raw.venue_name),
    city: str(raw.coarse_area),
    bandLabel: str(raw.band_label),
    status: str(raw.status),
    isHost: raw.is_host === true,
    viewerRsvp: rsvp && rsvp.id ? rsvp : null,
    groupId: str(raw.group_id),
    groupName: str(raw.group_name),
    hostName: str(raw.host_display_name),
    friendsGoing: normalizeFriendsGoing(raw.friends_going),
    friendsGoingCount: count(raw.friends_going_count),
    hasEnded: raw.has_ended === true,
  }
}

/** The member's own moderation read (GET /social/me/moderation). */
export function normalizeModeration(raw) {
  if (!isRecord(raw) || !Array.isArray(raw.actions)) return null
  return raw.actions
    .filter((a) => isRecord(a) && str(a.id) && isRecord(a.appeal))
    .map((a) => ({
      id: str(a.id),
      targetType: a.target_type === 'ban' ? 'ban' : 'sanction',
      level: str(a.level),
      scope: str(a.scope),
      reasonCategory: str(a.reason_category),
      groupName: str(a.group_name),
      createdAt: str(a.created_at) || str(a.issued_at),
      expiresAt: str(a.expires_at),
      appeal: {
        state: str(a.appeal.state) || 'not_appealable',
        canFile: a.appeal.can_file === true,
        appealsDecided: count(a.appeal.appeals_decided),
        appealsMax: count(a.appeal.appeals_max),
        nextEligibleAt: str(a.appeal.next_eligible_at),
      },
      myAppeals: Array.isArray(a.my_appeals)
        ? a.my_appeals
            .filter((x) => isRecord(x) && str(x.id))
            .map((x) => ({
              id: str(x.id),
              status: str(x.status),
              statement: str(x.statement),
              createdAt: str(x.created_at),
              slaDueAt: str(x.sla_due_at),
              decidedAt: str(x.decided_at),
            }))
        : [],
    }))
}
