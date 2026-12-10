import './social.css'

/** The initials mark: up to two initials from a display name. */
export function initialsOf(name) {
  if (!name) return 'S'
  return name
    .split(/\s+/)
    .slice(0, 2)
    .map((w) => w[0])
    .join('')
    .toUpperCase()
}

/**
 * SocAvatar (TW-1829): the one avatar every Social surface
 * renders — card bylines, the member card, the top bar, the
 * people rail. A member with a profile picture gets the picture,
 * round as it appears everywhere on the platform; a member
 * without one gets the initials mark that was always the pattern.
 * The picture ref rides the profile contract (avatar_ref on the
 * public profile read, /profiles/me, and the local directory), so
 * the moment a member saves a picture it shows up on every
 * surface that renders them, with no surface keeping its own
 * stale copy.
 *
 * Prepared by Twistor Holdings LLC
 */
export default function SocAvatar({ name = '', avatarRef = null, className = '' }) {
  const classes = className ? `soc-avatar ${className}` : 'soc-avatar'
  if (typeof avatarRef === 'string' && avatarRef.length > 0) {
    return (
      <span className={classes} aria-hidden="true">
        <img className="soc-avatar__img" src={avatarRef} alt="" loading="lazy" />
      </span>
    )
  }
  return (
    <span className={classes} aria-hidden="true">
      {initialsOf(name || null)}
    </span>
  )
}
