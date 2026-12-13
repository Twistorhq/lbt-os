import { useId, useRef, useState } from 'react'
import { fill, getStrings } from './strings'
import { POST_FORMATS, QUICK_MAX_CHARS } from '../../lib/socialFeed'
import './social.css'

const MAX_BODY = 4000

const FORMAT_CAPS = {
  quick: QUICK_MAX_CHARS,
  update: MAX_BODY,
  video: MAX_BODY,
}

/**
 * SocComposer (TW-1823, integrated formats TW-1824): one composer
 * for the whole app. The member picks the format — Quick
 * (Twitter/Threads-style, capped at 280), Update (Facebook-style
 * long-form, the full 4,000), or Video (media-first) — and the
 * composer changes shape around the choice: quick is one fast box,
 * update gets room, video leads with the clip and treats the text
 * as its caption. The choice never changes which app the member is
 * in; every format posts into the same feed through the same
 * POST /social/posts contract.
 *
 * Media honesty carries over from TW-1823 and extends to video:
 * attaching goes through the client's uploadMedia contract. While
 * the media endpoint is not live the attach explains itself
 * (composerVideoNote / composerPhotoNote) instead of pretending,
 * and a video post cannot be submitted without a clip attached.
 * Length is counted on the trimmed body — the text that actually
 * posts — so the composer's caps and the feed's format derivation
 * (which also trims) never disagree about a post's shape.
 *
 * Prepared by Twistor Holdings LLC
 */
