/**
 * Avatar client contract tests (TW-1829).
 *
 * The profile-picture save rides the contract documented on
 * TW-1829 for the backend round:
 *  - upload:   POST /social/media (existing) mints the ref
 *  - save:     PUT  /social/profiles/me/avatar  { avatar_ref }
 *    answers the member's own profile in the public shape; the
 *    server sets avatar_ref and creates the announcement post.
 * Until that route lands, its 404 resolves to the typed not-live
 * result so the editor says profile pictures are not live yet;
 * any other failure throws. The fixture client stands in for the
 * route with the same documented side effects, so the member flow
 * is provable before the backend round merges.
 *
 * Prepared by Twistor Holdings LLC
 */
import { describe, expect, it } from 'vitest'
import {
  AVATAR_PATH,
  createFixtureBackend,
  createFixtureFeedClient,
  fetchMyProfile,
  updateMyAvatar,
} from '../socialFeedClient'
import { FIXTURE_MEMBERS } from '../socialFeed'

function httpError(status) {
  const err = new Error(`HTTP ${status}`)
  err.response = { status }
  return err
}

function profileWire(overrides = {}) {
  return {
    user_id: 'u-me',
    display_name: 'Jordan Reyes',
    bio: null,
    avatar_ref: 'https://example.invalid/uploads/new-pic.png',
    home_metro: 'denver',
    follower_count: 4,
    following_count: 2,
    viewer_following: false,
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

describe('avatar save rides the documented contract', () => {
  it('PUTs { avatar_ref } to /social/profiles/me/avatar and normalizes the profile', async () => {
    const http = stubClient(async () => ({ data: profileWire() }))
    const result = await updateMyAvatar(http, 'https://example.invalid/uploads/new-pic.png')
    expect(http.calls).toEqual([
      {
        method: 'put',
        path: '/social/profiles/me/avatar',
        arg: { avatar_ref: 'https://example.invalid/uploads/new-pic.png' },
      },
    ])
    expect(AVATAR_PATH).toBe('/social/profiles/me/avatar')
    expect(result.status).toBe('ready')
    expect(result.profile.userId).toBe('u-me')
    expect(result.profile.avatarRef).toBe(
      'https://example.invalid/uploads/new-pic.png',
    )
  })

  it('404 resolves to the typed not-live result while the route is unbuilt', async () => {
    const http = stubClient(async () => {
      throw httpError(404)
    })
    await expect(updateMyAvatar(http, 'ref')).resolves.toEqual({
      status: 'not-live',
      profile: null,
    })
  })

  it('a 500 throws; it is never dressed up as not-live or as a save', async () => {
    const http = stubClient(async () => {
      throw httpError(500)
    })
    await expect(updateMyAvatar(http, 'ref')).rejects.toThrow('HTTP 500')
  })

  it('an off-contract 200 throws instead of inventing a profile', async () => {
    const http = stubClient(async () => ({ data: { nope: true } }))
    await expect(updateMyAvatar(http, 'ref')).rejects.toThrow(/contract/)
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

describe('fixture backend stands in for the route with its side effects', () => {
  it('saving a picture moves the profile and posts the announcement', async () => {
    const backend = createFixtureBackend()
    const client = createFixtureFeedClient(backend, FIXTURE_MEMBERS[0].user_id)
    const ref = 'https://example.invalid/uploads/jordan-new.png'

    const result = await client.updateMyAvatar(ref)
    expect(result.status).toBe('ready')
    expect(result.profile.avatarRef).toBe(ref)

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
})
