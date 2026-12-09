/**
 * Live-client contract tests (TW-1824 reconciliation).
 *
 * The live feed client is exercised against a recording stub HTTP
 * client so the exact paths and payloads it emits are pinned to
 * the merged backend's established contracts:
 *  - follow:   POST   /social/follows            { user_id }
 *  - unfollow: DELETE /social/follows/{followee_id}
 *  - the follow state every surface renders comes back through
 *    the public profile read's viewer_following.
 *  - the local member directory resolves to typed ready /
 *    not-live / error results: 404 is not-live, any other failure
 *    (today's 422 included) is the honest error state, and a 200
 *    in the documented profile-list shape is ready.
 *
 * Prepared by Twistor Holdings LLC
 */
import { describe, expect, it } from 'vitest'
import {
  fetchLocalMembers,
  fetchProfile,
  followMember,
  unfollowMember,
} from '../socialFeedClient'

function httpError(status) {
  const err = new Error(`HTTP ${status}`)
  err.response = { status }
  return err
}

function profileWire(userId, viewerFollowing) {
  return {
    user_id: userId,
    display_name: 'Casey Nguyen',
    bio: null,
    avatar_ref: null,
    home_metro: 'denver',
    follower_count: 3,
    following_count: 1,
    viewer_following: viewerFollowing,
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
    delete: wrap('delete'),
  }
}

describe('follow / unfollow ride the backend /follows contract', () => {
  it('follow posts { user_id } to /social/follows, then re-reads the profile', async () => {
    const client = stubClient(async (method, path) => {
      if (method === 'post' && path === '/social/follows') {
        return { status: 201, data: { following: true } }
      }
      if (method === 'get' && path === '/social/profiles/u-casey') {
        return { status: 200, data: profileWire('u-casey', true) }
      }
      throw new Error(`unexpected ${method} ${path}`)
    })
    const result = await followMember(client, 'u-casey')
    expect(client.calls).toEqual([
      { method: 'post', path: '/social/follows', arg: { user_id: 'u-casey' } },
      { method: 'get', path: '/social/profiles/u-casey', arg: undefined },
    ])
    expect(result.status).toBe('ready')
    expect(result.profile.viewerFollowing).toBe(true)
  })

  it('unfollow deletes /social/follows/{followee_id}, then re-reads the profile', async () => {
    const client = stubClient(async (method, path) => {
      if (method === 'delete' && path === '/social/follows/u-casey') {
        return { status: 200, data: { following: false } }
      }
      if (method === 'get' && path === '/social/profiles/u-casey') {
        return { status: 200, data: profileWire('u-casey', false) }
      }
      throw new Error(`unexpected ${method} ${path}`)
    })
    const result = await unfollowMember(client, 'u-casey')
    expect(client.calls).toEqual([
      { method: 'delete', path: '/social/follows/u-casey', arg: undefined },
      { method: 'get', path: '/social/profiles/u-casey', arg: undefined },
    ])
    expect(result.status).toBe('ready')
    expect(result.profile.viewerFollowing).toBe(false)
  })

  it('a 404 from the follows routes throws (unavailable member), never a not-live result', async () => {
    // Only the write throws; the profile re-read would succeed, so
    // a not-live result here could only come from the write path
    // being (wrongly) mapped.
    const client = stubClient(async (method, path) => {
      if (method === 'get') {
        return { status: 200, data: profileWire('u-gone', false) }
      }
      throw httpError(404)
    })
    await expect(followMember(client, 'u-gone')).rejects.toMatchObject({
      response: { status: 404 },
    })
    expect(client.calls).toHaveLength(1)
    await expect(unfollowMember(client, 'u-gone')).rejects.toMatchObject({
      response: { status: 404 },
    })
    expect(client.calls).toHaveLength(2)
  })

  it('a 500 from the follows routes throws too', async () => {
    const client = stubClient(async (method, path) => {
      if (method === 'get') {
        return { status: 200, data: profileWire('u-casey', true) }
      }
      throw httpError(500)
    })
    await expect(followMember(client, 'u-casey')).rejects.toMatchObject({
      response: { status: 500 },
    })
    expect(client.calls).toHaveLength(1)
  })

  it('never calls the retired /profiles/{id}/follow paths', async () => {
    const client = stubClient(async (method, path) => {
      if (method === 'get') {
        return { status: 200, data: profileWire('u-casey', true) }
      }
      return { status: 201, data: {} }
    })
    await followMember(client, 'u-casey')
    await unfollowMember(client, 'u-casey')
    for (const call of client.calls) {
      expect(call.path).not.toMatch(/\/profiles\/[^/]+\/follow/)
      expect(call.path.endsWith('/follow')).toBe(false)
    }
  })
})

describe('local member directory typed states', () => {
  it('a 200 in the documented profile-list shape is ready, viewer_following carried', async () => {
    const client = stubClient(async () => ({
      status: 200,
      data: [profileWire('u-casey', true), profileWire('u-blair', false)],
    }))
    const result = await fetchLocalMembers(client)
    expect(result.status).toBe('ready')
    expect(result.members.map((m) => m.userId)).toEqual(['u-casey', 'u-blair'])
    expect(result.members[0].viewerFollowing).toBe(true)
    expect(result.members[1].viewerFollowing).toBe(false)
  })

  it('404 resolves to the typed not-live result', async () => {
    const client = stubClient(async () => {
      throw httpError(404)
    })
    await expect(fetchLocalMembers(client)).resolves.toEqual({
      status: 'not-live',
      members: [],
    })
  })

  it('422 (today\u2019s swallowed-route answer) resolves to the typed error result, not a throw', async () => {
    const client = stubClient(async () => {
      throw httpError(422)
    })
    await expect(fetchLocalMembers(client)).resolves.toEqual({
      status: 'error',
      members: [],
    })
  })

  it('a 500 and an off-contract 200 also resolve to the typed error result', async () => {
    const failing = stubClient(async () => {
      throw httpError(500)
    })
    await expect(fetchLocalMembers(failing)).resolves.toEqual({
      status: 'error',
      members: [],
    })
    const offContract = stubClient(async () => ({
      status: 200,
      data: { members: [] },
    }))
    await expect(fetchLocalMembers(offContract)).resolves.toEqual({
      status: 'error',
      members: [],
    })
  })

  it('a network failure (no response at all) also resolves to the typed error result', async () => {
    const client = stubClient(async () => {
      throw new Error('network unreachable')
    })
    await expect(fetchLocalMembers(client)).resolves.toEqual({
      status: 'error',
      members: [],
    })
  })
})

describe('profile read keeps its own typing', () => {
  it('404 on the profile read is still the typed not-live result', async () => {
    const client = stubClient(async () => {
      throw httpError(404)
    })
    await expect(fetchProfile(client, 'u-gone')).resolves.toEqual({
      status: 'not-live',
      profile: null,
    })
  })
})
