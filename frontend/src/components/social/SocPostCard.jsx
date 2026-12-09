import { useState } from 'react'
import { fill, getStrings } from './strings'
import { isImageRef } from '../../lib/socialFeed'
import './social.css'

/** Relative timestamp in the catalog's compact units. */
export function formatRelativeTime(iso, s, now = Date.now()) {
  if (!iso) return ''
  const then = Date.parse(iso)
  if (Number.isNaN(then)) return ''
  const seconds = Math.max(0, Math.floor((now - then) / 1000))
  if (seconds < 60) return s.justNow
  const minutes = Math.floor(seconds / 60)
  if (minutes < 60) return fill(s.minutesAgo, { count: minutes })
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return fill(s.hoursAgo, { count: hours })
  return fill(s.daysAgo, { count: Math.floor(hours / 24) })
}

const REACTION_LABELS = { like: 'like', congrats: 'congrats', celebrate: 'celebrate' }

/**
 * SocPostCard (TW-1823): one feed post as a card — author line, body,
 * photo refs, and the like / comment / share action row.
 *
 * Like, congrats, and celebrate are wired to the real reactions
 * endpoints (POST/DELETE /social/posts/{id}/reactions). Comments
 * expand inline against the real comments endpoints. Share is the
 * client-side share-out (Web Share API, clipboard fallback): there
 * is no repost endpoint yet, and the card does not pretend otherwise
 * (backend gap named on TW-1823).
 *
 * Author names: the feed payload carries author_id only (backend
 * gap, TW-1823). The viewer's own posts are labeled with their name
 * via the profile the screen passes down; everyone else is labeled
 * generically until a public profile read exists.
 *
 * Prepared by Twistor Holdings LLC
 */
