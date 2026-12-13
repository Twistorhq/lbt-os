// Prepared by Twistor Holdings LLC.
//
// TW-1826: the desktop shell around the Social home surface. The
// suite drives the real SocFeedScreen through the fixture-backed
// client and pins the shell's contract: a top bar with the Twistor
// Social wordmark, center navigation, and the live notifications
// bell; left and right rails carrying the member card, groups,
// local people, tonight's listings, and the safety card; and a
// search field that searches for real (TW-1828), plus the theme toggle.
import { describe, it, expect } from 'vitest'
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react'
import SocFeedScreen from '../SocFeedScreen'
import { createFixtureFeedClient } from '../../../lib/socialFeedClient'
import { resetThemeForTests } from '../../../lib/socialTheme'

function renderFeed(client = createFixtureFeedClient()) {
  return render(<SocFeedScreen client={client} />)
}

// The fixture client's fetchMyProfile is minimal (id + name). The
// live client returns the full normalized profile; this wrapper
// supplies that contract shape so the member card's full rendering
// is exercised the way production serves it.
function fullProfileClient() {
  return {
    ...createFixtureFeedClient(),
    fetchMyProfile: async () => ({
      userId: '00000000-0000-4000-8000-0000000000me',
      displayName: 'Jordan Reyes',
      bio: null,
      avatarRef: '',
      homeMetro: 'denver',
      followerCount: 12,
      followingCount: 34,
      viewerFollowing: null,
    }),
  }
}

describe('SocShell (TW-1826)', () => {
  it('renders the top bar with wordmark, center nav, and the live bell', async () => {
    renderFeed()
    const bar = screen.getByRole('banner')
    expect(within(bar).getByText('Twistor')).toBeInTheDocument()
    expect(within(bar).getByText('Social')).toBeInTheDocument()
    const nav = within(bar).getByRole('navigation', { name: 'Your feed' })
    expect(within(nav).getByRole('link', { name: /Feed/ })).toHaveAttribute(
      'aria-current',
      'page',
    )
    expect(within(nav).getByRole('link', { name: /Video/ })).toHaveAttribute(
      'href',
      '/social/video',
    )
    expect(within(nav).getByRole('link', { name: /Nights/ })).toHaveAttribute(
      'href',
      '#soc-tonight',
    )
    expect(within(nav).getByRole('link', { name: /Safety/ })).toHaveAttribute(
      'href',
      '#soc-safety',
    )
    // The bell is the same live control the feed always had.
    expect(await screen.findByTestId('notif-badge')).toHaveTextContent('2')
    expect(
      within(bar).getByRole('button', { name: 'Notifications' }),
    ).toBeInTheDocument()
  })

  it('TW-1828: searches for real and groups results People / Groups / Nights', async () => {
    renderFeed()
    const input = screen.getByRole('combobox', { name: 'Search Social' })
    fireEvent.change(input, { target: { value: 'lohi' } })
    const panel = await screen.findByTestId('search-panel')
    expect(await within(panel).findByText('Groups')).toBeInTheDocument()
    expect(within(panel).getByText('LoHi Run Club')).toBeInTheDocument()
    expect(screen.queryByText(/not live yet/)).toBeNull()
  })

  it('TW-1828: search keyboard runs the result action and empty is honest', async () => {
    renderFeed()
    const input = screen.getByRole('combobox', { name: 'Search Social' })
    fireEvent.change(input, { target: { value: 'blair' } })
    const panel = await screen.findByTestId('search-panel')
    const follow = await within(panel).findByRole('button', { name: 'Follow' })
    fireEvent.keyDown(input, { key: 'ArrowDown' })
    expect(input).toHaveAttribute('aria-activedescendant')
    fireEvent.keyDown(input, { key: 'Enter' })
    await waitFor(() => expect(follow).toHaveTextContent('Following'))
    fireEvent.change(input, { target: { value: 'zzzz' } })
    expect(await screen.findByText(/No people, groups, or nights match/)).toBeInTheDocument()
  })

  it('TW-1828: the theme toggle flips the member surface and persists', async () => {
    resetThemeForTests()
    window.localStorage.clear()
    renderFeed()
    const main = document.querySelector('main.soc-screen')
    const before = main.getAttribute('data-social-theme')
    fireEvent.click(screen.getByTestId('theme-toggle'))
    const after = main.getAttribute('data-social-theme')
    expect(after).not.toBe(before)
    expect(['light', 'dark']).toContain(after)
    expect(window.localStorage.getItem('twistor.social.theme')).toBe(after)
  })

  it('carries the member card and the member groups in the left rail', async () => {
    renderFeed(fullProfileClient())
    const memberCard = await waitFor(() => {
      const el = document.querySelector('.soc-member-card')
      expect(el).not.toBeNull()
      return el
    })
    expect(within(memberCard).getByText('Jordan Reyes')).toBeInTheDocument()
    expect(within(memberCard).getByText(/Denver metro/)).toBeInTheDocument()
    const groups = document.getElementById('soc-groups')
    expect(groups).not.toBeNull()
    expect(within(groups).getByText('LoHi Run Club')).toBeInTheDocument()
    expect(screen.getByText('Your nights')).toBeInTheDocument()
    expect(screen.getByText('Shortcuts')).toBeInTheDocument()
  })

  it('puts tonight in the center and the safety net in the right rail', async () => {
    renderFeed()
    await screen.findByText('Tonight in your metro')
    const tonight = document.getElementById('soc-tonight')
    expect(tonight).not.toBeNull()
    const card = within(tonight).getByRole('link', {
      name: /Winter Lights at the Botanic Gardens/,
    })
    expect(card).toHaveAttribute(
      'href',
      'https://example.invalid/listing-fixture-1',
    )
    expect(
      within(tonight).getByText('Listed by Denver Botanic Gardens'),
    ).toBeInTheDocument()

    expect(screen.getByText('Happening near you')).toBeInTheDocument()
    const people = document.getElementById('soc-people')
    expect(people).not.toBeNull()

    const safety = document.getElementById('soc-safety')
    expect(within(safety).getByText('Your safety net')).toBeInTheDocument()
    fireEvent.click(within(safety).getByRole('button', { name: 'How it works' }))
    expect(
      within(safety).getByText(/alerts the first contact you added/),
    ).toBeInTheDocument()
  })

  it('opens the account menu from the avatar with the member identity', async () => {
    renderFeed(fullProfileClient())
    await screen.findByText(/LoHi run club is meeting/)
    fireEvent.click(screen.getByRole('button', { name: 'Your account' }))
    const menu = document.querySelector('.soc-topbar__menu')
    expect(menu).not.toBeNull()
    expect(within(menu).getByText('Jordan Reyes')).toBeInTheDocument()
    expect(within(menu).getByText('Denver metro')).toBeInTheDocument()
  })
})
