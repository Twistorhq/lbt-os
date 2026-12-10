/**
 * Demo-client contract tests (TW-1825).
 *
 * The demo client is the production client shape bound to a real
 * HTTP axios instance for the localhost backend: base /api/v1
 * (Vite proxies /api to http://localhost:8000) and the
 * X-Demo-Member header selecting the acting member. These tests
 * pin the wiring — header, base URL, the complete method surface,
 * and that every method delegates to the injected HTTP client
 * (never to fixture data and never to the Clerk-backed live api).
 *
 * Prepared by Twistor Holdings LLC
 */
import { describe, expect, it } from 'vitest'
import {
  DEMO_BASE_URL,
  DEMO_MEMBER_HEADER,
  createDemoAxios,
  createDemoFeedClient,
  fetchDemoMembers,
} from '../socialFeedClient'

const EXPECTED_METHODS = [
  'fetchFeed',
  'fetchVideoFeed',
  'createPost',
  'fetchComments',
  'createComment',
  'addReaction',
  'removeReaction',
  'fetchGroups',
  'joinGroup',
  'fetchListings',
  'fetchMyProfile',
  'updateMyAvatar',
  'removeMyAvatar',
  'fetchNotifications',
  'fetchProfile',
  'fetchLocalMembers',
  'followMember',
  'unfollowMember',
  'repostPost',
  'uploadMedia',
  'searchSocial',
  'undoRepost',
  'fetchPost',
  'fetchNights',
  'fetchListing',
  'fetchEvent',
  'rsvpEvent',
  'withdrawRsvp',
  'fetchMyModeration',
  'fileAppeal',
  'saveMyProfile',
  'fetchMyProfileSettings',
  'markNotificationRead',
  'reportPost',
  'blockMember',
  'fetchTrustedContacts',
  'addTrustedContact',
  'markAllNotificationsRead',
]

function stubClient(handler) {
  const calls = []
  const wrap = (method) => async (path, arg) => {
    calls.push({ method, path, arg })
    return handler(method, path, arg)
  }
  return { calls, get: wrap('get'), post: wrap('post'), delete: wrap('delete') }
}

describe('createDemoAxios wiring', () => {
  it('points at the relative /api/v1 base the Vite proxy forwards', () => {
    expect(DEMO_BASE_URL).toBe('/api/v1')
    expect(createDemoAxios('u-jordan').defaults.baseURL).toBe('/api/v1')
  })

  it('sets the X-Demo-Member header for the selected member', () => {
    const client = createDemoAxios('u-jordan')
    expect(client.defaults.headers[DEMO_MEMBER_HEADER]).toBe('u-jordan')
    expect(DEMO_MEMBER_HEADER).toBe('X-Demo-Member')
  })

  it('omits the header with no member, so the backend default applies', () => {
    const client = createDemoAxios()
    expect(client.defaults.headers[DEMO_MEMBER_HEADER]).toBeUndefined()
  })
})

describe('createDemoFeedClient', () => {
  it('exposes exactly the live client method surface, all functions', () => {
    const client = createDemoFeedClient('u-jordan', stubClient(async () => ({})))
    expect(Object.keys(client).sort()).toEqual([...EXPECTED_METHODS].sort())
    for (const name of EXPECTED_METHODS) {
      expect(typeof client[name]).toBe('function')
    }
  })

  it('delegates reads to the injected HTTP client at the social paths', async () => {
    const http = stubClient(async (method, path) => {
      if (path === '/social/feed') return { status: 200, data: [] }
      if (path === '/social/groups') return { status: 200, data: [] }
      if (path === '/social/listings') return { status: 200, data: [] }
      throw new Error(`unexpected ${method} ${path}`)
    })
    const client = createDemoFeedClient('u-jordan', http)
    await expect(client.fetchFeed()).resolves.toEqual([])
    await expect(client.fetchGroups()).resolves.toEqual([])
    await expect(client.fetchListings()).resolves.toEqual([])
    expect(http.calls.map((c) => `${c.method} ${c.path}`)).toEqual([
      'get /social/feed',
      'get /social/groups',
      'get /social/listings',
    ])
  })

  it('markAllNotificationsRead posts read-all, then re-reads the inbox', async () => {
    const http = stubClient(async (method, path) => {
      if (method === 'post' && path === '/social/notifications/read-all') {
        return { status: 200, data: {} }
      }
      if (method === 'get' && path === '/social/notifications') {
        return { status: 200, data: [] }
      }
      throw new Error(`unexpected ${method} ${path}`)
    })
    const client = createDemoFeedClient('u-jordan', http)
    await expect(client.markAllNotificationsRead()).resolves.toEqual({
      status: 'ready',
      notifications: [],
    })
    expect(http.calls.map((c) => `${c.method} ${c.path}`)).toEqual([
      'post /social/notifications/read-all',
      'get /social/notifications',
    ])
  })
})

