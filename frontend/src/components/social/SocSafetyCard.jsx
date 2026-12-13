import { useEffect, useId, useState } from 'react'
import { getStrings } from './strings'
import './social.css'

/**
 * SocSafetyCard (TW-1826, wired TW-1828): the safety net, carried in
 * the right rail where other social products sell the space.
 *
 * TW-1828 makes the card do what it describes. The member's trusted
 * contacts are read from GET /social/me/trusted-contacts and added
 * through POST /social/me/trusted-contacts (the TW-1496 routes the
 * welfare escalation already reads). The contact's phone or email is
 * sent once and stored only as a hash server-side; the card never
 * shows it back. Loading, error, empty, and listed are four separate
 * states; a failed add says so and keeps what the member typed.
 *
 * Prepared by Twistor Holdings LLC
 */
export default function SocSafetyCard({ locale = 'en', client = null }) {
  const s = getStrings(locale).feed
  // Unique per card: the mobile home mounts more than one feed screen.
  const uid = useId()
  const [open, setOpen] = useState(false)
  const [contacts, setContacts] = useState({ status: 'loading', rows: [] })
  const [adding, setAdding] = useState(false)
  const [name, setName] = useState('')
  const [channel, setChannel] = useState('')
  const [relationship, setRelationship] = useState('')
  const [saveState, setSaveState] = useState('idle')

  const wired = Boolean(client && typeof client.fetchTrustedContacts === 'function')

  useEffect(() => {
    if (!wired) return undefined
    let live = true
    client
      .fetchTrustedContacts()
      .then((rows) => {
        if (live) setContacts({ status: 'ready', rows })
      })
      .catch(() => {
        if (live) setContacts({ status: 'error', rows: [] })
      })
    return () => {
      live = false
    }
  }, [client, wired])

  const canSave =
    name.trim().length > 0 && channel.trim().length >= 3 && saveState !== 'saving'

  async function save() {
    if (!canSave) return
    setSaveState('saving')
    try {
      const rows = await client.addTrustedContact({
        name: name.trim(),
        channel: channel.trim(),
        relationship: relationship.trim(),
      })
      setContacts({ status: 'ready', rows })
      setName('')
      setChannel('')
      setRelationship('')
      setAdding(false)
      setSaveState('saved')
    } catch {
      setSaveState('failed')
    }
  }

  return (
    <section className="soc-safety" id="soc-safety" aria-label={s.safetyCardTitle}>
      <div className="soc-safety__head">
        <svg
          className="soc-safety__glyph"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.7"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden="true"
        >
          <path d="M12 3l7 2.4V11c0 4.6-2.9 7.8-7 9.6C7.9 18.8 5 15.6 5 11V5.4Z" />
          <path d="m9.2 11.6 2.1 2.1 4.3-4.4" />
        </svg>
        <h2 className="soc-section-title soc-safety__title">{s.safetyCardTitle}</h2>
      </div>
      <p className="soc-body">{s.safetyCardBody}</p>

      {wired ? (
        <div className="soc-safety__contacts" data-testid="trusted-contacts">
          <h3 className="soc-safety__subtitle">{s.trustedTitle}</h3>
          {contacts.status === 'loading' ? (
            <p className="soc-body" role="status">
              {s.trustedLoading}
            </p>
          ) : null}
          {contacts.status === 'error' ? (
            <p className="soc-body" role="alert">
              {s.trustedError}
            </p>
          ) : null}
          {contacts.status === 'ready' && contacts.rows.length === 0 ? (
            <p className="soc-body">{s.trustedEmpty}</p>
          ) : null}
          {contacts.status === 'ready' && contacts.rows.length > 0 ? (
            <ul className="soc-safety__list">
              {contacts.rows.map((c) => (
                <li key={c.id}>
                  {c.contactName}
                  {c.relationship ? ` · ${c.relationship}` : ''}
                </li>
              ))}
            </ul>
          ) : null}
          {saveState === 'saved' ? (
            <p className="soc-card__share-note" role="status">
              {s.trustedSaved}
            </p>
          ) : null}
          {adding ? (
            <div className="soc-safety__form">
              <label className="soc-card__field" htmlFor={`soc-trusted-name-${uid}`}>
                {s.trustedName}
              </label>
              <input
                id={`soc-trusted-name-${uid}`}
                className="soc-card__comment-input"
                value={name}
                maxLength={120}
                onChange={(e) => setName(e.target.value)}
              />
              <label className="soc-card__field" htmlFor={`soc-trusted-channel-${uid}`}>
                {s.trustedChannel}
              </label>
              <input
                id={`soc-trusted-channel-${uid}`}
                className="soc-card__comment-input"
                value={channel}
                maxLength={320}
                onChange={(e) => setChannel(e.target.value)}
              />
              <label className="soc-card__field" htmlFor={`soc-trusted-rel-${uid}`}>
                {s.trustedRelationship}
              </label>
              <input
                id={`soc-trusted-rel-${uid}`}
                className="soc-card__comment-input"
                value={relationship}
                maxLength={80}
                onChange={(e) => setRelationship(e.target.value)}
              />
              <p className="soc-body soc-body--dim">{s.trustedPrivacy}</p>
              <div className="soc-card__report-row">
                <button
                  type="button"
                  className="soc-btn soc-btn--primary soc-btn--sm"
                  disabled={!canSave}
                  onClick={save}
                >
                  {saveState === 'saving' ? s.trustedSaving : s.trustedSave}
                </button>
                <button
                  type="button"
                  className="soc-btn soc-btn--secondary soc-btn--sm"
                  onClick={() => setAdding(false)}
                >
                  {s.cancel}
                </button>
              </div>
              {saveState === 'failed' ? (
                <p className="soc-card__share-note" role="alert">
                  {s.trustedFailed}
                </p>
              ) : null}
            </div>
          ) : (
            <button
              type="button"
              className="soc-btn soc-btn--secondary soc-btn--sm"
              onClick={() => {
                setAdding(true)
                setSaveState('idle')
              }}
            >
              {s.trustedAdd}
            </button>
          )}
        </div>
      ) : null}

      <button
        type="button"
        className="soc-btn soc-btn--secondary soc-btn--sm"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
      >
        {s.safetyCardHow}
      </button>
      {open ? <p className="soc-body soc-safety__how">{s.safetyCardHowBody}</p> : null}
    </section>
  )
}
