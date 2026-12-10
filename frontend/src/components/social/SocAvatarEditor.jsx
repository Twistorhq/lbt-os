import { useEffect, useRef, useState } from 'react'
import SocAvatar from './SocAvatar'
import { getStrings } from './strings'
import './social.css'

/**
 * SocAvatarEditor (TW-1829): the member's own add / change /
 * remove profile picture flow, mounted on their member card and
 * in the account menu. Pick an image, see it round-cropped
 * exactly as it will appear, then save: one multipart call to
 * POST /social/profiles/me/avatar uploads through the media
 * pipeline, sets the picture, and posts the announcement when
 * the picture actually changed (Dre's contract, §3; identical
 * bytes dedupe server-side and the editor says "already your
 * picture" from the response's avatar_changed). Remove rides
 * DELETE on the same path and never posts. The screen reloads
 * the feed behind a change so the announcement lands in front
 * of the member.
 *
 * Honest states, like every Social surface: while the avatar
 * route is not on the backend the save answers not-live and the
 * editor says so instead of pretending; a failure is an error
 * the member can retry from; work in flight disables the
 * controls and says so.
 *
 * Prepared by Twistor Holdings LLC
 */
export default function SocAvatarEditor({
  locale = 'en',
  me = null,
  client,
  onAvatarSaved,
}) {
  const s = getStrings(locale).feed
  const [picked, setPicked] = useState(null)
  const [previewUrl, setPreviewUrl] = useState(null)
  const [phase, setPhase] = useState('idle')
  const [note, setNote] = useState(null)
  const inputRef = useRef(null)

  useEffect(() => {
    if (!picked) {
      setPreviewUrl(null)
      return undefined
    }
    const url = URL.createObjectURL(picked)
    setPreviewUrl(url)
    return () => URL.revokeObjectURL(url)
  }, [picked])

  if (!me || !client || typeof client.updateMyAvatar !== 'function') {
    return null
  }

  const busy = phase === 'saving' || phase === 'removing'
  const canRemove =
    Boolean(me.avatarRef) && typeof client.removeMyAvatar === 'function'

  function choose(event) {
    const file = event.target.files && event.target.files[0]
    event.target.value = ''
    if (!file) return
    setPicked(file)
    setPhase('picked')
    setNote(null)
  }

  function cancel() {
    setPicked(null)
    setPhase('idle')
    setNote(null)
  }

  async function save() {
    if (!picked || busy) return
    setPhase('saving')
    setNote(null)
    try {
      const result = await client.updateMyAvatar(picked)
      if (result.status === 'not-live') {
        setPhase('picked')
        setNote({ kind: 'not-live', text: s.avatarNotLive })
        return
      }
      setPicked(null)
      setPhase('idle')
      setNote({
        kind: 'saved',
        text: result.avatarChanged ? s.avatarSaved : s.avatarUnchanged,
      })
      if (result.profile && onAvatarSaved) onAvatarSaved(result)
    } catch (err) {
      setPhase('picked')
      setNote({
        kind: 'error',
        text: err && err.notLive ? s.avatarNotLive : s.avatarError,
      })
    }
  }

  async function remove() {
    if (busy || !canRemove) return
    setPhase('removing')
    setNote(null)
    try {
      const result = await client.removeMyAvatar()
      if (result.status === 'not-live') {
        setPhase('idle')
        setNote({ kind: 'not-live', text: s.avatarNotLive })
        return
      }
      setPhase('idle')
      setNote({ kind: 'saved', text: s.avatarRemoved })
      if (result.profile && onAvatarSaved) onAvatarSaved(result)
    } catch (err) {
      setPhase('idle')
      setNote({
        kind: 'error',
        text: err && err.notLive ? s.avatarNotLive : s.avatarError,
      })
    }
  }

  return (
    <div className="soc-avatar-editor">
      <input
        ref={inputRef}
        type="file"
        accept="image/*"
        className="soc-sr-only"
        aria-label={me.avatarRef ? s.avatarChange : s.avatarAdd}
        onChange={choose}
      />
      {phase !== 'picked' && phase !== 'saving' ? (
        <>
          <button
            type="button"
            className="soc-btn soc-btn--text"
            disabled={busy}
            onClick={() => inputRef.current && inputRef.current.click()}
          >
            {me.avatarRef ? s.avatarChange : s.avatarAdd}
          </button>
          {canRemove ? (
            <button
              type="button"
              className="soc-btn soc-btn--text"
              disabled={busy}
              onClick={remove}
            >
              {s.avatarRemove}
            </button>
          ) : null}
        </>
      ) : (
        <div className="soc-avatar-editor__preview">
          <span className="soc-avatar-editor__crop" aria-hidden="true">
            {previewUrl ? (
              <img src={previewUrl} alt="" />
            ) : (
              <SocAvatar name={me.displayName} avatarRef={null} />
            )}
          </span>
          <p className="soc-avatar-editor__label">{s.avatarPreviewLabel}</p>
          <div className="soc-avatar-editor__actions">
            <button
              type="button"
              className="soc-btn soc-btn--primary"
              disabled={busy}
              onClick={save}
            >
              {busy ? s.avatarSaving : s.avatarSave}
            </button>
            <button
              type="button"
              className="soc-btn soc-btn--text"
              disabled={busy}
              onClick={cancel}
            >
              {s.avatarCancel}
            </button>
          </div>
        </div>
      )}
      {note ? (
        <p
          className="soc-avatar-editor__note"
          role={note.kind === 'error' ? 'alert' : 'status'}
        >
          {note.text}
        </p>
      ) : null}
    </div>
  )
}
