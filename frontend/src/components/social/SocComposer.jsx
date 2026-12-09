import { useState } from 'react'
import { fill, getStrings } from './strings'
import './social.css'

const MAX_BODY = 4000

/**
 * SocComposer (TW-1823): the post composer at the top of the feed.
 * Text posts go to the metro or to a group the member belongs to,
 * through the live POST /social/posts contract. The photo button is
 * present and honest: media upload has no backend endpoint yet
 * (TW-1823 gap), so it explains itself instead of pretending to
 * attach anything.
 *
 * Prepared by Twistor Holdings LLC
 */
export default function SocComposer({ locale = 'en', groups = [], onPost }) {
  const s = getStrings(locale).feed
  const [body, setBody] = useState('')
  const [target, setTarget] = useState('metro')
  const [posting, setPosting] = useState(false)
  const [error, setError] = useState(null)
  const [photoNote, setPhotoNote] = useState(false)

  const myGroups = groups.filter((g) => g.viewerMembershipStatus === 'active')
  const tooLong = body.length > MAX_BODY
  const canPost = body.trim().length > 0 && !tooLong && !posting

  async function submit() {
    if (!canPost) return
    setPosting(true)
    setError(null)
    try {
      await onPost({
        body: body.trim(),
        groupId: target === 'metro' ? null : target,
      })
      setBody('')
      setTarget('metro')
    } catch {
      setError(s.errorBody)
    } finally {
      setPosting(false)
    }
  }

  return (
    <section className="soc-composer" aria-label={s.composerPost}>
      <label className="soc-sr-only" htmlFor="soc-composer-body">
        {s.composerPlaceholder}
      </label>
      <textarea
        id="soc-composer-body"
        className="soc-composer__input"
        placeholder={s.composerPlaceholder}
        value={body}
        rows={3}
        onChange={(e) => setBody(e.target.value)}
      />
      {tooLong ? (
        <p className="soc-composer__warn" role="alert">
          {s.composerTooLong}
        </p>
      ) : null}
      <div className="soc-composer__row">
        <label className="soc-sr-only" htmlFor="soc-composer-target">
          {s.composerMetro}
        </label>
        <select
          id="soc-composer-target"
          className="soc-composer__select"
          value={target}
          onChange={(e) => setTarget(e.target.value)}
        >
          <option value="metro">{s.composerMetro}</option>
          {myGroups.map((g) => (
            <option key={g.id} value={g.id}>
              {fill(s.composerGroup, { name: g.name })}
            </option>
          ))}
        </select>
        <button
          type="button"
          className="soc-btn soc-btn--text"
          aria-expanded={photoNote}
          onClick={() => setPhotoNote((v) => !v)}
        >
          {s.composerPhoto}
        </button>
        <button
          type="button"
          className="soc-btn soc-btn--primary soc-composer__post"
          disabled={!canPost}
          onClick={submit}
        >
          {posting ? s.composerPosting : s.composerPost}
        </button>
      </div>
      {photoNote ? <p className="soc-composer__note">{s.composerPhotoNote}</p> : null}
      {error ? (
        <p className="soc-composer__warn" role="alert">
          {error}
        </p>
      ) : null}
    </section>
  )
}
