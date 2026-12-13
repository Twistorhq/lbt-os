import { useCallback, useEffect, useRef, useState } from 'react'
import SocScreen from './SocScreen'
import { formatRelativeTime } from './SocPostCard'
import { fill, getStrings } from './strings'
import { feedEntryKey, isVideoRef } from '../../lib/socialFeed'
import { postShareUrl } from '../../lib/socialSurfaces'
import { liveFeedClient } from '../../lib/socialFeedClient'
import './social.css'

/**
 * SocVideoScreen (TW-1824): the local video surface — TikTok's
 * shape pointed at the member's own ecosystem. One video per
 * screen, full-height snap scrolling, an endless feed of clips
 * from the member's metro and the people they follow, with like /
 * comment / repost on the rail and a follow button on the byline.
 * Nothing here is a separate app: the clips are the same video
 * posts the card feed carries, wearing the format they were
 * posted in.
 *
 * Data rides the same client contract as the feed
 * (fetchVideoFeed: the feed filtered to video-format posts). The
 * visible clip plays (muted, inline); the rest pause. Playback is
 * an enhancement — a clip that cannot load still shows its card,
 * caption, and actions. The byline carries a follow button on the
 * same contract as the feed cards; author names resolve through
 * the profile read on first load, not only on retry.
 *
 * Prepared by Twistor Holdings LLC
 */