export default function SocPostCard({
  locale = 'en',
  post,
  me = null,
  groupName = null,
  client,
  onPostUpdated,
}) {
  const s = getStrings(locale).feed
  const [commentsOpen, setCommentsOpen] = useState(false)
  const [comments, setComments] = useState(null)
  const [commentsError, setCommentsError] = useState(false)
  const [commentPostError, setCommentPostError] = useState(false)
  const [draft, setDraft] = useState('')
  const [shareNote, setShareNote] = useState(null)
  const [actionError, setActionError] = useState(false)
  const [busy, setBusy] = useState(false)

  const isMine = me && post.authorId === me.userId
  const authorLabel = isMine ? me.displayName || s.authorYou : s.authorMember
  const images = post.mediaRefs.filter(isImageRef)
  const attachments = post.mediaRefs.filter((r) => !isImageRef(r))

  async function toggleReaction(kind) {
    if (busy || !client) return
    setBusy(true)
    setActionError(false)
    try {
      const updated = post.viewerReactions.includes(kind)
        ? await client.removeReaction(post.id, kind)
        : await client.addReaction(post.id, kind)
      if (onPostUpdated) onPostUpdated(updated)
    } catch {
      setActionError(true)
    } finally {
      setBusy(false)
    }
  }

  async function toggleComments() {
    const next = !commentsOpen
    setCommentsOpen(next)
    if (next && comments === null && client) {
      setCommentsError(false)
      try {
        setComments(await client.fetchComments(post.id))
      } catch {
        setCommentsError(true)
      }
    }
  }

  async function submitComment() {
    const body = draft.trim()
    if (!body || body.length > 2000 || !client) return
    setCommentPostError(false)
    try {
      const comment = await client.createComment(post.id, body)
      setComments((prev) => [...(prev || []), comment])
      setDraft('')
      if (onPostUpdated) {
        onPostUpdated({ ...post, commentCount: post.commentCount + 1 })
      }
    } catch {
      setCommentPostError(true)
    }
  }

  async function share() {
    const url = `${window.location.origin}/social?post=${encodeURIComponent(post.id)}`
    try {
      if (navigator.share) {
        await navigator.share({ title: authorLabel, text: post.body, url })
        setShareNote(null)
      } else if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(url)
        setShareNote(s.shared)
      } else {
        setShareNote(s.shareFailed)
      }
    } catch {
      // A dismissed share sheet is not an error worth surfacing.
      setShareNote(null)
    }
  }

  return (
    <article className="soc-card" data-post-id={post.id}>
      <header className="soc-card__head">
        <div className="soc-card__avatar" aria-hidden="true">
          {(authorLabel || '?').trim().charAt(0).toUpperCase()}
        </div>
        <div className="soc-card__who">
          <p className="soc-card__author">{authorLabel}</p>
          <p className="soc-card__meta">
            {formatRelativeTime(post.createdAt, s)}
            {' · '}
            {groupName || s.metroTag}
            {post.postType === 'celebration' ? ` · ${s.celebrationPost}` : null}
            {post.postType === 'event_recap' ? ` · ${s.recapPost}` : null}
          </p>
        </div>
      </header>

      <p className="soc-card__body">{post.body}</p>

      {images.length > 0 ? (
        <div className="soc-card__media">
          {images.map((ref) => (
            <img key={ref} src={ref} alt="" loading="lazy" />
          ))}
        </div>
      ) : null}
      {attachments.length > 0 ? (
        <ul className="soc-card__attachments">
          {attachments.map((ref) => (
            <li key={ref} className="soc-chip">
              {ref}
            </li>
          ))}
        </ul>
      ) : null}

      <div className="soc-card__counts">
        <span>
          {s.like} {post.reactionCounts.like}
        </span>
        <span>
          {s.comments} {post.commentCount}
        </span>
      </div>

      <div className="soc-card__actions" role="group" aria-label={post.id}>
        {Object.keys(REACTION_LABELS).map((kind) => {
          const active = post.viewerReactions.includes(kind)
          return (
            <button
              key={kind}
              type="button"
              className="soc-card__action"
              aria-pressed={active}
              data-reaction={kind}
              disabled={busy}
              onClick={() => toggleReaction(kind)}
            >
              {s[REACTION_LABELS[kind]]}
              {post.reactionCounts[kind] > 0 ? ` (${post.reactionCounts[kind]})` : ''}
            </button>
          )
        })}
        <button
          type="button"
          className="soc-card__action"
          aria-expanded={commentsOpen}
          onClick={toggleComments}
        >
          {s.comment}
          {post.commentCount > 0 ? ` (${post.commentCount})` : ''}
        </button>
        <button type="button" className="soc-card__action" onClick={share}>
          {s.share}
        </button>
      </div>
      {shareNote ? (
        <p className="soc-card__share-note" role="status">
          {shareNote}
        </p>
      ) : null}
      {actionError ? (
        <p className="soc-card__share-note" role="alert">
          {s.actionFailed}
        </p>
      ) : null}

      {commentsOpen ? (
        <section className="soc-card__comments" aria-label={s.comments}>
          {comments === null && !commentsError ? (
            <p className="soc-body">{s.commentsLoading}</p>
          ) : null}
          {commentsError ? <p className="soc-body">{s.commentsError}</p> : null}
          {comments && comments.length === 0 ? (
            <p className="soc-body">{s.noComments}</p>
          ) : null}
          {comments
            ? comments.map((c) => (
                <div key={c.id} className="soc-comment">
                  <p className="soc-comment__author">
                    {me && c.authorId === me.userId
                      ? me.displayName || s.authorYou
                      : s.authorMember}
                    {' · '}
                    {formatRelativeTime(c.createdAt, s)}
                  </p>
                  {c.body === null ? (
                    <p className="soc-comment__held">{s.commentHeld}</p>
                  ) : (
                    <p className="soc-comment__body">{c.body}</p>
                  )}
                </div>
              ))
            : null}
          <div className="soc-card__comment-form">
            <label className="soc-sr-only" htmlFor={`soc-comment-${post.id}`}>
              {s.commentPlaceholder}
            </label>
            <input
              id={`soc-comment-${post.id}`}
              className="soc-card__comment-input"
              type="text"
              placeholder={s.commentPlaceholder}
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') submitComment()
              }}
            />
            <button
              type="button"
              className="soc-btn soc-btn--primary"
              disabled={draft.trim().length === 0 || draft.trim().length > 2000}
              onClick={submitComment}
            >
              {s.commentPost}
            </button>
          </div>
          {draft.trim().length > 2000 ? (
            <p className="soc-card__share-note" role="alert">
              {s.commentTooLong}
            </p>
          ) : null}
          {commentPostError ? (
            <p className="soc-card__share-note" role="alert">
              {s.commentPostError}
            </p>
          ) : null}
        </section>
      ) : null}
    </article>
  )
}
