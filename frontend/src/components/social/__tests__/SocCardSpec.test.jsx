// Prepared by Twistor Holdings LLC.
//
// TW-1828 finish: the founder's card spec on the post card.
// Header (avatar, name, context line with the chain), body by format,
// media, the action bar (Like, Comment, Repost, Share, in that order,
// with counts), and the footer line. Congrats and Celebrate stay wired,
// behind the reaction picker beside Like.
import { describe, expect, it } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import SocPostCard, { BODY_CLAMP_CHARS } from '../SocPostCard'
import SocNotificationsPanel from '../SocNotificationsPanel'
import { normalizePost } from '../../../lib/socialFeed'

const base = {
  id: 'p-1',
  author_id: 'u-alex',
  group_id: null,
  post_type: 'update',
  body: 'Porch swap Saturday.',
  media_refs: [],
  visibility: 'metro',
  audience_scope: 'group',
  created_at: '2026-12-09T18:00:00Z',
  reaction_counts: { like: 3, congrats: 1, celebrate: 0 },
  viewer_reactions: [],
  comment_count: 2,
  repost_count: 1,
  viewer_reposted: false,
}

function stubClient(overrides = {}) {
  return {
    addReaction: async (id, kind) =>
      normalizePost({
        ...base,
        reaction_counts: { ...base.reaction_counts, [kind]: base.reaction_counts[kind] + 1 },
        viewer_reactions: [kind],
      }),
    removeReaction: async () => normalizePost(base),
    ...overrides,
  }
}

function renderCard(raw = base, props = {}) {
  let current = normalizePost(raw)
  const view = render(
    <SocPostCard post={current} client={stubClient()} onPostUpdated={(p) => (current = p)} {...props} />,
  )
  return { view, get: () => current }
}

describe('Post card, card spec', () => {
  it('orders the action bar Like, Comment, Repost, Share with counts', () => {
    renderCard()
    const bar = screen.getByRole('group', { name: 'p-1' })
    const names = within(bar)
      .getAllByRole('button')
      .map((b) => b.getAttribute('aria-label') || b.textContent.trim())
    expect(names).toEqual(['Like 3', 'More reactions', 'Comment 2', 'Repost 1', 'Share'])
  })

  it('keeps Congrats and Celebrate wired behind the reaction picker', async () => {
    const { get } = renderCard()
    expect(screen.queryByRole('button', { name: /Congrats/ })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'More reactions' }))
    const congrats = screen.getByRole('button', { name: 'Congrats 1' })
    expect(screen.getByRole('button', { name: 'Celebrate 0' })).toBeInTheDocument()
    fireEvent.click(congrats)
    await waitFor(() => expect(get().reactionCounts.congrats).toBe(2))
  })

  it('collapses a long update behind See more, never cutting it off', () => {
    const long = 'Block news. '.repeat(Math.ceil(BODY_CLAMP_CHARS / 10) + 10)
    renderCard({ ...base, body: long })
    const more = screen.getByRole('button', { name: 'See more' })
    expect(screen.queryByText(long.trim())).toBeNull()
    fireEvent.click(more)
    expect(screen.getByText(long.trim())).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'See less' })).toBeInTheDocument()
  })

  it('puts the clip first on a video post and carries the scope footer', () => {
    const { view } = renderCard({
      ...base,
      body: 'Night ride.',
      media_refs: ['https://media.example.invalid/ride.mp4'],
    })
    const card = view.container.querySelector('article')
    const video = card.querySelector('video')
    const caption = within(card).getByText('Night ride.')
    expect(video.compareDocumentPosition(caption) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(within(card).getByText('From your metro and the people you follow')).toBeInTheDocument()
  })

  it('carries the chain line in the header context line', () => {
    const { view } = renderCard({ ...base, reposted_by_id: 'u-priya', repost_id: 'r-1' }, {
      profiles: { 'u-priya': { userId: 'u-priya', displayName: 'Priya Nair' } },
    })
    const header = view.container.querySelector('header.soc-card__head')
    expect(within(header).getByTestId('repost-chain')).toHaveTextContent('Priya Nair reposted')
  })

  it('puts the More menu at the header right edge', () => {
    const { view } = renderCard(base, {
      client: { ...stubClient(), reportPost: async () => ({}) },
    })
    const header = view.container.querySelector('header.soc-card__head')
    expect(within(header).getByRole('button', { name: 'More' })).toBeInTheDocument()
  })
})

describe('Notification row, card spec', () => {
  it('shows the kind in the avatar slot and never an actor', () => {
    render(
      <SocNotificationsPanel
        state={{
          status: 'ready',
          notifications: [
            {
              id: 'n-1',
              kind: 'comment',
              text: 'A member commented on your post.',
              postId: 'p-1',
              createdAt: '2026-12-09T18:00:00Z',
              read: false,
            },
          ],
        }}
        onClose={() => {}}
        onOpen={() => {}}
      />,
    )
    const row = document.querySelector('.soc-notifs__item')
    expect(row.querySelector('.soc-notifs__glyph')).toHaveTextContent('C')
    expect(within(row).getByText(/Comment ·/)).toBeInTheDocument()
    expect(within(row).getByRole('button', { name: 'A member commented on your post.' })).toBeInTheDocument()
  })
})
