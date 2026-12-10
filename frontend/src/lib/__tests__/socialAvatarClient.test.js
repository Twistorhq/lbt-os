/**
 * Avatar client contract tests (TW-1829).
 *
 * The profile-picture flow rides Dre's backend contract
 * (docs/evidence/TW-1829-profile-pictures.tdd.md §3 on his
 * branch):
 *  - save:  POST /social/profiles/me/avatar, multipart, field
 *    `file`. One call uploads, sets the avatar, and posts the
 *    announcement when the picture changed. 200 answers the
 *    envelope { profile, avatar_changed, announcement_post }.
 *  - clear: DELETE the same path; never posts; same envelope.
 * Identical bytes dedupe server-side (avatar_changed false,
 * announcement_post null), so the client just reflects the
 * envelope. A 404 resolves to the typed not-live result so the
 * editor says profile pictures are not live yet while the route
 * is unmerged; any other failure throws. The fixture client
 * stands in for the route with the same documented behavior, so
 * the member flow is provable before the backend merges.
 *
 * Prepared by Twistor Holdings LLC
 */
import { describe, expect, it } from 'vitest'
import {
  AVATAR_PATH,
  createFixtureBackend,
  createFixtureFeedClient,
  fetchMyProfile,
  removeMyAvatar,
  updateMyAvatar,
} from '../socialFeedClient'
import { FIXTURE_MEMBERS } from '../socialFeed'

function httpError(status) {
  const err = new Error(`HTTP ${status}`)
  err.response = { status }
  return err
}

const NEW_REF = 'https://example.invalid/uploads/new-pic.png'

function profileWire(overrides = {}) {
  return {
    user_id: 'u-me',
    display_name: 'Jordan Reyes',
    bio: null,
    avatar_ref: NEW_REF,
    home_metro: 'denver',
    locale: 'en',
    show_attendance_default: true,
    show_standing_default: true,
    created_at: '2026-12-01T00:00:00Z',
    updated_at: '2026-12-09T19:00:00Z',
    ...overrides,
  }
}

function announcementWire(overrides = {}) {
  return {
    id: 'post-ann-1',
    author_id: 'u-me',
    group_id: null,
    post_type: 'profile_picture',
    body: 'New profile picture',
    media_refs: [NEW_REF],
    visibility: 'metro',
    audience_scope: 'group',
    created_at: '2026-12-09T19:00:00Z',
    reaction_counts: { like: 0, congrats: 0, celebrate: 0 },
    viewer_reactions: [],
    comment_count: 0,
    ...overrides,
  }
}

/** A stub client that records calls and answers from a handler. */
function stubClient(handler) {
  const calls = []
  const wrap = (method) => async (path, arg) => {
    calls.push({ method, path, arg })
    return handler(method, path, arg)
  }
  return {
    calls,
    get: wrap('get'),
    post: wrap('post'),
    put: wrap('put'),
    delete: wrap('delete'),
  }
}

describe('avatar save rides Dre\'s contract', () => {
  it('POSTs the file as multipart form field `file` and normalizes the envelope', async () => {
    const http = stubClient(async () => ({
      data: {
        profile: profileWire(),
        avatar_changed: true,
        announcement_post: announcementWire(),
      },
    }))
    const file = new File(['pixels'], 'new-pic.png', { type: 'image/png' })
    const result = await updateMyAvatar(http, file)
    expect(http.calls).toHaveLength(1)
    expect(http.calls[0].method).toBe('post')
    expect(http.calls[0].path).toBe('/social/profiles/me/avatar')
    expect(AVATAR_PATH).toBe('/social/profiles/me/avatar')
    expect(http.calls[0].arg).toBeInstanceOf(FormData)
    expect(http.calls[0].arg.get('file')).toBe(file)
    expect(result.status).toBe('ready')
    expect(result.profile.userId).toBe('u-me')
    expect(result.profile.avatarRef).toBe(NEW_REF)
    expect(result.avatarChanged).toBe(true)
    expect(result.announcementPost.postType).toBe('profile_picture')
    expect(result.announcementPost.mediaRefs).toEqual([NEW_REF])
  })

  it('an unchanged picture answers avatar_changed false and no announcement', async () => {
    const http = stubClient(async () => ({
      data: {
        profile: profileWire(),
        avatar_changed: false,
        announcement_post: null,
      },
    }))
    const result = await updateMyAvatar(
      http,
      new File(['pixels'], 'new-pic.png'),
    )
    expect(result.status).toBe('ready')
    expect(result.avatarChanged).toBe(false)
    expect(result.announcementPost).toBeNull()
  })

  it('404 resolves to the typed not-live result while the route is unmerged', async () => {
    const http = stubClient(async () => {
      throw httpError(404)
    })
    await expect(
      updateMyAvatar(http, new File(['pixels'], 'x.png')),
    ).resolves.toEqual({
      status: 'not-live',
      profile: null,
      avatarChanged: false,
      announcementPost: null,
    })
  })

  it('a 500 throws; it is never dressed up as not-live or as a save', async () => {
    const http = stubClient(async () => {
      throw httpError(500)
    })
    await expect(
      updateMyAvatar(http, new File(['pixels'], 'x.png')),
    ).rejects.toThrow('HTTP 500')
  })

  it('an off-contract 200 throws instead of inventing a profile', async () => {
    const http = stubClient(async () => ({ data: { nope: true } }))
    await expect(
      updateMyAvatar(http, new File(['pixels'], 'x.png')),
    ).rejects.toThrow(/contract/)
  })

  it('DELETE clears through the same envelope and never carries an announcement', async () => {
    const http = stubClient(async () => ({
      data: {
        profile: profileWire({ avatar_ref: null }),
        avatar_changed: true,
        announcement_post: null,
      },
    }))
    const result = await removeMyAvatar(http)
    expect(http.calls).toEqual([
      { method: 'delete', path: '/social/profiles/me/avatar', arg: undefined },
    ])
    expect(result.status).toBe('ready')
    expect(result.profile.avatarRef).toBeNull()
    expect(result.avatarChanged).toBe(true)
    expect(result.announcementPost).toBeNull()
  })
})

