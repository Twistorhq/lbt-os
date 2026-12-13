// Prepared by Twistor Holdings LLC.
// Founder redesign (Dec 13 2026): the shared read cache behind the
// mounted surfaces. One read per question; writes always clear.
import { describe, expect, it } from 'vitest'
import { isReadMethod, withReadCache } from '../socialReadCache'

function counting(impl = {}) {
  const calls = {}
  const client = {}
  const base = {
    fetchFeed: async (opts) => [{ id: 'p1', opts }],
    fetchMyProfile: async () => ({ userId: 'u1' }),
    searchSocial: async (q) => ({ q }),
    createPost: async (args) => ({ id: 'new', ...args }),
    addReaction: async (id) => ({ id }),
    ...impl,
  }
  for (const [k, fn] of Object.entries(base)) {
    client[k] = (...a) => {
      calls[k] = (calls[k] || 0) + 1
      return fn(...a)
    }
  }
  return { client, calls }
}

describe('isReadMethod', () => {
  it('classifies fetch* and search* as reads, everything else as writes', () => {
    expect(isReadMethod('fetchFeed')).toBe(true)
    expect(isReadMethod('searchSocial')).toBe(true)
    expect(isReadMethod('createPost')).toBe(false)
    expect(isReadMethod('followMember')).toBe(false)
    expect(isReadMethod('fetcher')).toBe(false)
  })
})

describe('withReadCache', () => {
  it('shares one network read between concurrent identical asks', async () => {
    const { client, calls } = counting()
    const c = withReadCache(client)
    const [a, b, d] = await Promise.all([
      c.fetchFeed({ groupId: null }),
      c.fetchFeed({ groupId: null }),
      c.fetchFeed({ groupId: null }),
    ])
    expect(calls.fetchFeed).toBe(1)
    expect(a).toBe(b)
    expect(b).toBe(d)
    expect(c.readCache.stats).toEqual({ network: 1, shared: 2 })
  })

  it('keys on arguments: a group filter is its own read', async () => {
    const { client, calls } = counting()
    const c = withReadCache(client)
    await c.fetchFeed({ groupId: null })
    await c.fetchFeed({ groupId: 'g1' })
    expect(calls.fetchFeed).toBe(2)
  })

  it('expires after the ttl', async () => {
    let t = 0
    const { client, calls } = counting()
    const c = withReadCache(client, { ttlMs: 1000, now: () => t })
    await c.fetchMyProfile()
    t = 999
    await c.fetchMyProfile()
    expect(calls.fetchMyProfile).toBe(1)
    t = 1000
    await c.fetchMyProfile()
    expect(calls.fetchMyProfile).toBe(2)
  })

  it('never caches a failed read', async () => {
    let fail = true
    const { client, calls } = counting({
      fetchFeed: async () => {
        if (fail) throw new Error('down')
        return []
      },
    })
    const c = withReadCache(client)
    let threw = false
    try {
      await c.fetchFeed({ groupId: null })
    } catch {
      threw = true
    }
    expect(threw).toBe(true)
    fail = false
    expect(await c.fetchFeed({ groupId: null })).toEqual([])
    expect(calls.fetchFeed).toBe(2)
  })

  it('a write clears every cached read and tells subscribers its name', async () => {
    const { client, calls } = counting()
    const c = withReadCache(client)
    const heard = []
    const off = c.readCache.subscribe((m) => heard.push(m))
    await c.fetchFeed({ groupId: null })
    const post = await c.createPost({ body: 'hi' })
    expect(post.id).toBe('new')
    await c.fetchFeed({ groupId: null })
    expect(calls.fetchFeed).toBe(2)
    expect(heard).toEqual(['createPost'])
    off()
    await c.addReaction('p1')
    expect(heard).toEqual(['createPost'])
  })

  it('a failing write still clears and notifies, and still throws', async () => {
    const { client } = counting({
      createPost: async () => {
        throw new Error('held')
      },
    })
    const c = withReadCache(client)
    const heard = []
    c.readCache.subscribe((m) => heard.push(m))
    let threw = false
    try {
      await c.createPost({ body: 'x' })
    } catch {
      threw = true
    }
    expect(threw).toBe(true)
    expect(heard).toEqual(['createPost'])
  })

  it('keeps absent methods absent (screens feature-detect on them)', () => {
    const { client } = counting()
    const c = withReadCache(client)
    expect(c.fetchNights).toBe(undefined)
    expect(typeof c.fetchFeed).toBe('function')
    expect(Object.keys(c)).not.toContain('readCache')
  })
})
