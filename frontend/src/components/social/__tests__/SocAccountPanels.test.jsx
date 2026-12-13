// Prepared by Twistor Holdings LLC.
//
// TW-1828 finish: the account panels the account menu opens.
// - Appeals: the member's own actions with honest positions (can
//   appeal, appeal in, cooldown with its date, both used, ended); filing
//   re-reads the server state; a refusal never shows as a success.
// - Profile edit: display name, bio, home metro, and the attendance
//   setting; saving updates the member everywhere; a refusal says so.
// - Notification rows open their post.
import { describe, expect, it } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import SocFeedScreen from '../SocFeedScreen'
import SocAppealsPanel from '../SocAppealsPanel'
import SocProfileEditPanel from '../SocProfileEditPanel'
import { createFixtureFeedClient } from '../../../lib/socialFeedClient'

function action(state, extra = {}) {
  return {
    id: `a-${state}`,
    targetType: 'sanction',
    level: 'strike',
    scope: null,
    reasonCategory: 'harassment',
    groupName: null,
    createdAt: '2026-12-01T18:00:00Z',
    expiresAt: null,
    appeal: {
      state,
      canFile: state === 'eligible',
      appealsDecided: state === 'limit_reached' ? 2 : 1,
      appealsMax: 2,
      nextEligibleAt: state === 'cooldown' ? '2027-01-08T18:00:00Z' : null,
    },
    myAppeals: [],
    ...extra,
  }
}

