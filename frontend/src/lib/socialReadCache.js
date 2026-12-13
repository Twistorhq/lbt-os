/**
 * Social read cache (founder redesign, Dec 13 2026): one network read
 * per question, however many surfaces ask it.
 *
 * The mobile home keeps every surface mounted so a member's place
 * survives a swipe away and back. Each surface is the same feed
 * screen through the same client contract, so on first paint they
 * all ask the same reads (feed, my profile, groups, nights,
 * notifications) at once. withReadCache wraps any feed client so
 * identical reads share one in-flight request and its answer for a
 * short window, and any write empties the cache so nothing a member
 * just did is hidden behind an old answer.
 *
 * Rules, all asserted in tests:
 * - reads are the methods named fetch* or search*; everything else
 *   (post, like, follow, join, RSVP, report, block...) is a write;
 * - a failed read is never cached: the next ask goes to the network;
 * - a write clears every cached read before it is sent, and again
 *   when it settles, then tells subscribers (the home uses this to
 *   refresh the surfaces that were not on screen);
 * - methods the wrapped client does not have stay absent, because
 *   screens feature-detect on them (client.fetchNights etc).
 *
 * Prepared by Twistor Holdings LLC
 */

export const DEFAULT_READ_TTL_MS = 5000

export function isReadMethod(name) {
  return /^(fetch|search)[A-Z]/.test(name)
}

function keyFor(name, args) {
  try {
    return `${name}:${JSON.stringify(args)}`
  } catch {
    return null
  }
}

export function withReadCache(
  client,
  { ttlMs = DEFAULT_READ_TTL_MS, now = () => Date.now() } = {},
) {
  const entries = new Map()
  const listeners = new Set()
  const stats = { network: 0, shared: 0 }

  function clear() {
    entries.clear()
  }

  function notify(method) {
    for (const fn of listeners) {
      try {
        fn(method)
      } catch {
        // a listener failure never breaks the write
      }
    }
  }

  const wrapped = {}
  for (const name of Object.keys(client)) {
    const value = client[name]
    if (typeof value !== 'function') {
      wrapped[name] = value
      continue
    }
    if (isReadMethod(name)) {
      wrapped[name] = (...args) => {
        const key = keyFor(name, args)
        if (key === null) {
          stats.network += 1
          return value.apply(client, args)
        }
        const hit = entries.get(key)
        if (hit && now() - hit.at < ttlMs) {
          stats.shared += 1
          return hit.promise
        }
        stats.network += 1
        const promise = Promise.resolve().then(() => value.apply(client, args))
        const entry = { at: now(), promise }
        entries.set(key, entry)
        promise.catch(() => {
          if (entries.get(key) === entry) entries.delete(key)
        })
        return promise
      }
    } else {
      wrapped[name] = async (...args) => {
        clear()
        try {
          return await value.apply(client, args)
        } finally {
          clear()
          notify(name)
        }
      }
    }
  }

  Object.defineProperty(wrapped, 'readCache', {
    enumerable: false,
    value: {
      clear,
      stats,
      subscribe(fn) {
        listeners.add(fn)
        return () => listeners.delete(fn)
      },
    },
  })
  return wrapped
}
