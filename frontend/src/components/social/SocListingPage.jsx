import { useCallback, useEffect, useState } from 'react'
import { getStrings } from './strings'
import { formatListingWhen } from './SocTonightRow'
import './social.css'

/**
 * SocListingPage (TW-1828 finish, card spec "Listing card"): the
 * in-app detail for one ingested listing, read through its canonical
 * route GET /social/listings/{listing_id} (TW-1830 settlement: listings
 * and member events are sibling kinds, never merged).
 *
 * No member header: the source is the byline. Body: title, time,
 * venue label, city. Footer: attribution and the external source link,
 * the card's only outbound action. No RSVP, no going-state, no social
 * proof: listings have no native RSVP by design, and nothing here may
 * imply one exists. The source link is the listing's own event page
 * (primary_source_url), never a source API URL.
 *
 * Prepared by Twistor Holdings LLC
 */
export default function SocListingPage({ locale = 'en', client, listingId, onBack }) {
  const s = getStrings(locale).feed
  const [state, setState] = useState({ status: 'loading', listing: null })

  const load = useCallback(async () => {
    setState({ status: 'loading', listing: null })
    try {
      setState(await client.fetchListing(listingId))
    } catch {
      setState({ status: 'error', listing: null })
    }
  }, [client, listingId])

  useEffect(() => {
    load()
  }, [load])

  const back = (
    <button type="button" className="soc-btn soc-btn--secondary soc-btn--sm" onClick={onBack}>
      {s.nightBack}
    </button>
  )

  if (state.status !== 'ready') {
    return (
      <section className="soc-night" aria-label={s.listingTitle}>
        {back}
        {state.status === 'loading' ? (
          <p className="soc-body" role="status">
            {s.nightLoading}
          </p>
        ) : (
          <p className="soc-body" role={state.status === 'error' ? 'alert' : 'status'}>
            {state.status === 'error' ? s.listingError : s.listingUnavailable}
          </p>
        )}
      </section>
    )
  }

  const l = state.listing
  return (
    <section className="soc-night" aria-label={l.title} data-listing-id={l.id}>
      {back}
      <article className="soc-card soc-card--listing" data-night-kind="listing">
        <header className="soc-card__head">
          <div className="soc-card__who">
            <p className="soc-card__author">{l.attributionText || s.listingSourceUnknown}</p>
            <p className="soc-card__meta">{s.listingByline}</p>
          </div>
        </header>
        <h2 className="soc-card__title">{l.title}</h2>
        <p className="soc-card__body">
          {[formatListingWhen(l.startsAt, locale), l.venueName, l.neighborhood || l.city]
            .filter(Boolean)
            .join(' · ')}
        </p>
        {l.bandLabel ? <span className="soc-chip">{l.bandLabel}</span> : null}
        <p className="soc-card__footer">
          {l.sourceUrl ? (
            <a
              className="soc-link"
              href={l.sourceUrl}
              target="_blank"
              rel="noreferrer"
              data-action="listing-source"
            >
              {s.listingSourceLink}
            </a>
          ) : (
            s.listingNoSource
          )}
        </p>
      </article>
    </section>
  )
}