describe('Appeals panel', () => {
  it('files an appeal from the account menu and shows it as in', async () => {
    render(<SocFeedScreen client={createFixtureFeedClient()} />)
    await screen.findByText(/LoHi run club is meeting/)
    fireEvent.click(screen.getByRole('button', { name: 'Your account' }))
    fireEvent.click(screen.getByRole('button', { name: 'Moderation and appeals' }))
    const position = await screen.findByTestId('appeal-position')
    expect(position).toHaveAttribute('data-state', 'eligible')
    expect(screen.queryByRole('button', { name: 'Your account', expanded: true })).toBeNull()
    fireEvent.change(screen.getByLabelText('Tell the Safety Desk why this should change'), {
      target: { value: 'I was quoting a friend.' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Send appeal' }))
    expect(await screen.findByText('Appeal sent.')).toBeInTheDocument()
    expect(screen.getByTestId('appeal-position')).toHaveAttribute('data-state', 'pending')
    expect(screen.queryByRole('button', { name: 'Send appeal' })).toBeNull()
  })

  it.each([
    ['pending', /Your appeal is in/],
    ['cooldown', /You can appeal again on January 8, 2027/],
    ['limit_reached', /used all 2 appeals/],
    ['not_appealable', /nothing left to appeal/],
  ])('shows the %s state honestly, with no form', async (state, text) => {
    const client = { fetchMyModeration: async () => [action(state)] }
    render(<SocAppealsPanel client={client} onClose={() => {}} />)
    expect(await screen.findByText(text)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Send appeal' })).toBeNull()
  })

  it('a refused appeal is not shown as sent', async () => {
    const client = {
      fetchMyModeration: async () => [action('eligible')],
      fileAppeal: async () => ({
        status: 'refused',
        reason: 'x',
        // Same action id as the eligible row: the refusal note is keyed
        // to it (TW-1864). action('pending') alone mints a-pending.
        actions: [{ ...action('pending'), id: 'a-eligible' }],
      }),
    }
    render(<SocAppealsPanel client={client} onClose={() => {}} />)
    fireEvent.change(await screen.findByLabelText('Tell the Safety Desk why this should change'), {
      target: { value: 'Please review.' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Send appeal' }))
    expect(await screen.findByText(/That appeal was not accepted/)).toBeInTheDocument()
    expect(screen.queryByText('Appeal sent.')).toBeNull()
  })

  it('empty and error are different states', async () => {
    const { unmount } = render(
      <SocAppealsPanel client={{ fetchMyModeration: async () => [] }} onClose={() => {}} />,
    )
    expect(await screen.findByTestId('appeals-empty')).toBeInTheDocument()
    unmount()
    render(
      <SocAppealsPanel
        client={{
          fetchMyModeration: async () => {
            throw new Error('down')
          },
        }}
        onClose={() => {}}
      />,
    )
    expect(await screen.findByText(/This did not load/)).toBeInTheDocument()
    expect(screen.queryByTestId('appeals-empty')).toBeNull()
  })
})

describe('Profile edit panel', () => {
  it('saves name, bio, metro, and the attendance setting', async () => {
    render(<SocFeedScreen client={createFixtureFeedClient()} />)
    await screen.findByText(/LoHi run club is meeting/)
    fireEvent.click(screen.getByRole('button', { name: 'Your account' }))
    fireEvent.click(screen.getByRole('button', { name: 'Edit profile' }))
    const name = await screen.findByLabelText('Display name')
    fireEvent.change(name, { target: { value: 'Jordan R.' } })
    fireEvent.change(screen.getByLabelText('Bio'), { target: { value: 'Out most weekends.' } })
    fireEvent.click(
      screen.getByLabelText('Let people who follow me see when I am going to a night'),
    )
    fireEvent.click(screen.getByRole('button', { name: 'Save profile' }))
    expect(await screen.findByText('Profile saved.')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Your account' }))
    await waitFor(() =>
      expect(document.querySelector('.soc-topbar__menu-name')).toHaveTextContent('Jordan R.'),
    )
  })

  it('a blank name cannot be saved', async () => {
    const client = {
      fetchMyProfileSettings: async () => ({
        displayName: 'Sam',
        bio: '',
        homeMetro: 'denver',
        showAttendance: true,
      }),
      saveMyProfile: async () => {
        throw new Error('should not be called')
      },
    }
    render(<SocProfileEditPanel client={client} onClose={() => {}} />)
    fireEvent.change(await screen.findByLabelText('Display name'), { target: { value: '   ' } })
    expect(screen.getByText('Add a display name.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Save profile' })).toBeDisabled()
  })

  it('a 403 says to verify, not that it saved', async () => {
    const client = {
      fetchMyProfileSettings: async () => ({
        displayName: 'Sam',
        bio: '',
        homeMetro: 'denver',
        showAttendance: true,
      }),
      saveMyProfile: async () => {
        throw Object.assign(new Error('403'), { response: { status: 403 } })
      },
    }
    render(<SocProfileEditPanel client={client} onClose={() => {}} />)
    await screen.findByLabelText('Display name')
    fireEvent.click(screen.getByRole('button', { name: 'Save profile' }))
    expect(await screen.findByText('Verify your account to edit your profile.')).toBeInTheDocument()
    expect(screen.queryByText('Profile saved.')).toBeNull()
  })

  it('keeps a stored metro outside the launch list instead of changing it', async () => {
    const client = {
      fetchMyProfileSettings: async () => ({
        displayName: 'Sam',
        bio: '',
        homeMetro: 'boulder',
        showAttendance: true,
      }),
    }
    render(<SocProfileEditPanel client={client} onClose={() => {}} />)
    const select = await screen.findByLabelText('Home metro')
    expect(select).toHaveValue('boulder')
  })
})

describe('Notification rows', () => {
  it('a row opens its post', async () => {
    render(<SocFeedScreen client={createFixtureFeedClient()} />)
    await screen.findByText(/LoHi run club is meeting/)
    fireEvent.click(screen.getByRole('button', { name: 'Notifications' }))
    const panel = document.querySelector('.soc-notifs')
    fireEvent.click(within(panel).getAllByRole('button', { name: /commented on the post/ })[0])
    expect(await screen.findByText('Shared with you')).toBeInTheDocument()
    expect(window.location.search).toBe('?post=post-fixture-1')
  })
})