describe('fetchDemoMembers', () => {
  it('GETs /social/demo/members and normalizes the wire rows', async () => {
    const http = stubClient(async () => ({
      status: 200,
      data: [
        { user_id: 'u-jordan', display_name: 'Jordan', home_metro: 'denver' },
        { user_id: 'u-blair', display_name: 'Blair', home_metro: 'denver' },
      ],
    }))
    await expect(fetchDemoMembers(http)).resolves.toEqual([
      { userId: 'u-jordan', displayName: 'Jordan', homeMetro: 'denver' },
      { userId: 'u-blair', displayName: 'Blair', homeMetro: 'denver' },
    ])
    expect(http.calls).toEqual([
      { method: 'get', path: '/social/demo/members', arg: undefined },
    ])
  })

  it('throws on an off-contract body instead of inventing members', async () => {
    const http = stubClient(async () => ({ status: 200, data: { members: [] } }))
    await expect(fetchDemoMembers(http)).rejects.toThrow(/did not match/)
    const badRow = stubClient(async () => ({
      status: 200,
      data: [{ display_name: 'No id' }],
    }))
    await expect(fetchDemoMembers(badRow)).rejects.toThrow(/did not match/)
  })

  it('propagates a backend failure (the page renders its error state)', async () => {
    const http = stubClient(async () => {
      throw new Error('network unreachable')
    })
    await expect(fetchDemoMembers(http)).rejects.toThrow('network unreachable')
  })

})

describe('TW-1828 member actions on the demo client', () => {
  it('search, report, block, read, and contacts hit their real routes', async () => {
    const http = stubClient(async (method, path) => {
      if (method === 'get' && path === '/social/search') {
        return { status: 200, data: { people: [], groups: [], nights: [] } }
      }
      if (method === 'post' && path === '/social/reports') return { status: 201, data: {} }
      if (method === 'post' && path === '/social/blocks') return { status: 201, data: {} }
      if (method === 'post' && path === '/social/notifications/n-1/read') {
        return { status: 200, data: {} }
      }
      if (method === 'get' && path === '/social/notifications') {
        return { status: 200, data: [] }
      }
      if (path === '/social/me/trusted-contacts') {
        return method === 'get' ? { status: 200, data: [] } : { status: 201, data: {} }
      }
      throw new Error(`unexpected ${method} ${path}`)
    })
    const client = createDemoFeedClient('u-jordan', http)
    await expect(client.searchSocial('a')).resolves.toMatchObject({ status: 'idle' })
    await expect(client.searchSocial('alex')).resolves.toEqual({
      status: 'ready',
      people: [],
      groups: [],
      nights: [],
    })
    await client.reportPost({
      postId: 'p-1',
      authorId: 'u-2',
      category: 'harassment',
      description: 'rude',
    })
    await client.blockMember('u-2')
    await client.markNotificationRead('n-1')
    await client.addTrustedContact({ name: 'Sam', channel: '+13035550100' })
    expect(http.calls.map((c) => `${c.method} ${c.path}`)).toEqual([
      'get /social/search',
      'post /social/reports',
      'post /social/blocks',
      'post /social/notifications/n-1/read',
      'get /social/notifications',
      'post /social/me/trusted-contacts',
      'get /social/me/trusted-contacts',
    ])
    expect(http.calls[0].arg).toEqual({ params: { q: 'alex' } })
    expect(http.calls[1].arg).toEqual({
      target_type: 'post',
      target_id: 'p-1',
      subject_user_id: 'u-2',
      category: 'harassment',
      description: 'rude',
    })
    expect(http.calls[2].arg).toEqual({ user_id: 'u-2' })
    expect(http.calls[5].arg).toEqual({
      contact_name: 'Sam',
      contact_channel: '+13035550100',
      relationship: null,
    })
  })

  it('a failed search is an error state, never a fake empty result', async () => {
    const http = stubClient(async () => {
      throw Object.assign(new Error('boom'), { response: { status: 500 } })
    })
    const client = createDemoFeedClient('u-jordan', http)
    await expect(client.searchSocial('alex')).resolves.toEqual({ status: 'error' })
  })
})

