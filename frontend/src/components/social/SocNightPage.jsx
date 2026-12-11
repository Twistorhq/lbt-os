import { useCallback, useEffect, useState } from 'react'
import { fill, getStrings } from './strings'
import { formatListingWhen } from './SocTonightRow'
import SocAvatar from './SocAvatar'
import { goingState, placeLabel, proofLine } from './SocEventCard'
import SocCheckinPanel from './SocCheckinPanel'
import './social.css'

/**
 * SocNightPage (TW-1828 finish): one member-hosted night, the RSVP
 * surface. It reads GET /social/events/{id} (the canonical member-event
 * detail, TW-1830 settlement) and writes through the RSVP routes that
 * already exist: POST /social/events/{id}/rsvps and
 * POST /social/rsvps/{id}/withdraw. After every write it re-reads the
 * event, so the state on screen is the server's (going, requested,
 * waitlist, declined), never an assumed one.
 *
 * Honest states: loading, unavailable (an invisible night answers
 * exactly like a missing one), error, ended, hosting, and each RSVP
 * state. The backend does not let a member RSVP again after
 * withdrawing (409 "existing RSVP is declined"), so the cancel confirm
 * says so before the member commits, and a declined RSVP shows no
 * "I'm going" button.
 *
 * Who's going lists only people the viewer follows who chose to show
 * their attendance; everyone else is a count. Listings never reach this
 * page: they have no native RSVP and link out to their source.
 *
 * Prepared by Twistor Holdings LLC
 */
function refusalText(s, reason) {
  const r = (reason || '').toLowerCase()
  if (r.includes('not opened')) return s.rsvpNotOpen
  if (r.includes('already started')) return s.rsvpStarted
  if (r.includes('declined')) return s.rsvpDeclinedFinal
  if (r.includes('restricted') || r.includes('suspended')) return s.rsvpRestricted
  if (r.includes('verification')) return s.rsvpNeedsVerify
  return s.actionFailed
}