describe('my-profile read carries the avatar', () => {
  it('fetchMyProfile surfaces avatar_ref, bio, and home metro', async () => {
    const http = stubClient(async () => ({
      data: {
        user_id: 'u-me',
        display_name: 'Jordan Reyes',
        bio: 'Here for the night markets.',
        avatar_ref: 'https://example.invalid/uploads/me.jpg',
        home_metro: 'denver',
        locale: 'en',
      },
    }))
    await expect(fetchMyProfile(http)).resolves.toEqual({
      userId: 'u-me',
      displayName: 'Jordan Reyes',
      bio: 'Here for the night markets.',
      avatarRef: 'https://example.invalid/uploads/me.jpg',
      homeMetro: 'denver',
    })
  })
})

describe('fixture backend stands in for the route with its behavior', () => {
  it('saving a picture moves the profile and posts the announcement', async () => {
    const backend = createFixtureBackend()
    const client = createFixtureFeedClient(backend, FIXTURE_MEMBERS[0].user_id)
    const ref = 'https://example.invalid/uploads/jordan-new.png'

    const result = await client.updateMyAvatar(
      new File(['pixels'], 'jordan-new.png', { type: 'image/png' }),
    )
    expect(result.status).toBe('ready')
    expect(result.profile.avatarRef).toBe(ref)
    expect(result.avatarChanged).toBe(true)
    expect(result.announcementPost.postType).toBe('profile_picture')
    expect(result.announcementPost.body).toBe('New profile picture')
    expect(result.announcementPost.mediaRefs).toEqual([ref])

    const me = await client.fetchMyProfile()
    expect(me.avatarRef).toBe(ref)

    const profile = await client.fetchProfile(FIXTURE_MEMBERS[0].user_id)
    expect(profile.profile.avatarRef).toBe(ref)

    const feed = await client.fetchFeed()
    const announcement = feed.find((p) => p.postType === 'profile_picture')
    expect(announcement).toBeTruthy()
    expect(announcement.authorId).toBe(FIXTURE_MEMBERS[0].user_id)
    expect(announcement.mediaRefs).toEqual([ref])
    // The announcement is the newest post: the feed serves it first.
    expect(feed[0].id).toBe(announcement.id)
  })

  it('re-saving the identical picture dedupes: no change, no second post', async () => {
    const backend = createFixtureBackend()
    const client = createFixtureFeedClient(backend, FIXTURE_MEMBERS[0].user_id)
    const file = () => new File(['pixels'], 'jordan-new.png')

    const first = await client.updateMyAvatar(file())
    expect(first.avatarChanged).toBe(true)
    const second = await client.updateMyAvatar(file())
    expect(second.status).toBe('ready')
    expect(second.avatarChanged).toBe(false)
    expect(second.announcementPost).toBeNull()

    const feed = await client.fetchFeed()
    expect(
      feed.filter((p) => p.postType === 'profile_picture'),
    ).toHaveLength(1)
  })

  it('clearing removes the picture, reports the change, and posts nothing', async () => {
    const backend = createFixtureBackend()
    const client = createFixtureFeedClient(backend, FIXTURE_MEMBERS[0].user_id)
    await client.updateMyAvatar(new File(['pixels'], 'jordan-new.png'))
    const postsBefore = (await client.fetchFeed()).length

    const cleared = await client.removeMyAvatar()
    expect(cleared.status).toBe('ready')
    expect(cleared.profile.avatarRef).toBeNull()
    expect(cleared.avatarChanged).toBe(true)
    expect(cleared.announcementPost).toBeNull()
    expect((await client.fetchFeed()).length).toBe(postsBefore)
    expect((await client.fetchMyProfile()).avatarRef).toBeNull()

    const again = await client.removeMyAvatar()
    expect(again.avatarChanged).toBe(false)
  })
})
