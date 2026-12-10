import { useState } from 'react'
import SocAvatar from './SocAvatar'
import { fill, getStrings } from './strings'
import {
  PROFILE_PIC_ANNOUNCEMENT_BODY,
  isImageRef,
  isVideoRef,
} from '../../lib/socialFeed'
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

/** The media block of a post: videos playable inline, then photos. */
function PostMedia({ post }) {
  const videos = post.mediaRefs.filter(isVideoRef)
  const images = post.mediaRefs.filter(isImageRef)
  const attachments = post.mediaRefs.filter(
    (r) => !isImageRef(r) && !isVideoRef(r),
  )
  return (
    <>
      {videos.length > 0 ? (
        <div className="soc-card__media">
          {videos.map((ref) => (
            <video
              key={ref}
              src={ref}
              controls
              playsInline
              preload="metadata"
            />
          ))}
        </div>
      ) : null}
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
    </>
  )
}

/**
 * SocPostCard (TW-1823, integrated formats TW-1824): one feed post
 * as a card in the format it was written in — quick posts render
 * compact, updates full, video posts playable inline — with the
 * like / comment / share row every card carries.
 *
 * Like, congrats, and celebrate are wired to the real reactions
 * endpoints (POST/DELETE /social/posts/{id}/reactions). Comments
 * expand inline against the real comments endpoints. Share is the
 * client-side share-out (Web Share API, clipboard fallback).
 *
 * Repost (TW-1824) is the TikTok move, kept distinct from share:
 * it creates a new post carrying this one and pushes it onto the
 * timelines of everyone who follows the reposter. It rides the
 * proposed repost contract; while the endpoint is not live the
 * button says so instead of pretending. A repost card renders the
 * "reposted by" chain line and the original post embedded; its own
 * action row belongs to the repost entry, and its Repost button
 * targets the original.
 *
 * Author names resolve through the profiles map the screen passes
 * down (the TW-1824 public profile read). Until that read is live
 * the viewer's own posts carry their name and everyone else stays
 * generic, exactly as TW-1823 left it. The Follow button rides the
 * same contract: known state renders Follow / Following, and a
 * not-live answer surfaces as a note, never a fake toggle.
 *
 * Prepared by Twistor Holdings LLC
 */