export default function SocNightPage({ locale = 'en', client, eventId, onBack, onChanged }) {
  const s = getStrings(locale).feed
  const [state, setState] = useState({ status: 'loading', event: null })
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState(null)
  const [confirmCancel, setConfirmCancel] = useState(false)

  const load = useCallback(async () => {
    setState({ status: 'loading', event: null })
    try {
      setState(await client.fetchEvent(eventId))
    } catch {
      setState({ status: 'error', event: null })
    }
  }, [client, eventId])

  useEffect(() => {
    load()
  }, [load])

  async function goingNow() {
    if (busy) return
    setBusy(true)
    setNote(null)
    try {
      const res = await client.rsvpEvent(eventId)
      if (res.status === 'refused') {
        setNote({ tone: 'alert', text: refusalText(s, res.reason) })
        await load()
      } else {
        setState(res)
        if (onChanged) onChanged()
      }
    } catch {
      setNote({ tone: 'alert', text: s.actionFailed })
    } finally {
      setBusy(false)
    }
  }

  async function cancelRsvp(rsvpId) {
    if (busy) return
    setBusy(true)
    setNote(null)
    try {
      setState(await client.withdrawRsvp(rsvpId, eventId))
      setConfirmCancel(false)
      if (onChanged) onChanged()
    } catch {
      setNote({ tone: 'alert', text: s.actionFailed })
    } finally {
      setBusy(false)
    }
  }

  const back = (
    <button type="button" className="soc-btn soc-btn--secondary soc-btn--sm" onClick={onBack}>
      {s.nightBack}
    </button>
  )

  if (state.status === 'loading') {
    return (
      <section className="soc-night" aria-label={s.nightTitle}>
        {back}
        <p className="soc-body" role="status">
          {s.nightLoading}
        </p>
      </section>
    )
  }
  if (state.status === 'unavailable' || state.status === 'error') {
    return (
      <section className="soc-night" aria-label={s.nightTitle}>
        {back}
        <p className="soc-body" role={state.status === 'error' ? 'alert' : 'status'}>
          {state.status === 'error' ? s.nightError : s.nightUnavailable}
        </p>
        {state.status === 'error' ? (
          <button type="button" className="soc-btn soc-btn--primary soc-btn--sm" onClick={load}>
            {s.retry}
          </button>
        ) : null}
      </section>
    )
  }

  const e = state.event
  const rsvp = e.viewerRsvp
  const rsvpStatus = rsvp ? rsvp.status : null
  const active = rsvpStatus === 'going' || rsvpStatus === 'requested' || rsvpStatus === 'waitlist'
  const friends = proofLine(s, e.friendsGoing, e.friendsGoingCount)
  const where =
    e.venueType === 'home'
      ? s.nightWhereHome
      : e.venueLabel || s.nightWhereLater

  let stateLine = null
  if (e.hasEnded) stateLine = s.nightEnded
  else if (e.isHost) stateLine = s.nightHosting
  else if (rsvpStatus === 'going') stateLine = s.rsvpGoing
  else if (rsvpStatus === 'requested') stateLine = s.rsvpRequested
  else if (rsvpStatus === 'waitlist') stateLine = s.rsvpWaitlist
  else if (rsvpStatus === 'declined') stateLine = s.rsvpDeclinedFinal

  return (
    <section className="soc-night" aria-label={e.title} data-event-id={e.id}>
      {back}
      <article className="soc-card soc-card--event soc-card--rsvp">
      <header className="soc-card__head">
        <SocAvatar name={e.hostName || s.authorMember} className="soc-card__avatar" />
        <div className="soc-card__who">
          <p className="soc-card__author">{e.hostName || s.authorMember}</p>
          <p className="soc-card__meta">
            {[s.nightHostingLine, e.groupName].filter(Boolean).join(' · ')}
          </p>
        </div>
      </header>
      <h2 className="soc-card__title">{e.title}</h2>
      <p className="soc-card__body">
        {[formatListingWhen(e.startsAt, locale), where, placeLabel(e.city)]
          .filter(Boolean)
          .join(' · ')}
      </p>
      {e.description ? <p className="soc-body">{e.description}</p> : null}

      <div className="soc-night__going" data-testid="night-going">
        {friends ? <p className="soc-night__friends">{friends}</p> : null}
        <p className="soc-night__count">
          {e.capacity
            ? fill(s.nightGoingOf, { count: e.goingCount, capacity: e.capacity })
            : fill(s.nightGoingCount, { count: e.goingCount })}
        </p>
      </div>

      {stateLine ? (
        <p className="soc-night__state" role="status" data-testid="rsvp-state">
          {stateLine}
        </p>
      ) : null}

      {!e.hasEnded && !e.isHost && !rsvpStatus ? (
        <button
          type="button"
          className="soc-btn soc-btn--primary"
          disabled={busy}
          onClick={goingNow}
          data-action="rsvp"
        >
          {s.rsvpGo}
        </button>
      ) : null}

      {!e.hasEnded && active && !confirmCancel ? (
        <button
          type="button"
          className="soc-btn soc-btn--secondary soc-btn--sm"
          disabled={busy}
          onClick={() => setConfirmCancel(true)}
          data-action="rsvp-cancel"
        >
          {rsvpStatus === 'waitlist' ? s.rsvpLeaveWaitlist : s.rsvpCantMake}
        </button>
      ) : null}

      {confirmCancel && rsvp ? (
        <div className="soc-card__report" role="alertdialog" aria-label={s.rsvpCantMake}>
          <p className="soc-body">{s.rsvpCancelWarn}</p>
          <div className="soc-card__report-row">
            <button
              type="button"
              className="soc-btn soc-btn--danger soc-btn--sm"
              disabled={busy}
              onClick={() => cancelRsvp(rsvp.id)}
            >
              {s.rsvpCancelConfirm}
            </button>
            <button
              type="button"
              className="soc-btn soc-btn--secondary soc-btn--sm"
              onClick={() => setConfirmCancel(false)}
            >
              {s.rsvpKeep}
            </button>
          </div>
        </div>
      ) : null}

      <SocCheckinPanel locale={locale} client={client} event={e} />

      {note ? (
        <p className="soc-card__share-note" role={note.tone === 'alert' ? 'alert' : 'status'}>
          {note.text}
        </p>
      ) : null}
      <p className="soc-card__footer" data-testid="event-going-state">
        {goingState(s, rsvpStatus, e.isHost)}
      </p>
      </article>
    </section>
  )
}
