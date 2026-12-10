import { useState } from 'react'
import SocAvatar from './SocAvatar'
import { fill, getStrings } from './strings'
import { formatListingWhen } from './SocTonightRow'
import './social.css'

/**
 * SocEventCard (TW-1828 finish, card spec "Member event card"): one
 * member-hosted night from the nights composite read
 * (kind "member_event"), in the product's one card form.
 *
 * 1. Header: the host (avatar, name), "hosting" and the group on the
 *    context line.
 * 2. Body: title, time, venue label, city.
 * 4. Actions: event actions only. "I'm going" (POST
 *    /social/events/{id}/rsvps) when the viewer has no RSVP, and
 *    "Details" opening the RSVP card (the night page), where changing
 *    or cancelling an RSVP resolves with its warning.
 *    The proof line names up to two people the viewer follows who are
 *    going, with a count for the rest (server-filtered: follows,
 *    attendance setting, blocks, bans).
 * 5. Footer: the viewer's own going-state.
 *
 * Prepared by Twistor Holdings LLC
 */
export function proofLine(s, friends, friendsCount) {
  if (!friends || friends.length === 0 || !friendsCount) return ''
  if (friendsCount === 1) return fill(s.nightFriendsOne, { name: friends[0].displayName })
  if (friendsCount === 2 && friends.length >= 2) {
    return fill(s.nightFriendsTwo, {
      first: friends[0].displayName,
      second: friends[1].displayName,
    })
  }
  if (friends.length >= 2) {
    return fill(s.nightFriendsTwoMore, {
      first: friends[0].displayName,
      second: friends[1].displayName,
      count: friendsCount - 2,
    })
  }
  return fill(s.nightFriendsMany, { name: friends[0].displayName, count: friendsCount - 1 })
}

/** A metro slug ("denver") as a place name ("Denver"). */
export function placeLabel(city) {
  if (!city) return ''
  return city
    .split(/[\s_-]+/)
    .map((w) => (w ? w.charAt(0).toUpperCase() + w.slice(1) : w))
    .join(' ')
}

export function goingState(s, status, isHost) {
  if (isHost) return s.nightHostingShort
  if (status === 'going') return s.rsvpGoing
  if (status === 'requested') return s.rsvpRequestedShort
  if (status === 'waitlist') return s.rsvpWaitlistShort
  if (status === 'declined') return s.rsvpDeclinedShort
  return s.rsvpNone
}

export default function SocEventCard({ locale = 'en', night, client, onOpen, onChanged }) {
  const s = getStrings(locale).feed
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState(null)
  const proof = proofLine(s, night.friendsGoing, night.friendsGoingCount)

  async function going() {
    if (busy || !client || !client.rsvpEvent) return
    setBusy(true)
    setNote(null)
    try {
      const res = await client.rsvpEvent(night.id)
      if (res.status === 'refused') setNote(s.rsvpRefusedShort)
      else if (onChanged) onChanged()
    } catch {
      setNote(s.actionFailed)
    } finally {
      setBusy(false)
    }
  }

  return (
    <article
      className="soc-card soc-card--event"
      data-night-kind="member_event"
      data-night-key={night.key}
      data-event-id={night.id}
    >
      <header className="soc-card__head">
        <SocAvatar name={night.hostName || s.authorMember} className="soc-card__avatar" />
        <div className="soc-card__who">
          <p className="soc-card__author">{night.hostName || s.authorMember}</p>
          <p className="soc-card__meta">
            {[s.nightHostingLine, night.groupName].filter(Boolean).join(' · ')}
          </p>
        </div>
      </header>

      <h3 className="soc-card__title">{night.title}</h3>
      <p className="soc-card__body">
        {[formatListingWhen(night.startsAt, locale), night.venueLabel, placeLabel(night.city)]
          .filter(Boolean)
          .join(' · ')}
      </p>

      <p className="soc-card__proof" data-testid="event-proof">
        {proof || fill(s.nightGoingCount, { count: night.goingCount })}
      </p>

      <div className="soc-card__actions" role="group" aria-label={night.title}>
        {!night.isHost && !night.viewerRsvpStatus ? (
          <button
            type="button"
            className="soc-card__action soc-card__action--primary"
            data-action="rsvp"
            disabled={busy}
            onClick={going}
          >
            {s.rsvpGo}
          </button>
        ) : null}
        <button
          type="button"
          className="soc-card__action"
          data-action="night-details"
          onClick={() => onOpen && onOpen(night.id)}
        >
          {s.nightDetails}
        </button>
      </div>
      {note ? (
        <p className="soc-card__share-note" role="alert">
          {note}
        </p>
      ) : null}

      <p className="soc-card__footer" data-testid="event-going-state">
        {goingState(s, night.viewerRsvpStatus, night.isHost)}
      </p>
    </article>
  )
}
