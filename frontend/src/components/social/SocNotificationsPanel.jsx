import { getStrings } from './strings'
import { formatRelativeTime } from './SocPostCard'
import './social.css'

/**
 * SocNotificationsPanel (TW-1823): the member notifications surface.
 *
 * Three honest states, driven by the client result:
 *  - 'not-live': the backend has no member inbox yet (gap named on
 *    TW-1823). The panel says so plainly and never shows a fake
 *    empty inbox.
 *  - 'ready' with no rows: a true empty inbox.
 *  - 'ready' with rows: likes, comments, and group activity under
 *    the proposed contract in lib/socialFeed, with mark-all-read.
 *  - TW-1828: each unread row carries its own Mark read action
 *    (POST /social/notifications/{id}/read), and a failed read
 *    write says so instead of silently keeping the badge.
 *
 * Prepared by Twistor Holdings LLC
 */
export default function SocNotificationsPanel({
  locale = 'en',
  state,
  onClose,
  onMarkAllRead,
  onMarkRead,
  onOpen = null,
  note = null,
}) {
  const s = getStrings(locale).feed
  const { status, notifications } = state
  const unread = notifications.filter((n) => !n.read).length

  return (
    <section className="soc-notifs" aria-label={s.notifications}>
      <div className="soc-notifs__head">
        <h2 className="soc-section-title">{s.notifications}</h2>
        <button type="button" className="soc-btn soc-btn--text" onClick={onClose}>
          {s.notificationsClose}
        </button>
      </div>

      {status === 'error' ? (
        <p className="soc-body">{s.notificationsError}</p>
      ) : null}

      {status === 'not-live' ? (
        <div>
          <p className="soc-body">
            <strong>{s.notificationsNotLiveTitle}</strong>
          </p>
          <p className="soc-body">{s.notificationsNotLiveBody}</p>
        </div>
      ) : null}

      {status === 'ready' && notifications.length === 0 ? (
        <p className="soc-body">{s.notificationsEmpty}</p>
      ) : null}

      {status === 'ready' && notifications.length > 0 ? (
        <div>
          {unread > 0 && onMarkAllRead ? (
            <button type="button" className="soc-btn soc-btn--text" onClick={onMarkAllRead}>
              {s.markAllRead}
            </button>
          ) : null}
          <ul className="soc-notifs__list">
            {notifications.map((n) => (
              <li
                key={n.id}
                className="soc-notifs__item"
                data-read={n.read ? 'true' : 'false'}
              >
                {/* Card spec "notification row". The avatar slot shows the
                    kind, never an actor: the v7 inbox carries no actor
                    identity by design (founder question pending). */}
                <div className="soc-notifs__row">
                  <span className="soc-notifs__glyph" aria-hidden="true">
                    {(s.notifKinds[n.kind] || s.notifKinds.other).charAt(0)}
                  </span>
                  <div>
                    {onOpen && n.postId ? (
                      <button
                        type="button"
                        className="soc-notifs__open"
                        data-action="open-notification"
                        onClick={() => onOpen(n)}
                      >
                        {n.text}
                      </button>
                    ) : (
                      <p className="soc-notifs__text">{n.text}</p>
                    )}
                    <p className="soc-notifs__meta">
                      {[s.notifKinds[n.kind] || s.notifKinds.other, formatRelativeTime(n.createdAt, s)]
                        .filter(Boolean)
                        .join(' · ')}
                    </p>
                  </div>
                </div>
                {!n.read && onMarkRead ? (
                  <button
                    type="button"
                    className="soc-btn soc-btn--secondary soc-btn--sm"
                    onClick={() => onMarkRead(n.id)}
                  >
                    {s.markRead}
                  </button>
                ) : null}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {note ? (
        <p className="soc-card__share-note" role="alert">
          {note}
        </p>
      ) : null}
    </section>
  )
}