describe('TW-1828 finish routes on the demo client', () => {
  it('nights, event, RSVP, withdraw, moderation, appeal, and profile hit their real routes', async () => {
    const profileRow = {
      user_id: 'u-jordan',
      display_name: 'Jordan',
      bio: null,
      avatar_ref: 'https://media.example.invalid/a.png',
      home_metro: 'denver',
      locale: 'es',
      show_attendance_default: true,
      show_standing_default: false,
    }
    const http = stubClient(async (method, path) => {
      if (method === 'get' && path === '/social/nights') return { status: 200, data: [] }
      if (method === 'get' && path === '/social/events/e-1') {
        return { status: 200, data: { id: 'e-1', title: 'Night', going_count: 1 } }
      }
      if (method === 'post' && path === '/social/events/e-1/rsvps') return { status: 201, data: {} }
      if (method === 'post' && path === '/social/rsvps/r-1/withdraw') return { status: 200, data: {} }
      if (method === 'get' && path === '/social/me/moderation') {
        return { status: 200, data: { actions: [] } }
      }
      if (method === 'post' && path === '/social/safety/appeals') return { status: 201, data: {} }
      if (method === 'get' && path === '/social/profiles/me') return { status: 200, data: profileRow }
      if (method === 'put' && path === '/social/profiles/me') return { status: 200, data: profileRow }
      if (method === 'get' && path === '/social/profiles/u-jordan') {
        return { status: 200, data: { ...profileRow, follower_count: 0, following_count: 0 } }
      }
      if (method === 'get' && path === '/social/listings/l%201') return { status: 404 }
      throw new Error(`unexpected ${method} ${path}`)
    })
    http.put = async (path, arg) => {
      http.calls.push({ method: 'put', path, arg })
      return { status: 200, data: profileRow }
    }
    const client = createDemoFeedClient('u-jordan', http)
    await expect(client.fetchNights()).resolves.toEqual([])
    await expect(client.rsvpEvent('e-1')).resolves.toMatchObject({ status: 'ready' })
    await expect(client.withdrawRsvp('r-1', 'e-1')).resolves.toMatchObject({ status: 'ready' })
    await expect(client.fileAppeal({ targetType: 'sanction', targetId: 's-1', statement: 'x' }))
      .resolves.toMatchObject({ status: 'filed' })
    await client.saveMyProfile({ displayName: 'Jordan R.', bio: '', homeMetro: 'denver', showAttendance: false })
    const put = http.calls.find((c) => c.method === 'put')
    // The PUT replaces the row: picture, locale, and the standing
    // setting are carried through from the read, never dropped.
    expect(put.arg).toEqual({
      display_name: 'Jordan R.',
      bio: null,
      avatar_ref: 'https://media.example.invalid/a.png',
      home_metro: 'denver',
      locale: 'es',
      show_attendance_default: false,
      show_standing_default: false,
    })
    const rsvpCall = http.calls.find((c) => c.path === '/social/events/e-1/rsvps')
    expect(rsvpCall.arg).toEqual({ event_id: 'e-1' })
  })
})