export default function SocComposer({
  locale = 'en',
  groups = [],
  client = null,
  onPost,
  // Founder redesign (Dec 13 2026): the surface the composer sits on
  // picks its starting format (Quick on the quick-text surface). The
  // member can still switch; 'update' stays the default everywhere else.
  defaultFormat = 'update',
}) {
  const s = getStrings(locale).feed
  // Unique per composer: the mobile home mounts more than one.
  const uid = useId()
  const bodyId = `soc-composer-body-${uid}`
  const targetId = `soc-composer-target-${uid}`
  const [format, setFormat] = useState(
    ['quick', 'update', 'video'].includes(defaultFormat) ? defaultFormat : 'update',
  )
  const [body, setBody] = useState('')
  const [target, setTarget] = useState('metro')
  const [posting, setPosting] = useState(false)
  const [error, setError] = useState(null)
  const [photoNote, setPhotoNote] = useState(false)
  const [videoNote, setVideoNote] = useState(false)
  const [videoRef, setVideoRef] = useState(null)
  const [videoName, setVideoName] = useState('')
  const [photoRef, setPhotoRef] = useState(null)
  const [photoName, setPhotoName] = useState('')
  const [attachError, setAttachError] = useState(false)
  const fileRef = useRef(null)
  const photoFileRef = useRef(null)

  const myGroups = groups.filter((g) => g.viewerMembershipStatus === 'active')
  const cap = FORMAT_CAPS[format]
  const trimmedLength = body.trim().length
  const tooLong = trimmedLength > cap
  const needsVideo = format === 'video' && !videoRef
  const canPost =
    !tooLong && !posting && (format === 'video' ? !needsVideo : trimmedLength > 0)

  const placeholder =
    format === 'quick'
      ? s.composerQuickPlaceholder
      : format === 'video'
        ? s.composerVideoPlaceholder
        : s.composerPlaceholder

  function pickFormat(next) {
    setFormat(next)
    setError(null)
    if (next !== 'video') setVideoNote(false)
  }

  async function attachVideo(event) {
    const file = event.target.files && event.target.files[0]
    event.target.value = ''
    if (!file) return
    setAttachError(false)
    if (!client || !client.uploadMedia) {
      setVideoNote(true)
      return
    }
    try {
      const ref = await client.uploadMedia(file)
      setVideoRef(ref)
      setVideoName(file.name)
      setVideoNote(false)
    } catch (err) {
      if (err && err.notLive) {
        setVideoNote(true)
      } else {
        setAttachError(true)
      }
    }
  }

  async function attachPhoto(event) {
    const file = event.target.files && event.target.files[0]
    event.target.value = ''
    if (!file) return
    setAttachError(false)
    if (!client || !client.uploadMedia) {
      setPhotoNote(true)
      return
    }
    try {
      const ref = await client.uploadMedia(file)
      setPhotoRef(ref)
      setPhotoName(file.name)
      setPhotoNote(false)
    } catch (err) {
      if (err && err.notLive) {
        setPhotoNote(true)
      } else {
        setAttachError(true)
      }
    }
  }

  async function submit() {
    if (!canPost) return
    setPosting(true)
    setError(null)
    try {
      await onPost({
        body: body.trim(),
        groupId: target === 'metro' ? null : target,
        format,
        mediaRefs:
          format === 'video'
            ? videoRef
              ? [videoRef]
              : []
            : photoRef
              ? [photoRef]
              : [],
      })
      setBody('')
      setTarget('metro')
      setVideoRef(null)
      setVideoName('')
      setPhotoRef(null)
      setPhotoName('')
    } catch {
      setError(s.errorBody)
    } finally {
      setPosting(false)
    }
  }

  return (
    <section className="soc-composer" aria-label={s.composerPost}>
      <div className="soc-composer__formats" role="group" aria-label={s.composerPost}>
        {POST_FORMATS.map((f) => (
          <button
            key={f}
            type="button"
            className="soc-chip soc-chip--filter"
            data-format={f}
            aria-pressed={format === f}
            onClick={() => pickFormat(f)}
          >
            {f === 'quick'
              ? s.formatQuick
              : f === 'video'
                ? s.formatVideo
                : s.formatUpdate}
          </button>
        ))}
      </div>

      {format === 'video' ? (
        <div className="soc-composer__video-slot">
          {videoRef ? (
            <p className="soc-composer__note" role="status">
              {fill(s.videoAttached, { name: videoName })}
            </p>
          ) : (
            <button
              type="button"
              className="soc-btn soc-btn--text"
              onClick={() => fileRef.current && fileRef.current.click()}
            >
              {s.composerVideo}
            </button>
          )}
          <input
            ref={fileRef}
            type="file"
            accept="video/*"
            className="soc-sr-only"
            aria-label={s.composerVideo}
            onChange={attachVideo}
          />
        </div>
      ) : null}
      {videoNote ? <p className="soc-composer__note">{s.composerVideoNote}</p> : null}
      {attachError ? (
        <p className="soc-composer__warn" role="alert">
          {s.attachFailed}
        </p>
      ) : null}

      <label className="soc-sr-only" htmlFor={bodyId}>
        {placeholder}
      </label>
      <textarea
        id={bodyId}
        className="soc-composer__input"
        placeholder={placeholder}
        value={body}
        rows={format === 'quick' ? 2 : format === 'update' ? 5 : 3}
        onChange={(e) => setBody(e.target.value)}
      />
      <p className="soc-composer__count" aria-hidden="true">
        {fill(s.charCount, { count: trimmedLength, max: cap })}
      </p>
      {tooLong ? (
        <p className="soc-composer__warn" role="alert">
          {format === 'quick' ? s.quickTooLong : s.composerTooLong}
        </p>
      ) : null}
      <div className="soc-composer__row">
        <label className="soc-sr-only" htmlFor={targetId}>
          {s.composerMetro}
        </label>
        <select
          id={targetId}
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
        {format !== 'video' ? (
          <button
            type="button"
            className="soc-btn soc-btn--text"
            aria-expanded={photoNote}
            onClick={() =>
              photoFileRef.current && photoFileRef.current.click()
            }
          >
            {s.composerPhoto}
          </button>
        ) : null}
        <input
          ref={photoFileRef}
          type="file"
          accept="image/*"
          className="soc-sr-only"
          aria-label={s.composerPhoto}
          onChange={attachPhoto}
        />
        <button
          type="button"
          className="soc-btn soc-btn--primary soc-composer__post"
          disabled={!canPost}
          onClick={submit}
        >
          {posting ? s.composerPosting : s.composerPost}
        </button>
      </div>
      {photoRef && format !== 'video' ? (
        <p className="soc-composer__note" role="status">
          {fill(s.photoAttached, { name: photoName })}
        </p>
      ) : null}
      {photoNote && format !== 'video' ? (
        <p className="soc-composer__note">{s.composerPhotoNote}</p>
      ) : null}
      {error ? (
        <p className="soc-composer__warn" role="alert">
          {error}
        </p>
      ) : null}
    </section>
  )
}