export default function SocVideoScreen({
  locale = 'en',
  client = liveFeedClient,
}) {
  const s = getStrings(locale).feed
  const [state, setState] = useState({ status: 'loading' })
  const [posts, setPosts] = useState([])
  const [me, setMe] = useState(null)
  const [profiles, setProfiles] = useState({})
  const [activeId, setActiveId] = useState(null)
  const [commentPostId, setCommentPostId] = useState(null)
  const [comments, setComments] = useState(null)
  const [commentsError, setCommentsError] = useState(false)
  const [draft, setDraft] = useState('')
  const [note, setNote] = useState(null)
  const scrollerRef = useRef(null)
  const videoRefs = useRef(new Map())

  const load = useCallback(async () => {
    setState({ status: 'loading' })
    try {
      const [feed, profile] = await Promise.all([
        client.fetchVideoFeed
          ? client.fetchVideoFeed()
          : (await client.fetchFeed()).filter((p) => p.format === 'video'),
        client.fetchMyProfile ? client.fetchMyProfile().catch(() => null) : null,
      ])
      setPosts(feed)
      setMe(profile)
      setState({ status: 'ready' })
      if (client.fetchProfile) {
        const ids = [...new Set(feed.map((p) => (p.repostOf || p).authorId))]
        const found = {}
        await Promise.all(
          ids.map(async (id) => {
            try {
              const res = await client.fetchProfile(id)
              if (res.status === 'ready' && res.profile) {
                found[id] = res.profile
              }
            } catch {
              // A failed profile read leaves the generic label.
            }
          }),
        )
        setProfiles(found)
      }
    } catch {
      setState({ status: 'error' })
    }
  }, [client])

  useEffect(() => {
    load()
  }, [load])

  // Snap-scroll playback: the slide on screen plays, the rest pause.
  // TW-1828 finish (TW-1827 follow-up): playback identity is the FEED
  // ENTRY, not the post. An original and its fan-out repost carry the
  // same post id, so refs, the observer, and the active slide key on
  // feedEntryKey; each entry plays, pauses, and reports on its own.
  useEffect(() => {
    const root = scrollerRef.current
    if (!root || typeof IntersectionObserver === 'undefined') return
    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          const id = entry.target.getAttribute('data-entry-key')
          const video = videoRefs.current.get(id)
          if (!video) continue
          if (entry.isIntersecting && entry.intersectionRatio >= 0.6) {
            setActiveId(id)
            video.play().catch(() => {})
          } else {
            video.pause()
          }
        }
      },
      { root, threshold: [0.6] },
    )
    root
      .querySelectorAll('[data-entry-key]')
      .forEach((el) => observer.observe(el))
    return () => observer.disconnect()
  }, [posts, state.status])

  function authorLabel(post) {
    const carried = post.repostOf || post
    if (me && carried.authorId === me.userId) {
      return me.displayName || s.authorYou
    }
    return (
      (profiles && profiles[carried.authorId]?.displayName) ||
      carried.authorName ||
      s.authorMember
    )
  }

  const [followBusy, setFollowBusy] = useState(false)

  async function toggleFollow(post) {
    const carried = post.repostOf || post
    if (followBusy || !client.followMember) return
    const profile = profiles[carried.authorId]
    const following = profile && profile.viewerFollowing === true
    setFollowBusy(true)
    try {
      const result = following
        ? await client.unfollowMember(carried.authorId)
        : await client.followMember(carried.authorId)
      if (result.status === 'not-live') {
        setNote(s.followNotLive)
      } else if (result.profile) {
        setProfiles((prev) => ({
          ...prev,
          [result.profile.userId]: result.profile,
        }))
      }
    } catch {
      setNote(s.actionFailed)
    } finally {
      setFollowBusy(false)
    }
  }

  async function toggleLike(post) {
    const kind = 'like'
    try {
      const updated = post.viewerReactions.includes(kind)
        ? await client.removeReaction(post.id, kind)
        : await client.addReaction(post.id, kind)
      setPosts((prev) => prev.map((p) => (p.id === updated.id ? updated : p)))
    } catch {
      setNote(s.actionFailed)
    }
  }

  async function repost(post) {
    if (!client.repostPost) return
    const carried = post.repostOf || post
    if (carried.viewerReposted && client.undoRepost) {
      // TW-1828: the pressed rail button undoes, same as the card.
      try {
        const root = await client.undoRepost(carried.id)
        setNote(s.repostUndone)
        setPosts((prev) =>
          prev.map((p) =>
            p.id === post.id && !post.repostOf
              ? { ...p, repostCount: root.repostCount, viewerReposted: false }
              : p,
          ),
        )
      } catch {
        setNote(s.actionFailed)
      }
      return
    }
    try {
      const result = await client.repostPost(carried.id)
      if (result.status === 'not-live') {
        setNote(s.repostNotLive)
      } else {
        setNote(s.repostDone)
        setPosts((prev) =>
          prev.map((p) =>
            p.id === post.id && !post.repostOf
              ? { ...p, repostCount: p.repostCount + 1, viewerReposted: true }
              : p,
          ),
        )
      }
    } catch {
      setNote(s.actionFailed)
    }
  }

  // Founder redesign (Dec 13 2026): share sits on the reels rail
  // beside like, comment and repost, same behavior as the card's
  // share (Web Share sheet, clipboard fallback), link keeps the base.
  async function share(post) {
    const carried = post.repostOf || post
    const url = postShareUrl(window.location.origin, post.id)
    try {
      if (navigator.share) {
        await navigator.share({ title: authorLabel(post), text: carried.body, url })
        setNote(null)
      } else if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(url)
        setNote(s.shared)
      } else {
        setNote(s.shareFailed)
      }
    } catch {
      // A dismissed share sheet is not an error worth surfacing.
    }
  }

  async function openComments(post) {
    if (commentPostId === post.id) {
      setCommentPostId(null)
      return
    }
    setCommentPostId(post.id)
    setComments(null)
    setCommentsError(false)
    try {
      setComments(await client.fetchComments(post.id))
    } catch {
      setCommentsError(true)
    }
  }

  async function submitComment(post) {
    const body = draft.trim()
    if (!body || body.length > 2000) return
    try {
      const comment = await client.createComment(post.id, body)
      setComments((prev) => [...(prev || []), comment])
      setDraft('')
      setPosts((prev) =>
        prev.map((p) =>
          p.id === post.id ? { ...p, commentCount: p.commentCount + 1 } : p,
        ),
      )
    } catch {
      setNote(s.commentPostError)
    }
  }

  const commentPost = posts.find((p) => p.id === commentPostId) || null

  return (
    <SocScreen title={s.videoTitle} scheme="venue" themed>
      <p className="soc-video__scope">{s.videoScope}</p>
      <p className="soc-video__scope">{s.scopeLocal}</p>
      <a className="soc-btn soc-btn--text" href="/social">
        {s.backToFeed}
      </a>

      {state.status === 'loading' ? (
        <p className="soc-body" role="status">
          {s.loading}
        </p>
      ) : null}

      {state.status === 'error' ? (
        <section aria-labelledby="soc-video-error-title">
          <h2 id="soc-video-error-title" className="soc-section-title">
            {s.errorTitle}
          </h2>
          <p className="soc-body">{s.errorBody}</p>
          <button type="button" className="soc-btn soc-btn--primary" onClick={load}>
            {s.retry}
          </button>
        </section>
      ) : null}

      {state.status === 'ready' && posts.length === 0 ? (
        <p className="soc-body">{s.videoEmpty}</p>
      ) : null}

      {state.status === 'ready' && posts.length > 0 ? (
        <div
          className="soc-video__scroller"
          ref={scrollerRef}
          data-testid="video-scroller"
        >
          {posts.map((post) => {
            const carried = post.repostOf || post
            const src = carried.mediaRefs.find(isVideoRef)
            const liked = post.viewerReactions.includes('like')
            const entryKey = feedEntryKey(post)
            return (
              <section
                key={entryKey}
                className="soc-video__slide"
                data-post-id={post.id}
                data-entry-key={entryKey}
                aria-label={authorLabel(post)}
              >
                {src ? (
                  <video
                    ref={(el) => {
                      if (el) videoRefs.current.set(entryKey, el)
                      else videoRefs.current.delete(entryKey)
                    }}
                    className="soc-video__player"
                    src={src}
                    loop
                    muted
                    playsInline
                    preload="metadata"
                  />
                ) : null}
                <div className="soc-video__rail">
                  <button
                    type="button"
                    className="soc-video__rail-btn"
                    data-reaction="like"
                    aria-pressed={liked}
                    onClick={() => toggleLike(post)}
                  >
                    {s.like}
                    {post.reactionCounts.like > 0
                      ? ` (${post.reactionCounts.like})`
                      : ''}
                  </button>
                  <button
                    type="button"
                    className="soc-video__rail-btn"
                    aria-expanded={commentPostId === post.id}
                    onClick={() => openComments(post)}
                  >
                    {s.comment}
                    {post.commentCount > 0 ? ` (${post.commentCount})` : ''}
                  </button>
                  <button
                    type="button"
                    className="soc-video__rail-btn"
                    data-action="repost"
                    aria-pressed={carried.viewerReposted}
                    onClick={() => repost(post)}
                  >
                    {s.repost}
                    {carried.repostCount > 0 ? ` (${carried.repostCount})` : ''}
                  </button>
                  <button
                    type="button"
                    className="soc-video__rail-btn"
                    data-action="share"
                    onClick={() => share(post)}
                  >
                    {s.share}
                  </button>
                </div>
                <div className="soc-video__caption">
                  <p className="soc-video__author">
                    {authorLabel(post)}
                    {!(me && carried.authorId === me.userId) &&
                    client.followMember ? (
                      <button
                        type="button"
                        className="soc-btn soc-btn--text soc-video__follow"
                        aria-pressed={
                          profiles[carried.authorId]?.viewerFollowing === true
                        }
                        disabled={followBusy}
                        onClick={() => toggleFollow(post)}
                      >
                        {profiles[carried.authorId]?.viewerFollowing === true
                          ? s.following
                          : s.follow}
                      </button>
                    ) : null}
                  </p>
                  {post.repostOf ? (
                    <p className="soc-video__chain">
                      {fill(s.repostedBy, {
                        name: post.repostedByName || s.authorMember,
                      })}
                    </p>
                  ) : null}
                  <p className="soc-video__body">{carried.body}</p>
                  <p className="soc-video__meta">
                    {formatRelativeTime(post.createdAt, s)} · {s.metroTag}
                  </p>
                </div>
              </section>
            )
          })}
        </div>
      ) : null}

      {note ? (
        <p className="soc-video__note" role="status">
          {note}
        </p>
      ) : null}
      <span className="soc-sr-only" data-testid="active-slide">
        {activeId || ''}
      </span>

      {commentPost ? (
        <section className="soc-video__comments" aria-label={s.comments}>
          <h2 className="soc-section-title">
            {s.comments} · {authorLabel(commentPost)}
          </h2>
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
            <label className="soc-sr-only" htmlFor="soc-video-comment">
              {s.commentPlaceholder}
            </label>
            <input
              id="soc-video-comment"
              className="soc-card__comment-input"
              type="text"
              placeholder={s.commentPlaceholder}
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') submitComment(commentPost)
              }}
            />
            <button
              type="button"
              className="soc-btn soc-btn--primary"
              disabled={draft.trim().length === 0 || draft.trim().length > 2000}
              onClick={() => submitComment(commentPost)}
            >
              {s.commentPost}
            </button>
          </div>
        </section>
      ) : null}
    </SocScreen>
  )
}
