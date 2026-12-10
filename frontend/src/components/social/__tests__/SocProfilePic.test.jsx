// Prepared by Twistor Holdings LLC.
//
// TW-1829: profile pictures — the announcement card in the mixed
// feed, the shared avatar (picture where one exists, initials
// where none does), and the member's own add-a-picture flow run
// end to end against the fixture backend standing in for the
// documented avatar contract: pick a file, preview it round,
// save, and the picture is on the member card, the top bar, and
// the byline, with the announcement post at the top of the feed.
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import SocFeedScreen from '../SocFeedScreen'
import {
  createFixtureBackend,
  createFixtureFeedClient,
} from '../../../lib/socialFeedClient'
import { FIXTURE_MEMBERS } from '../../../lib/socialFeed'

const ME_ID = FIXTURE_MEMBERS[0].user_id
const AA_ID = FIXTURE_MEMBERS[1].user_id

function card(container, postId) {
  return container.querySelector(`[data-post-id="${postId}"]`)
}

describe('profile pictures (TW-1829)', () => {
  beforeEach(() => {
    URL.createObjectURL = vi.fn(() => 'blob:preview')
    URL.revokeObjectURL = vi.fn()
  })

  it('renders the announcement card: line, large picture, full action row', async () => {
    const backend = createFixtureBackend()
    backend.posts = [
      {
        id: 'post-fixture-pic',
        author_id: AA_ID,
        group_id: null,
        post_type: 'profile_picture',
        body: 'New profile picture',
        media_refs: ['https://example.invalid/avatars/alex-new.jpg'],
        visibility: 'metro',
        audience_scope: 'group',
        created_at: '2026-12-09T19:00:00Z',
        reaction_counts: { like: 5, congrats: 1, celebrate: 0 },
        viewer_reactions: [],
        comment_count: 2,
      },
      ...backend.posts,
    ]
    // Alex has the picture on his profile too, so his byline
    // avatar is the photo, not the initials mark.
    backend.members[AA_ID].avatar_ref =
      'https://example.invalid/avatars/alex-new.jpg'
    const view = render(
      <SocFeedScreen client={createFixtureFeedClient(backend, ME_ID)} />,
    )
    const el = await waitFor(() => {
      const found = card(view.container, 'post-fixture-pic')
      expect(found).not.toBeNull()
      return found
    })
    expect(el.textContent).toContain(
      'Alex Rivera updated their profile picture',
    )
    // The backend's fixed announcement body ("New profile
    // picture", TW-1829 §3) is not printed a second time: the
    // card's own line already carries that news.
    expect(el.textContent).not.toContain('New profile picture')
    const big = el.querySelector('.soc-card__profile-pic-img')
    expect(big).not.toBeNull()
    expect(big.getAttribute('src')).toBe(
      'https://example.invalid/avatars/alex-new.jpg',
    )
    const bylineImg = el.querySelector('.soc-card__avatar img')
    expect(bylineImg).not.toBeNull()
    expect(bylineImg.getAttribute('src')).toContain('alex-new.jpg')
    // The standard actions all ride along, like any post.
    expect(el.querySelector('[data-reaction="like"]')).not.toBeNull()
    expect(el.querySelector('[data-action="repost"]')).not.toBeNull()
    expect(el.textContent).toContain('Comment')
    expect(el.textContent).toContain('Share')
  })

  it('keeps the initials mark on cards whose author has no picture', async () => {
    const view = render(<SocFeedScreen client={createFixtureFeedClient()} />)
    const el = await waitFor(() => {
      const found = card(view.container, 'post-fixture-4')
      expect(found).not.toBeNull()
      return found
    })
    const avatar = el.querySelector('.soc-card__avatar')
    expect(avatar.querySelector('img')).toBeNull()
    expect(avatar.textContent).toBe('BT')
  })

  it('the member flow: pick, preview round, save, picture everywhere, announcement posted', async () => {
    const view = render(<SocFeedScreen client={createFixtureFeedClient()} />)
    const addButton = await screen.findByRole('button', {
      name: 'Add a profile picture',
    })

    const input = view.container.querySelector(
      '.soc-avatar-editor input[type="file"]',
    )
    expect(input).not.toBeNull()
    const file = new File(['pixels'], 'jordan-new.png', { type: 'image/png' })
    fireEvent.change(input, { target: { files: [file] } })

    // The round-crop preview shows before anything is saved.
    const preview = await waitFor(() => {
      const img = view.container.querySelector(
        '.soc-avatar-editor__crop img',
      )
      expect(img).not.toBeNull()
      return img
    })
    expect(preview.getAttribute('src')).toBe('blob:preview')
    expect(addButton).not.toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Save picture' }))

    expect(
      await screen.findByText(
        'Profile picture updated. It is posted to your feed.',
      ),
    ).toBeInTheDocument()

    // The member card now wears the picture.
    const memberAvatar = view.container.querySelector(
      '.soc-member-card__avatar img',
    )
    expect(memberAvatar).not.toBeNull()
    expect(memberAvatar.getAttribute('src')).toBe(
      'https://example.invalid/uploads/jordan-new.png',
    )

    // And the announcement post landed at the top of the feed,
    // rendered as the announcement card with Jordan's line.
    const firstCard = await waitFor(() => {
      const el = view.container.querySelector('.soc-feed__list article')
      expect(el).not.toBeNull()
      expect(el.textContent).toContain(
        'Jordan Reyes updated their profile picture',
      )
      return el
    })
    const big = firstCard.querySelector('.soc-card__profile-pic-img')
    expect(big).not.toBeNull()
    expect(big.getAttribute('src')).toContain('jordan-new.png')

    // Saving the identical picture again dedupes (the backend
    // answers avatar_changed false): the editor says so and no
    // second announcement lands.
    fireEvent.click(
      screen.getByRole('button', { name: 'Change profile picture' }),
    )
    const inputAgain = view.container.querySelector(
      '.soc-avatar-editor input[type="file"]',
    )
    fireEvent.change(inputAgain, { target: { files: [file] } })
    fireEvent.click(
      await screen.findByRole('button', { name: 'Save picture' }),
    )
    expect(
      await screen.findByText('That is already your profile picture.'),
    ).toBeInTheDocument()
    expect(
      view.container.querySelectorAll('.soc-card__profile-pic-line'),
    ).toHaveLength(1)

    // Removing the picture clears it everywhere and posts nothing.
    fireEvent.click(screen.getByRole('button', { name: 'Remove picture' }))
    expect(
      await screen.findByText('Profile picture removed.'),
    ).toBeInTheDocument()
    await waitFor(() => {
      expect(
        view.container.querySelector('.soc-member-card__avatar img'),
      ).toBeNull()
    })
    expect(
      view.container.querySelectorAll('.soc-card__profile-pic-line'),
    ).toHaveLength(1)
  })

  it('a save against a backend without the route says not live, never saved', async () => {
    const base = createFixtureFeedClient()
    const client = {
      ...base,
      updateMyAvatar: async () => ({ status: 'not-live', profile: null }),
    }
    const view = render(<SocFeedScreen client={client} />)
    await screen.findByRole('button', { name: 'Add a profile picture' })
    const input = view.container.querySelector(
      '.soc-avatar-editor input[type="file"]',
    )
    const file = new File(['pixels'], 'jordan-new.png', { type: 'image/png' })
    fireEvent.change(input, { target: { files: [file] } })
    fireEvent.click(
      await screen.findByRole('button', { name: 'Save picture' }),
    )
    expect(
      await screen.findByText('Profile pictures are not live yet.'),
    ).toBeInTheDocument()
    // No picture was faked onto the member card.
    expect(
      view.container.querySelector('.soc-member-card__avatar img'),
    ).toBeNull()
  })
})
