import { useState } from 'react'
import { getStrings } from './strings'
import './social.css'

/**
 * SocSafetyCard (TW-1826): the safety net, carried in the right
 * rail where other social products sell the space. It is the
 * product's moat stated where a member will actually see it: what
 * the welfare check is, and how it works, one tap open.
 *
 * Honest scope: this card is the entry point. Contact management
 * itself opens with the Safety Desk surface; the card claims
 * nothing the member cannot do from here beyond reading how the
 * net works (gap named on TW-1826).
 *
 * Prepared by Twistor Holdings LLC
 */
export default function SocSafetyCard({ locale = 'en' }) {
  const s = getStrings(locale).feed
  const [open, setOpen] = useState(false)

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
      <button
        type="button"
        className="soc-btn soc-btn--text"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
      >
        {s.safetyCardHow}
      </button>
      {open ? <p className="soc-body soc-safety__how">{s.safetyCardHowBody}</p> : null}
    </section>
  )
}
