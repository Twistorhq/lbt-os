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
 * Prepared by Twistor Holdings LLC
 */

export const REACTION_KINDS = ['like', 'congrats', 'celebrate']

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
  return {
    id,
    authorId: str(raw.author_id) || '',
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
  }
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
