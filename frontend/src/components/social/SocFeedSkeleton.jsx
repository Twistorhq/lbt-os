import SocAvatar from './SocAvatar'
import './social-surfaces.css'

/**
 * SocFeedSkeleton (founder redesign, Dec 13 2026): the feed's shape
 * while it loads, so the column does not jump when posts land. The
 * loading line stays as the accessible status (screen readers hear
 * it, tests can find it); the bars are decoration and aria-hidden.
 *
 * SocPendingPost: a post the member just sent, shown at once while
 * the server answers. It carries no like, comment, share or repost
 * controls, because there is no post id to act on yet; the real post
 * replaces it the moment createPost resolves, and it is removed if
 * the post fails (the composer then shows its own error).
 *
 * Prepared by Twistor Holdings LLC
 */
export default function SocFeedSkeleton({ label, cards = 3 }) {
  return (
    <div className="soc-skel" data-testid="feed-skeleton">
      <p className="soc-sr-only" role="status">
        {label}
      </p>
      {Array.from({ length: cards }, (_, i) => (
        <div key={i} className="soc-skel__card" aria-hidden="true">
          <div className="soc-skel__line soc-skel__line--head" />
          <div className="soc-skel__line" />
          <div className="soc-skel__line soc-skel__line--short" />
        </div>
      ))}
    </div>
  )
}

export function SocPendingPost({ post, me, label }) {
  return (
    <article
      className="soc-card soc-pending"
      aria-busy="true"
      data-testid="pending-post"
      data-pending-id={post.pendingId}
    >
      <div className="soc-card__head">
        <SocAvatar name={me ? me.displayName : ''} avatarRef={me ? me.avatarRef : null} />
        <p className="soc-card__author">{me && me.displayName ? me.displayName : ''}</p>
      </div>
      <p className="soc-card__body">{post.body}</p>
      <p className="soc-pending__state" role="status">
        {label}
      </p>
    </article>
  )
}