export default function SocPostCard({
  locale = 'en',
  post,
  me = null,
  groupName = null,
  profiles = null,
  client,
  onPostUpdated,
  onReposted,
  onProfileUpdated,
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
  const [repostNote, setRepostNote] = useState(null)
  const [followNote, setFollowNote] = useState(false)
  const [followBusy, setFollowBusy] = useState(false)

  const isMine = Boolean(me && post.authorId === me.userId)
  const authorProfile = profiles ? profiles[post.authorId] : null
  const authorLabel = isMine
    ? me.displayName || s.authorYou
    : authorProfile?.displayName || post.authorName || s.authorMember
  const authorAvatarRef = isMine
    ? me.avatarRef
    : authorProfile?.avatarRef || null
  // TW-1829: the profile-picture announcement. The server creates
  // the post when a member saves a new picture; the card renders
  // it the Twitter way — the announcement line and the new
  // picture large — with the standard action row below.
  const isProfilePic = post.postType === 'profile_picture' && !post.repostOf
  // The picture is the announcement's image media ref (TW-1829
  // guarantees it); the author's current avatar is the same
  // picture in practice and covers a payload without media. A
  // non-image ref never renders as an img (Rosa nit, fix round).
  const profilePicRef =
    post.mediaRefs.find(isImageRef) || authorAvatarRef || null

  const carried = post.repostOf || post
  const carriedAuthorProfile = profiles ? profiles[carried.authorId] : null
  const carriedAuthorLabel =
    me && carried.authorId === me.userId
      ? me.displayName || s.authorYou
      : carriedAuthorProfile?.displayName ||
        carried.authorName ||
        s.authorMember
  const reposterLabel =
    me && post.repostedById === me.userId
      ? s.repostedByYou
      : fill(s.repostedBy, {
          name:
            post.repostedByName ||
            (profiles && post.repostedById
              ? profiles[post.repostedById]?.displayName
              : null) ||
            s.authorMember,
        })

  const following =
    authorProfile && authorProfile.viewerFollowing === true
  const showFollow =
    !isMine && client && typeof client.followMember === 'function'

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
        await navigator.share({ title: authorLabel, text: carried.body, url })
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

  async function repost() {
    if (busy || !client || typeof client.repostPost !== 'function') return
    setBusy(true)
    setRepostNote(null)
    setActionError(false)
    try {
      const result = await client.repostPost(carried.id)
      if (result.status === 'not-live') {
        setRepostNote(s.repostNotLive)
      } else if (result.post) {
        setRepostNote(s.repostDone)
        if (onReposted) onReposted(result.post, carried)
        if (onPostUpdated) {
          if (post.repostOf) {
            // Reposting from a repost card moves the ORIGINAL's
            // count, which this card renders through its embed.
            onPostUpdated({
              ...post,
              repostOf: {
                ...post.repostOf,
                repostCount: post.repostOf.repostCount + 1,
                viewerReposted: true,
              },
            })
          } else {
            onPostUpdated({
              ...post,
              repostCount: post.repostCount + 1,
              viewerReposted: true,
            })
          }
        }
      }
    } catch {
      setActionError(true)
    } finally {
      setBusy(false)
    }
  }

  async function toggleFollow() {
    if (followBusy || !client) return
    setFollowBusy(true)
    setFollowNote(false)
    try {
      const result = following
        ? await client.unfollowMember(post.authorId)
        : await client.followMember(post.authorId)
      if (result.status === 'not-live') {
        setFollowNote(true)
      } else if (result.profile && onProfileUpdated) {
        onProfileUpdated(result.profile)
      }
    } catch {
      setActionError(true)
    } finally {
      setFollowBusy(false)
    }
  }

  return (
    <article
      className={`soc-card soc-card--${post.format}`}
      data-post-id={post.id}
      data-format={post.format}
    >
      {post.repostOf || post.repostedById ? (
        <p className="soc-card__chain" data-testid="repost-chain">
          {reposterLabel}
        </p>
      ) : null}

      <header className="soc-card__head">
        <SocAvatar
          name={authorLabel}
          avatarRef={authorAvatarRef}
          className="soc-card__avatar"
        />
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
        {showFollow ? (
          <button
            type="button"
            className="soc-btn soc-btn--text soc-card__follow"
            aria-pressed={following}
            disabled={followBusy}
            onClick={toggleFollow}
          >
            {following ? s.following : s.follow}
          </button>
        ) : null}
      </header>
      {followNote ? (
        <p className="soc-card__share-note" role="status">
          {s.followNotLive}
        </p>
      ) : null}

      {post.repostOf ? (
        <div className="soc-card__embed" aria-label={s.originalPost}>
          <p className="soc-card__embed-author">{carriedAuthorLabel}</p>
          <p className="soc-card__body">{carried.body}</p>
          <PostMedia post={carried} />
        </div>
      ) : isProfilePic ? (
        <div className="soc-card__profile-pic">
          <p className="soc-card__profile-pic-line">
            {fill(s.profilePicUpdated, { name: authorLabel })}
          </p>
          {post.body && post.body !== PROFILE_PIC_ANNOUNCEMENT_BODY ? (
            <p className="soc-card__body">{post.body}</p>
          ) : null}
          {profilePicRef ? (
            <img
              className="soc-card__profile-pic-img"
              src={profilePicRef}
              alt=""
              loading="lazy"
            />
          ) : null}
        </div>
      ) : (
        <>
          <p className="soc-card__body">{post.body}</p>
          <PostMedia post={post} />
        </>
      )}

      <div className="soc-card__counts">
        <span>
          {s.like} {post.reactionCounts.like}
        </span>
        <span>
          {s.comments} {post.commentCount}
        </span>
        <span>
          {s.repost} {carried.repostCount}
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
        <button
          type="button"
          className="soc-card__action"
          data-action="repost"
          aria-pressed={carried.viewerReposted}
          disabled={busy}
          onClick={repost}
        >
          {s.repost}
          {carried.repostCount > 0 ? ` (${carried.repostCount})` : ''}
        </button>
        <button type="button" className="soc-card__action" onClick={share}>
          {s.share}
        </button>
      </div>
      {repostNote ? (
        <p className="soc-card__share-note" role="status">
          {repostNote}
        </p>
      ) : null}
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
                      : (profiles && profiles[c.authorId]?.displayName) ||
                        s.authorMember}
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
