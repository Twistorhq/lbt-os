import { useEffect, useState } from 'react'
import { getStrings } from './strings'
import './social.css'

/**
 * SocProfileEditPanel (TW-1828 finish): the member's own profile
 * fields, beside the TW-1829 picture editor (which owns the picture;
 * this panel never touches it).
 *
 * Fields, each with a real write path (PUT /social/profiles/me):
 * display name (1 to 80), bio (up to 500), home metro, and the
 * member's own attendance setting, which decides whether people who
 * follow them see them in "who's going" on a night. The PUT replaces
 * the whole profile row, so the client reads the current row first and
 * carries the picture, locale, and standing setting through unchanged.
 *
 * Home metro: launch is Denver metro only, so the choice is Denver; a
 * stored value outside that list is kept and shown, never silently
 * changed. States: loading, error, saving, saved, refused.
 *
 * Prepared by Twistor Holdings LLC
 */
export const LAUNCH_METROS = [{ value: 'denver', labelKey: 'metroDenver' }]
const NAME_MAX = 80
const BIO_MAX = 500

export default function SocProfileEditPanel({ locale = 'en', client, onClose, onSaved }) {
  const s = getStrings(locale).feed
  const [load, setLoad] = useState({ status: 'loading' })
  const [form, setForm] = useState(null)
  const [save, setSave] = useState({ status: 'idle' })

  useEffect(() => {
    let live = true
    client
      .fetchMyProfileSettings()
      .then((v) => {
        if (!live) return
        setForm(v)
        setLoad({ status: 'ready' })
      })
      .catch(() => {
        if (live) setLoad({ status: 'error' })
      })
    return () => {
      live = false
    }
  }, [client])

  const name = form ? form.displayName.trim() : ''
  const valid =
    form && name.length > 0 && name.length <= NAME_MAX && form.bio.length <= BIO_MAX

  async function submit() {
    if (!valid || save.status === 'saving') return
    setSave({ status: 'saving' })
    try {
      const me = await client.saveMyProfile({
        displayName: name,
        bio: form.bio.trim(),
        homeMetro: form.homeMetro,
        showAttendance: form.showAttendance,
      })
      setSave({ status: 'saved' })
      if (onSaved) onSaved(me)
    } catch (err) {
      const code = err && err.response && err.response.status
      setSave({ status: code === 403 ? 'refused' : 'error' })
    }
  }

  const metros = LAUNCH_METROS.map((m) => ({ value: m.value, label: s[m.labelKey] }))
  if (form && form.homeMetro && !metros.some((m) => m.value === form.homeMetro)) {
    metros.push({ value: form.homeMetro, label: form.homeMetro })
  }

  return (
    <section className="soc-notifs soc-profile-edit" aria-label={s.profileEditTitle}>
      <div className="soc-notifs__head">
        <h2 className="soc-section-title">{s.profileEditTitle}</h2>
        <button type="button" className="soc-btn soc-btn--secondary soc-btn--sm" onClick={onClose}>
          {s.panelClose}
        </button>
      </div>

      {load.status === 'loading' ? (
        <p className="soc-body" role="status">
          {s.profileEditLoading}
        </p>
      ) : null}
      {load.status === 'error' ? (
        <p className="soc-body" role="alert">
          {s.profileEditError}
        </p>
      ) : null}

      {load.status === 'ready' && form ? (
        <div className="soc-safety__form">
          <label className="soc-card__field" htmlFor="soc-profile-name">
            {s.profileName}
          </label>
          <input
            id="soc-profile-name"
            className="soc-card__comment-input"
            value={form.displayName}
            maxLength={NAME_MAX}
            onChange={(e) => setForm({ ...form, displayName: e.target.value })}
          />
          {name.length === 0 ? (
            <p className="soc-composer__warn" role="alert">
              {s.profileNameRequired}
            </p>
          ) : null}

          <label className="soc-card__field" htmlFor="soc-profile-bio">
            {s.profileBio}
          </label>
          <textarea
            id="soc-profile-bio"
            className="soc-composer__input"
            rows={3}
            maxLength={BIO_MAX}
            value={form.bio}
            onChange={(e) => setForm({ ...form, bio: e.target.value })}
          />
          <p className="soc-composer__count" aria-hidden="true">
            {form.bio.length}/{BIO_MAX}
          </p>

          <label className="soc-card__field" htmlFor="soc-profile-metro">
            {s.profileMetro}
          </label>
          <select
            id="soc-profile-metro"
            className="soc-composer__select"
            value={form.homeMetro || 'denver'}
            onChange={(e) => setForm({ ...form, homeMetro: e.target.value })}
          >
            {metros.map((m) => (
              <option key={m.value} value={m.value}>
                {m.label}
              </option>
            ))}
          </select>

          <label className="soc-attest" htmlFor="soc-profile-attendance">
            <input
              id="soc-profile-attendance"
              type="checkbox"
              checked={form.showAttendance}
              onChange={(e) => setForm({ ...form, showAttendance: e.target.checked })}
            />
            <span>{s.profileShowAttendance}</span>
          </label>

          <div className="soc-card__report-row">
            <button
              type="button"
              className="soc-btn soc-btn--primary soc-btn--sm"
              disabled={!valid || save.status === 'saving'}
              onClick={submit}
            >
              {save.status === 'saving' ? s.profileSaving : s.profileSave}
            </button>
          </div>
          {save.status === 'saved' ? (
            <p className="soc-card__share-note" role="status">
              {s.profileSaved}
            </p>
          ) : null}
          {save.status === 'refused' ? (
            <p className="soc-card__share-note" role="alert">
              {s.profileRefused}
            </p>
          ) : null}
          {save.status === 'error' ? (
            <p className="soc-card__share-note" role="alert">
              {s.actionFailed}
            </p>
          ) : null}
        </div>
      ) : null}
    </section>
  )
}
