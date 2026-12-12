import { useState } from 'react'
import { getStrings } from './strings'
import { arrivalVerdict, currentPosition } from '../../lib/socialCheckin'
import './social.css'

/**
 * SocCheckinPanel: the member-facing end of the night safety loop.
 * It wires three backend routes that had no screen:
 *   POST /social/events/{id}/reveal    (venue point, gated server-side)
 *   POST /social/events/{id}/checkins  (stage 1 arrival, geo_soft)
 *   POST /social/events/{id}/welfare   (fine, need a minute, need help)
 *
 * The geofence verdict is computed here, on the device. Coordinates are
 * never sent: the check-in carries only the verdict, an accuracy bucket
 * and a time, exactly as the backend schema asks. When the device is
 * outside the radius the panel says so and sends nothing.
 *
 * Whether a trusted contact is told is the server's decision. The panel
 * repeats the server's notify status honestly: sent, queued (waiting on
 * the alert settings) or no contact on file. It never claims an alert
 * went out when the server did not say so.
 *
 * Renders nothing when the client lacks these calls (the fixture
 * client) or when the viewer is not going and not the host.
 *
 * Prepared by Twistor Holdings LLC
 */
const ARRIVAL_OPENS_MS = 30 * 60 * 1000

export function arrivalWindowOpen(event, nowMs) {
  if (!event || event.hasEnded) return false
  const starts = event.startsAt ? Date.parse(event.startsAt) : NaN
  if (Number.isFinite(starts) && nowMs < starts - ARRIVAL_OPENS_MS) return false
  const ends = event.endsAt ? Date.parse(event.endsAt) : NaN
  if (Number.isFinite(ends) && nowMs >= ends) return false
  return true
}

function notifyText(s, notifyStatus) {
  if (notifyStatus === 'sent') return s.welfareNotifySent
  if (notifyStatus === 'queued') return s.welfareNotifyQueued
  if (notifyStatus === 'no_contact_on_file') return s.welfareNoContact
  return null
}

export default function SocCheckinPanel({
  locale = 'en',
  client,
  event,
  geolocation = typeof navigator !== 'undefined' ? navigator.geolocation : undefined,
  now = () => Date.now(),
}) {
  const s = getStrings(locale).feed
  const [phase, setPhase] = useState('idle') // idle | locating | outside | checked_in
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState(null)

  const wired =
    client &&
    typeof client.revealVenuePoint === 'function' &&
    typeof client.checkInToEvent === 'function' &&
    typeof client.respondWelfare === 'function'
  const status = event && event.viewerRsvp ? event.viewerRsvp.status : null
  const eligible = event && (event.isHost || status === 'going')
  if (!wired || !eligible || event.hasEnded) return null

  const windowOpen = arrivalWindowOpen(event, now())

  async function checkIn() {
    setBusy(true)
    setNote(null)
    setPhase('locating')
    try {
      const venue = await client.revealVenuePoint(event.id)
      if (!venue) {
        setPhase('idle')
        setNote({ tone: 'alert', text: s.checkinNoVenue })
        return
      }
      let position
      try {
        position = await currentPosition(geolocation)
      } catch {
        setPhase('idle')
        setNote({ tone: 'alert', text: s.checkinNoLocation })
        return
      }
      const verdict = arrivalVerdict(position, venue)
      if (!verdict) {
        setPhase('idle')
        setNote({ tone: 'alert', text: s.checkinNoLocation })
        return
      }
      if (!verdict.withinGeofence) {
        setPhase('outside')
        setNote({ tone: 'status', text: s.checkinOutside })
        return
      }
      const result = await client.checkInToEvent(event.id, { accuracyBucket: verdict.accuracyBucket })
      if (result.status === 'checked_in') {
        setPhase('checked_in')
        setNote({ tone: 'status', text: s.checkinDone })
      } else {
        setPhase('idle')
        setNote({ tone: 'alert', text: s.checkinRefused })
      }
    } catch {
      setPhase('idle')
      setNote({ tone: 'alert', text: s.actionFailed })
    } finally {
      setBusy(false)
    }
  }

  async function answer(response) {
    setBusy(true)
    setNote(null)
    try {
      const result = await client.respondWelfare(event.id, response)
      if (result.status !== 'recorded') {
        setNote({ tone: 'alert', text: s.welfareRefused })
        return
      }
      const parts = [response === 'need_help' ? s.welfareHelpRecorded : s.welfareRecorded]
      const told = notifyText(s, result.notifyStatus)
      if (told) parts.push(told)
      setNote({ tone: response === 'need_help' ? 'alert' : 'status', text: parts.join(' ') })
    } catch {
      setNote({ tone: 'alert', text: s.actionFailed })
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="soc-checkin" data-testid="night-checkin">
      <p className="soc-checkin__title">{s.checkinTitle}</p>
      {phase !== 'checked_in' ? (
        <>
          <p className="soc-body">{windowOpen ? s.checkinExplain : s.checkinNotYet}</p>
          {windowOpen ? (
            <button
              type="button"
              className="soc-btn soc-btn--primary soc-btn--sm"
              disabled={busy}
              onClick={checkIn}
              data-action="checkin"
            >
              {phase === 'locating' ? s.checkinLocating : s.checkinButton}
            </button>
          ) : null}
        </>
      ) : (
        <div className="soc-checkin__welfare" role="group" aria-label={s.welfarePrompt}>
          <p className="soc-body">{s.welfarePrompt}</p>
          <div className="soc-card__report-row">
            <button
              type="button"
              className="soc-btn soc-btn--secondary soc-btn--sm"
              disabled={busy}
              onClick={() => answer('fine')}
              data-action="welfare-fine"
            >
              {s.welfareFine}
            </button>
            <button
              type="button"
              className="soc-btn soc-btn--secondary soc-btn--sm"
              disabled={busy}
              onClick={() => answer('need_a_minute')}
              data-action="welfare-minute"
            >
              {s.welfareMinute}
            </button>
            <button
              type="button"
              className="soc-btn soc-btn--danger soc-btn--sm"
              disabled={busy}
              onClick={() => answer('need_help')}
              data-action="welfare-help"
            >
              {s.welfareHelp}
            </button>
          </div>
        </div>
      )}
      {note ? (
        <p className="soc-card__share-note" role={note.tone === 'alert' ? 'alert' : 'status'}>
          {note.text}
        </p>
      ) : null}
    </div>
  )
}
