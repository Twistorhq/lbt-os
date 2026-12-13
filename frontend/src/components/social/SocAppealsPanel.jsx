import { useCallback, useEffect, useState } from 'react'
import { fill, getStrings } from './strings'
import { formatRelativeTime } from './SocPostCard'
import './social.css'

/**
 * SocAppealsPanel (TW-1828 finish): the member's own appeal screen.
 *
 * Reads GET /social/me/moderation: the actions that bind the member
 * (their sanctions; bans on their identity) in subject-safe shape, each
 * with its appeal position from the same rule the backend enforces when
 * an appeal is filed (TW-945: one open appeal at a time, a 30-day
 * cooldown after a decision, at most two decided appeals). Files
 * through POST /social/safety/appeals and re-reads, so the state shown
 * is always the server's.
 *
 * States, all distinct and never silent: loading, error, nothing on the
 * account, and per action: can appeal, appeal in, cooldown (with the
 * date), both appeals used, and ended (nothing left to appeal). A
 * refusal from the server shows its honest state, never a fake success.
 *
 * Member surface only: no staff controls, no reporter, no staff notes.
 *
 * Prepared by Twistor Holdings LLC
 */
function dateLabel(iso, locale) {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  return new Intl.DateTimeFormat(locale === 'es' ? 'es' : 'en', {
    month: 'long',
    day: 'numeric',
    year: 'numeric',
  }).format(d)
}

export default function SocAppealsPanel({ locale = 'en', client, onClose }) {
  const s = getStrings(locale).feed
  const [state, setState] = useState({ status: 'loading', actions: [] })
  const [drafts, setDrafts] = useState({})
  const [busyId, setBusyId] = useState(null)
  const [notes, setNotes] = useState({})

  const load = useCallback(async () => {
    setState({ status: 'loading', actions: [] })
    try {
      setState({ status: 'ready', actions: await client.fetchMyModeration() })
    } catch {
      setState({ status: 'error', actions: [] })
    }
  }, [client])

  useEffect(() => {
    load()
  }, [load])

  async function submit(action) {
    const statement = (drafts[action.id] || '').trim()
    if (!statement || busyId) return
    setBusyId(action.id)
    setNotes((n) => ({ ...n, [action.id]: null }))
    try {
      const res = await client.fileAppeal({
        targetType: action.targetType,
        targetId: action.id,
        statement,
      })
      setState({ status: 'ready', actions: res.actions })
      setDrafts((d) => ({ ...d, [action.id]: '' }))
      setNotes((n) => ({
        ...n,
        [action.id]:
          res.status === 'filed'
            ? { tone: 'status', text: s.appealSent }
            : { tone: 'alert', text: s.appealRefused },
      }))
    } catch {
      setNotes((n) => ({ ...n, [action.id]: { tone: 'alert', text: s.actionFailed } }))
    } finally {
      setBusyId(null)
    }
  }

  function title(a) {
    if (a.targetType === 'ban') {
      return a.scope === 'group'
        ? fill(s.modGroupBan, { group: a.groupName || s.modAGroup })
        : s.modPlatformBan
    }
    return s.modLevels[a.level] || s.modLevels.other
  }

  function position(a) {
    const p = a.appeal
    if (p.state === 'pending') return s.appealPending
    if (p.state === 'cooldown') {
      return fill(s.appealCooldown, { date: dateLabel(p.nextEligibleAt, locale) })
    }
    if (p.state === 'limit_reached') return fill(s.appealLimit, { max: p.appealsMax })
    if (p.state === 'not_appealable') return s.appealEnded
    return fill(s.appealEligible, {
      left: Math.max(0, p.appealsMax - p.appealsDecided),
    })
  }

  return (
    <section className="soc-notifs soc-appeals" aria-label={s.appealsTitle}>
      <div className="soc-notifs__head">
        <h2 className="soc-section-title">{s.appealsTitle}</h2>
        <button type="button" className="soc-btn soc-btn--secondary soc-btn--sm" onClick={onClose}>
          {s.panelClose}
        </button>
      </div>

      {state.status === 'loading' ? (
        <p className="soc-body" role="status">
          {s.appealsLoading}
        </p>
      ) : null}
      {state.status === 'error' ? (
        <>
          <p className="soc-body" role="alert">
            {s.appealsError}
          </p>
          <button type="button" className="soc-btn soc-btn--primary soc-btn--sm" onClick={load}>
            {s.retry}
          </button>
        </>
      ) : null}
      {state.status === 'ready' && state.actions.length === 0 ? (
        <p className="soc-body" data-testid="appeals-empty">
          {s.appealsEmpty}
        </p>
      ) : null}

      {state.status === 'ready' && state.actions.length > 0 ? (
        <ul className="soc-notifs__list">
          {state.actions.map((a) => (
            <li key={`${a.targetType}:${a.id}`} className="soc-appeal" data-action-id={a.id}>
              <p className="soc-notifs__text">
                <strong>{title(a)}</strong>
              </p>
              <p className="soc-notifs__meta">
                {[
                  s.modReasons[a.reasonCategory] || s.modReasons.other,
                  a.createdAt ? formatRelativeTime(a.createdAt, s) : '',
                  a.expiresAt ? fill(s.modEnds, { date: dateLabel(a.expiresAt, locale) }) : '',
                ]
                  .filter(Boolean)
                  .join(' · ')}
              </p>
              <p className="soc-body" data-testid="appeal-position" data-state={a.appeal.state}>
                {position(a)}
              </p>

              {a.myAppeals.length > 0 ? (
                <ul className="soc-appeal__history">
                  {a.myAppeals.map((x) => (
                    <li key={x.id}>
                      {fill(s.appealHistoryLine, {
                        status: s.appealStatus[x.status] || x.status,
                        date: dateLabel(x.createdAt, locale),
                      })}
                      {x.status === 'submitted' && x.slaDueAt
                        ? ` ${fill(s.appealDecideBy, { date: dateLabel(x.slaDueAt, locale) })}`
                        : ''}
                    </li>
                  ))}
                </ul>
              ) : null}

              {a.appeal.canFile ? (
                <div className="soc-card__report">
                  <label className="soc-card__field" htmlFor={`soc-appeal-${a.id}`}>
                    {s.appealLabel}
                  </label>
                  <textarea
                    id={`soc-appeal-${a.id}`}
                    className="soc-composer__input"
                    rows={3}
                    maxLength={4000}
                    value={drafts[a.id] || ''}
                    onChange={(e) => setDrafts((d) => ({ ...d, [a.id]: e.target.value }))}
                  />
                  <div className="soc-card__report-row">
                    <button
                      type="button"
                      className="soc-btn soc-btn--primary soc-btn--sm"
                      disabled={!(drafts[a.id] || '').trim() || busyId === a.id}
                      onClick={() => submit(a)}
                    >
                      {busyId === a.id ? s.appealSending : s.appealSend}
                    </button>
                  </div>
                </div>
              ) : null}

              {notes[a.id] ? (
                <p
                  className="soc-card__share-note"
                  role={notes[a.id].tone === 'alert' ? 'alert' : 'status'}
                >
                  {notes[a.id].text}
                </p>
              ) : null}
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  )
}
