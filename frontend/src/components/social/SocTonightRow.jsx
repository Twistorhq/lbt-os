import { getStrings } from './strings'
import './social.css'

/**
 * SocTonightRow (TW-1826): the horizontal row in the center column
 * where other social products put stories. Social has no stories;
 * what a member going out needs in that slot is tonight itself —
 * the local events and nights forming near them, from the real
 * listings the feed client already serves, source attribution
 * carried on every card. Cards link out to the listing's source.
 *
 * Prepared by Twistor Holdings LLC
 */
export function formatListingWhen(startsAt, locale = 'en') {
  if (!startsAt) return ''
  const d = new Date(startsAt)
  if (Number.isNaN(d.getTime())) return ''
  return new Intl.DateTimeFormat(locale === 'es' ? 'es' : 'en', {
    weekday: 'short',
    hour: 'numeric',
    minute: '2-digit',
  }).format(d)
}

/**
 * TW-1828 finish (card spec): the Tonight strip holds listing cards
 * only. Tapping a card opens the listing detail in the app (onOpen,
 * GET /social/listings/{id}), never a story and never the source
 * directly; the detail's source link is the listing's one outbound
 * action. Without onOpen (older callers) the card keeps its source
 * link. Listings carry no RSVP and no social proof.
 */
export default function SocTonightRow({ locale = 'en', listings = [], onOpen = null }) {
  const s = getStrings(locale).feed

  function whenLabel(startsAt) {
    return formatListingWhen(startsAt, locale)
  }

  return (
    <section className="soc-tonight" id="soc-tonight" aria-label={s.tonightTitle}>
      <h2 className="soc-section-title soc-tonight__title">{s.tonightTitle}</h2>
      {listings.length === 0 ? (
        <p className="soc-body">{s.tonightEmpty}</p>
      ) : (
        <div className="soc-tonight__track">
          {listings.map((l) => {
            const body = (
              <>
                <p className="soc-tonight__when">
                  {whenLabel(l.startsAt)}
                  {l.bandLabel ? (
                    <span className="soc-chip soc-tonight__band">{l.bandLabel}</span>
                  ) : null}
                </p>
                <p className="soc-tonight__name">{l.title}</p>
                <p className="soc-tonight__venue">
                  {[l.venueName, l.neighborhood || l.city].filter(Boolean).join(' · ')}
                </p>
                {l.attributionText ? (
                  <p className="soc-tonight__attribution">{l.attributionText}</p>
                ) : null}
              </>
            )
            if (onOpen) {
              return (
                <button
                  key={l.id}
                  type="button"
                  className="soc-tonight__card"
                  data-night-kind="listing"
                  data-listing-id={l.id}
                  onClick={() => onOpen(l.id)}
                >
                  {body}
                </button>
              )
            }
            return l.sourceUrl ? (
              <a
                key={l.id}
                className="soc-tonight__card"
                href={l.sourceUrl}
                target="_blank"
                rel="noreferrer"
              >
                {body}
              </a>
            ) : (
              <article key={l.id} className="soc-tonight__card">
                {body}
              </article>
            )
          })}
        </div>
      )}
    </section>
  )
}
