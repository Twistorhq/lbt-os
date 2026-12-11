// Prepared by Twistor Holdings LLC.
//
// TW-1823: member-flow tests for the Social card feed. The suite
// drives the real components through the fixture-backed client (the
// explicit preview client implementing the backend wire contract in
// memory): render the feed, post, like, comment, share, read
// notifications, join a group. A separate case pins the honest
// not-live notifications state the live client produces while the
// backend has no member inbox, and the contract normalizers'
// fail-closed behavior.
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react'
import SocFeedScreen from '../SocFeedScreen'
import {
  createFixtureFeedClient,
  fetchNotifications,
} from '../../../lib/socialFeedClient'
import {
  feedEntryKey,
  normalizeFeed,
  normalizePost,
} from '../../../lib/socialFeed'

function renderFeed(client = createFixtureFeedClient()) {
  return render(<SocFeedScreen client={client} />)
}

function card(postId) {
  return document.querySelector(`[data-post-id="${postId}"]`)
}

describe('SocFeedScreen (TW-1823)', () => {
  beforeEach(() => {
    Object.defineProperty(window.navigator, 'clipboard', {
      value: { writeText: vi.fn().mockResolvedValue(undefined) },
      configurable: true,
    })
  })

  it('renders the feed as post cards with counts and group context', async () => {
    renderFeed()
    expect(
      await screen.findByText(/LoHi run club is meeting at the Highland bridge/),
    ).toBeInTheDocument()
    expect(
      screen.getByText(/First night out with the Capitol Hill crew/),
    ).toBeInTheDocument()
    // The group post names its group; the metro post says Metro.
    expect(within(card('post-fixture-1')).getByText(/LoHi Run Club/)).toBeInTheDocument()
    expect(within(card('post-fixture-2')).getByText(/Metro/)).toBeInTheDocument()
    // Like and comment counts ride the card.
    expect(within(card('post-fixture-1')).getByText('Like 4')).toBeInTheDocument()
    expect(within(card('post-fixture-1')).getByText('Comments 1')).toBeInTheDocument()
    // My own post carries my name. Other members' names resolve
    // through the public profile read (TW-1824: the fixture client
    // implements the proposed contract, so Alex Rivera is named;
    // against the live backend the name stays generic until Dre's
    // endpoint lands).
    expect(within(card('post-fixture-2')).getByText('Jordan Reyes')).toBeInTheDocument()
    expect(within(card('post-fixture-1')).getByText('Alex Rivera')).toBeInTheDocument()
  })

  it('posts from the composer and the new card lands at the top of the feed', async () => {
    renderFeed()
    const box = await screen.findByPlaceholderText('Share what you are up to...')
    fireEvent.change(box, { target: { value: 'Sunrise hike at Red Rocks, who is in?' } })
    fireEvent.click(screen.getByRole('button', { name: 'Post' }))
    const newCard = await waitFor(() => {
      const el = document.querySelector('[data-post-id^="post-fixture-new-"]')
      expect(el).not.toBeNull()
      return el
    })
    expect(within(newCard).getByText(/Sunrise hike at Red Rocks/)).toBeInTheDocument()
    expect(within(newCard).getByText('Jordan Reyes')).toBeInTheDocument()
    // Newest first: the new card precedes the previous top card.
    const cards = document.querySelectorAll('[data-post-id]')
    expect(cards[0].dataset.postId).toBe(newCard.dataset.postId)
  })

  it('likes and unlikes through the reactions contract', async () => {
    renderFeed()
    await screen.findByText(/LoHi run club is meeting/)
    const likeBtn = card('post-fixture-1').querySelector('[data-reaction="like"]')
    expect(likeBtn.getAttribute('aria-pressed')).toBe('false')
    fireEvent.click(likeBtn)
    await waitFor(() =>
      expect(
        card('post-fixture-1')
          .querySelector('[data-reaction="like"]')
          .getAttribute('aria-pressed'),
      ).toBe('true'),
    )
    expect(within(card('post-fixture-1')).getByText('Like 5')).toBeInTheDocument()
    fireEvent.click(card('post-fixture-1').querySelector('[data-reaction="like"]'))
    await waitFor(() =>
      expect(
        card('post-fixture-1')
          .querySelector('[data-reaction="like"]')
          .getAttribute('aria-pressed'),
      ).toBe('false'),
    )
    expect(within(card('post-fixture-1')).getByText('Like 4')).toBeInTheDocument()
  })

  it('opens the comment thread, reads it, and adds a comment', async () => {
    renderFeed()
    await screen.findByText(/LoHi run club is meeting/)
    fireEvent.click(
      within(card('post-fixture-1')).getByRole('button', { name: /Comment/ }),
    )
    expect(
      await within(card('post-fixture-1')).findByText(/Bringing a friend who just moved here/),
    ).toBeInTheDocument()
    const input = within(card('post-fixture-1')).getByPlaceholderText('Add a comment...')
    fireEvent.change(input, { target: { value: 'See you at the bridge.' } })
    fireEvent.click(within(card('post-fixture-1')).getByRole('button', { name: 'Reply' }))
    expect(
      await within(card('post-fixture-1')).findByText('See you at the bridge.'),
    ).toBeInTheDocument()
    expect(within(card('post-fixture-1')).getByText('Comments 2')).toBeInTheDocument()
  })

  it('shares by copying the post link when Web Share is unavailable', async () => {
    renderFeed()
    await screen.findByText(/LoHi run club is meeting/)
    fireEvent.click(within(card('post-fixture-1')).getByRole('button', { name: 'Share' }))
    expect(
      await within(card('post-fixture-1')).findByText('Link copied'),
    ).toBeInTheDocument()
    expect(window.navigator.clipboard.writeText).toHaveBeenCalledWith(
      expect.stringContaining('post=post-fixture-1'),
    )
  })

  it('shows the notifications badge, lists activity, and marks all read', async () => {
    renderFeed()
    const badge = await screen.findByTestId('notif-badge')
    expect(badge.textContent).toBe('2')
    fireEvent.click(screen.getByRole('button', { name: 'Notifications' }))
    expect(
      await screen.findByText(/commented on the post you are following/),
    ).toBeInTheDocument()
    expect(screen.getByText(/Capitol Hill Night Owls is open/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Mark all read' }))
    await waitFor(() => expect(screen.queryByTestId('notif-badge')).toBeNull())
  })

  it('joins a discoverable group from the groups rail', async () => {
    renderFeed()
    await screen.findByText('Capitol Hill Night Owls')
    const row = screen.getByText('Capitol Hill Night Owls').closest('li')
    fireEvent.click(within(row).getByRole('button', { name: 'Join' }))
    await waitFor(() =>
      expect(within(row).getByText('Joined')).toBeInTheDocument(),
    )
  })

  it('re-reads the feed after a join so the new group posts show without a page reload', async () => {
    const base = createFixtureFeedClient()
    const client = { ...base, fetchFeed: vi.fn((opts) => base.fetchFeed(opts)) }
    renderFeed(client)
    await screen.findByText('Capitol Hill Night Owls')
    const callsBefore = client.fetchFeed.mock.calls.length
    const row = screen.getByText('Capitol Hill Night Owls').closest('li')
    fireEvent.click(within(row).getByRole('button', { name: 'Join' }))
    await waitFor(() =>
      expect(within(row).getByText('Joined')).toBeInTheDocument(),
    )
    await waitFor(() =>
      expect(client.fetchFeed.mock.calls.length).toBe(callsBefore + 1),
    )
    // The re-read keeps the current filter (all posts, no group).
    expect(client.fetchFeed.mock.calls.at(-1)[0]).toEqual({ groupId: null })
  })

  it('keeps the join when the feed re-read after it fails', async () => {
    const base = createFixtureFeedClient()
    let joined = false
    const client = {
      ...base,
      joinGroup: async (id) => {
        const out = await base.joinGroup(id)
        joined = true
        return out
      },
      fetchFeed: (opts) =>
        joined ? Promise.reject(new Error('feed down')) : base.fetchFeed(opts),
    }
    renderFeed(client)
    await screen.findByText(/LoHi run club is meeting at the Highland bridge/)
    const row = screen.getByText('Capitol Hill Night Owls').closest('li')
    fireEvent.click(within(row).getByRole('button', { name: 'Join' }))
    await waitFor(() =>
      expect(within(row).getByText('Joined')).toBeInTheDocument(),
    )
    // The join stands: no failure note, and the posts already shown stay.
    expect(screen.queryByText('Joining did not go through. Try again.')).toBeNull()
    expect(
      screen.getByText(/LoHi run club is meeting at the Highland bridge/),
    ).toBeInTheDocument()
  })

  it('lists nights out with their source attribution', async () => {
    renderFeed()
    // TW-1826: the desktop shell carries the same listing in the
    // Tonight row, the Your nights rail, and Happening near you —
    // the repetition is the design, so the queries are plural. The
    // attribution rides the Tonight card and the Happening row.
    expect(
      (await screen.findAllByText('Winter Lights at the Botanic Gardens')).length,
    ).toBeGreaterThan(0)
    expect(
      screen.getAllByText('Listed by Denver Botanic Gardens').length,
    ).toBeGreaterThan(0)
  })

  it('says honestly that notifications are not live when the backend has no inbox', async () => {
    const notLiveClient = {
      ...createFixtureFeedClient(),
      fetchNotifications: async () => ({ status: 'not-live', notifications: [] }),
    }
    renderFeed(notLiveClient)
    await screen.findByText(/LoHi run club is meeting/)
    expect(screen.queryByTestId('notif-badge')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Notifications' }))
    expect(
      await screen.findByText('Notifications are on the way'),
    ).toBeInTheDocument()
    expect(
      screen.getByText(/notifications inbox is not live yet/),
    ).toBeInTheDocument()
  })

  it('renders an invited membership as Requested, not Join (Rosa finding 1)', async () => {
    const base = createFixtureFeedClient()
    const invitedClient = {
      ...base,
      fetchGroups: async () => [
        {
          id: 'group-invited',
          name: 'Host Approval Circle',
          description: null,
          category: 'social',
          memberCount: 12,
          bandLabel: '21+',
          viewerRole: null,
          viewerMembershipStatus: 'invited',
        },
      ],
    }
    renderFeed(invitedClient)
    const row = (await screen.findByText('Host Approval Circle')).closest('li')
    expect(within(row).getByText('Requested')).toBeInTheDocument()
    expect(within(row).queryByRole('button', { name: 'Join' })).toBeNull()
  })

  it('shows a notifications error state on inbox failure, never a fake empty (Rosa finding 2)', async () => {
    const failingClient = {
      ...createFixtureFeedClient(),
      fetchNotifications: async () => {
        throw new Error('server exploded')
      },
    }
    renderFeed(failingClient)
    await screen.findByText(/LoHi run club is meeting/)
    fireEvent.click(screen.getByRole('button', { name: 'Notifications' }))
    expect(
      await screen.findByText('Notifications did not load. Try again in a bit.'),
    ).toBeInTheDocument()
    expect(
      screen.queryByText(/Nothing new. Likes, comments/),
    ).toBeNull()
  })

  it('maps a live-client 404 on the notifications path to NOT_LIVE, not an error', async () => {
    const err = new Error('not found')
    err.response = { status: 404 }
    const stub = {
      get: async () => {
        throw err
      },
    }
    await expect(fetchNotifications(stub)).resolves.toEqual({
      status: 'not-live',
      notifications: [],
    })
  })

  it('fails closed on off-contract payloads', () => {
    expect(normalizePost({ id: 42, body: 'x' })).toBeNull()
    expect(normalizePost({ id: 'p1' })).toBeNull()
    expect(normalizeFeed('not-a-list')).toBeNull()
    expect(normalizeFeed([{ id: 'p1', body: 'ok' }, { nope: true }])).toHaveLength(1)
  })
})

describe('SocFeedScreen fan-out entries (TW-1827)', () => {
  // The live backend's repost fan-out (TW-1824) serves the root
  // post annotated with reposted_by_id: an original and a repost
  // of it can share one feed under the SAME post id. Keyed by id
  // alone the two cards collided (duplicate React key), and the
  // fan-out entry rendered no chain line. Both are pinned here
  // against the live wire shape, not the fixture repost shape.
  const rawOriginal = {
    id: 'post-root-1',
    author_id: 'member-alex',
    author_name: 'Alex Rivera',
    group_id: null,
    post_type: 'update',
    body: 'Sunrise patrol at the Highland bridge, all are welcome',
    media_refs: [],
    visibility: 'metro',
    created_at: '2026-12-09T18:00:00Z',
    reaction_counts: { like: 2, congrats: 0, celebrate: 0 },
    viewer_reactions: [],
    comment_count: 0,
    repost_count: 1,
    viewer_reposted: false,
  }
  const rawFanout = {
    ...rawOriginal,
    reposted_by_id: 'member-priya',
    reposted_by_name: 'Priya Nair',
  }

  it('renders an original and its fan-out repost as two entries, chain on the repost only', async () => {
    const errSpy = vi.spyOn(console, 'error').mockImplementation(() => {})
    try {
      const fanoutClient = {
        ...createFixtureFeedClient(),
        fetchFeed: async () =>
          [rawFanout, rawOriginal].map(normalizePost).filter(Boolean),
      }
      renderFeed(fanoutClient)
      const bodies = await screen.findAllByText(
        /Sunrise patrol at the Highland bridge/,
      )
      expect(bodies).toHaveLength(2)
      const cards = document.querySelectorAll('[data-post-id="post-root-1"]')
      expect(cards).toHaveLength(2)
      const chained = [...cards].filter((c) =>
        within(c).queryByText('Priya Nair reposted'),
      )
      expect(chained).toHaveLength(1)
      const keyWarnings = errSpy.mock.calls.filter((args) =>
        args.some((a) => typeof a === 'string' && a.includes('same key')),
      )
      expect(keyWarnings).toHaveLength(0)
    } finally {
      errSpy.mockRestore()
    }
  })

  it('an update issued from the fan-out card never stamps its chain onto the original (Rosa TW-1827 HOLD)', async () => {
    const errSpy = vi.spyOn(console, 'error').mockImplementation(() => {})
    try {
      const fanoutClient = {
        ...createFixtureFeedClient(),
        fetchFeed: async () =>
          [rawFanout, rawOriginal].map(normalizePost).filter(Boolean),
        createComment: async (postId, body) => ({
          id: 'comment-new-1',
          postId,
          authorId: 'member-jordan',
          body,
          status: 'published',
          createdAt: '2026-12-09T19:00:00Z',
        }),
      }
      renderFeed(fanoutClient)
      await screen.findAllByText(/Sunrise patrol at the Highland bridge/)
      const cards = () =>
        document.querySelectorAll('[data-post-id="post-root-1"]')
      expect(cards()).toHaveLength(2)
      const fanoutCard = [...cards()].find((c) =>
        within(c).queryByText('Priya Nair reposted'),
      )
      expect(fanoutCard).toBeTruthy()

      // Comment from the fan-out card: SocPostCard spreads that
      // card's own post (annotation included) into the update
      // payload handlePostUpdated receives.
      fireEvent.click(
        within(fanoutCard).getByRole('button', { name: /Comment/ }),
      )
      const input = await within(fanoutCard).findByPlaceholderText(
        'Add a comment...',
      )
      fireEvent.change(input, { target: { value: 'See you at the bridge.' } })
      fireEvent.click(within(fanoutCard).getByRole('button', { name: 'Reply' }))
      expect(
        await within(fanoutCard).findByText('See you at the bridge.'),
      ).toBeInTheDocument()

      // Both entries survive with the count moved on both, and the
      // chain line is still on exactly one of them: the original
      // did not inherit the reposter, so the keys never collided.
      expect(cards()).toHaveLength(2)
      const chained = [...cards()].filter((c) =>
        within(c).queryByText('Priya Nair reposted'),
      )
      expect(chained).toHaveLength(1)
      for (const c of cards()) {
        expect(within(c).getByText('Comments 1')).toBeInTheDocument()
      }
      const keyWarnings = errSpy.mock.calls.filter((args) =>
        args.some((a) => typeof a === 'string' && a.includes('same key')),
      )
      expect(keyWarnings).toHaveLength(0)
    } finally {
      errSpy.mockRestore()
    }
  })

  it('feedEntryKey separates a fan-out entry from its original', () => {
    const original = normalizePost(rawOriginal)
    const fanout = normalizePost(rawFanout)
    expect(feedEntryKey(original)).toBe('post-root-1')
    expect(feedEntryKey(fanout)).toBe('post-root-1::reposted::member-priya')
    expect(feedEntryKey(null)).toBe('')
  })
})
