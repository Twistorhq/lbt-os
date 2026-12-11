// Prepared by Twistor Holdings LLC.
//
// Night arrival check-in and welfare answers (SocCheckinPanel).
//
// Pinned: the on-device geofence verdict decides whether anything is
// sent; outside the radius nothing is posted; the check-in body carries
// a verdict and an accuracy bucket and never a coordinate; the welfare
// answer repeats the server's notify status and never claims an alert
// went out when the server did not say so; the panel renders nothing
// for a viewer who is not going and not hosting.
import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import SocCheckinPanel, { arrivalWindowOpen } from '../SocCheckinPanel'
import { checkInToEvent } from '../../../lib/socialFeedClient'
import { arrivalVerdict, haversineM } from '../../../lib/socialCheckin'
import { getStrings } from '../strings'

const s = getStrings('en').feed
const VENUE = { latitude: 39.7392, longitude: -104.9903 }
const NOW = Date.parse('2027-01-10T19:00:00Z')

function event(overrides = {}) {
  return {
    id: 'evt-1',
    title: 'Night',
    startsAt: '2027-01-10T19:15:00Z',
    endsAt: '2027-01-10T23:00:00Z',
    isHost: false,
    hasEnded: false,
    viewerRsvp: { id: 'r1', status: 'going' },
    ...overrides,
  }
}

function geo(lat, lon, accuracy = 20) {
  return {
    getCurrentPosition: (ok) => ok({ coords: { latitude: lat, longitude: lon, accuracy } }),
  }
}

function client(overrides = {}) {
  return {
    revealVenuePoint: vi.fn(async () => VENUE),
    checkInToEvent: vi.fn(async () => ({ status: 'checked_in', checkin: {} })),
    respondWelfare: vi.fn(async () => ({ status: 'recorded', notifyStatus: null })),
    ...overrides,
  }
}

describe('check-in helpers', () => {
  it('measures distance the way the backend does', () => {
    expect(haversineM(39.7392, -104.9903, 39.7392, -104.9903)).toBe(0)
    const d = haversineM(39.7392, -104.9903, 39.7401, -104.9903)
    expect(d).toBeGreaterThan(95)
    expect(d).toBeLessThan(105)
  })

  it('gives a verdict and bucket, and null for an unusable position', () => {
    expect(arrivalVerdict({ coords: { latitude: 39.7392, longitude: -104.9903, accuracy: 10 } }, VENUE))
      .toEqual({ withinGeofence: true, accuracyBucket: 'fine' })
    expect(arrivalVerdict({ coords: { latitude: 39.75, longitude: -104.9903, accuracy: 200 } }, VENUE))
      .toEqual({ withinGeofence: false, accuracyBucket: 'coarse' })
    expect(arrivalVerdict({ coords: {} }, VENUE)).toBeNull()
    expect(arrivalVerdict({ coords: { latitude: 1, longitude: 1 } }, null)).toBeNull()
  })

  it('opens the arrival window 30 minutes before start and closes at the end', () => {
    const e = event()
    expect(arrivalWindowOpen(e, Date.parse('2027-01-10T18:40:00Z'))).toBe(false)
    expect(arrivalWindowOpen(e, Date.parse('2027-01-10T18:50:00Z'))).toBe(true)
    expect(arrivalWindowOpen(e, Date.parse('2027-01-10T23:00:00Z'))).toBe(false)
  })

  it('posts a verdict without coordinates', async () => {
    const post = vi.fn(async () => ({ data: { id: 'c1' } }))
    await checkInToEvent({ post }, 'evt-1', { accuracyBucket: 'fine' })
    const [path, body] = post.mock.calls[0]
    expect(path).toBe('/social/events/evt-1/checkins')
    expect(body).toMatchObject({ proof_type: 'geo_soft', within_geofence: true, accuracy_bucket: 'fine' })
    expect(JSON.stringify(body)).not.toMatch(/latitude|longitude|39\.7/)
  })
})

describe('SocCheckinPanel', () => {
  it('renders nothing for a viewer who is not going', () => {
    const { container } = render(
      <SocCheckinPanel client={client()} event={event({ viewerRsvp: null })} now={() => NOW} />,
    )
    expect(container.firstChild).toBeNull()
  })

  it('renders nothing when the client has no check-in calls', () => {
    const { container } = render(<SocCheckinPanel client={{}} event={event()} now={() => NOW} />)
    expect(container.firstChild).toBeNull()
  })

  it('shows no button before the window opens', () => {
    render(<SocCheckinPanel client={client()} event={event()} now={() => Date.parse('2027-01-10T12:00:00Z')} />)
    expect(screen.getByText(s.checkinNotYet)).toBeInTheDocument()
    expect(screen.queryByText(s.checkinButton)).toBeNull()
  })

  it('sends nothing when the device is outside the radius', async () => {
    const c = client()
    render(<SocCheckinPanel client={c} event={event()} geolocation={geo(39.76, -104.9903)} now={() => NOW} />)
    fireEvent.click(screen.getByText(s.checkinButton))
    await screen.findByText(s.checkinOutside)
    expect(c.checkInToEvent).not.toHaveBeenCalled()
  })

  it('checks in, then reports the server notify status honestly', async () => {
    const c = client({
      respondWelfare: vi.fn(async () => ({ status: 'recorded', notifyStatus: 'queued' })),
    })
    render(<SocCheckinPanel client={c} event={event()} geolocation={geo(39.7393, -104.9903)} now={() => NOW} />)
    fireEvent.click(screen.getByText(s.checkinButton))
    await screen.findByText(s.checkinDone)
    expect(c.checkInToEvent).toHaveBeenCalledWith('evt-1', { accuracyBucket: 'fine' })
    fireEvent.click(screen.getByText(s.welfareHelp))
    await waitFor(() =>
      expect(screen.getByRole('alert').textContent).toContain(s.welfareNotifyQueued),
    )
    expect(screen.getByRole('alert').textContent).not.toContain(s.welfareNotifySent)
  })

  it('says so when location is denied, and sends nothing', async () => {
    const c = client()
    const denied = { getCurrentPosition: (_ok, fail) => fail(new Error('denied')) }
    render(<SocCheckinPanel client={c} event={event()} geolocation={denied} now={() => NOW} />)
    fireEvent.click(screen.getByText(s.checkinButton))
    await screen.findByText(s.checkinNoLocation)
    expect(c.checkInToEvent).not.toHaveBeenCalled()
  })
})
