# TW-1827 — Social demo entry through the desktop shell: evidence

Prepared by Twistor Holdings LLC

## The finding first

On current main (ba79e07) the localhost demo entry already renders
the TW-1826 desktop shell: `social-demo.jsx` mounts `SocFeedScreen`,
and since TW-1826 that screen wraps itself in `SocScreen` (wide) +
`SocShell` — the same components the `/social` route mounts. The
founder did not see the shell because his checkout ran the
`dre/tw-1825-social-demo` branch, which was cut from main before
the shell merged; on main the wiring was already whole. Verified
empirically, not assumed: a Chromium pass against the demo entry
with the real demo backend up (merged `run-social-demo.sh`
launcher, this worktree) showed the top bar, the three columns in
order (left x=92, center x=388, right x=1040 at 1440px), the
member card populated from HTTP (Maya Torres), the people rail,
the Tonight attribution, and bell badge 4 — before any change on
this branch.

The demo chrome keeps the member switcher above the shell,
obvious and labeled as demo, per the brief's allowance. No shell
prop was needed and no shell was forked; the production route's
rendering is unchanged.

## What the same pass exposed, and this branch fixes

Probing the live shape (not the fixture shape) surfaced two
defects in how TW-1824's repost fan-out renders. Dre's fan-out
serves the root post annotated with `reposted_by_id`, so an
original and a repost of it share one feed under the same post
id (proven against the demo backend: post `186a6297…` arrives
twice in Maya Torres's feed, once plain, once with
`reposted_by_id` set).

1. **Duplicate React key.** `SocFeedScreen` keyed cards by
   `post.id`, so the two entries collided: React logged the
   duplicate-key warning (the probe's only page errors, at both
   widths) and the two cards shared component identity, so state
   could bleed between them. The same keying sat in
   `SocVideoScreen`'s slides.
2. **No chain line on fan-out entries.** `SocPostCard` rendered
   the "reposted by" chain only for the embed shape
   (`post.repostOf`), so a live fan-out entry rendered as a plain
   original with no repost attribution — the TW-1824 chain line
   existed only in the fixture shape. The reposter's profile was
   also never fetched for the label fallback.

## What shipped on the branch

`sofia/tw-1827-demo-shell` (off origin/main ba79e07):

- `lib/socialFeed.js` — `feedEntryKey(post)`: the entry identity.
  A fan-out entry (repostedById set, no repostOf embed) keys as
  `id::reposted::reposterId`; every other post keys by its id.
- `SocFeedScreen.jsx` — cards key on `feedEntryKey`;
  `handleReposted` dedupes by entry (the viewer's repost of a
  post already in the feed is a second entry, not a duplicate);
  `handlePostUpdated` lands a root update on every entry for
  that post while preserving each fan-out entry's chain
  annotation; `loadProfiles` also resolves reposters' profiles.
- `SocPostCard.jsx` — the chain line renders when the entry is a
  repost in either shape (`post.repostOf || post.repostedById`).
- `SocVideoScreen.jsx` — slides key on `feedEntryKey`.
- `SocFeed.test.jsx` — two TW-1827 cases against the live wire
  shape: an original plus its fan-out repost render as two
  entries with the chain on the repost only and zero duplicate-key
  console errors; `feedEntryKey` unit-pinned.

Named, not fixed here: `SocVideoScreen`'s playback ref map and
IntersectionObserver still key slides by post id, so two entries
for one video post share playback tracking. The video surface
renders both entries correctly with distinct keys; per-post
playback identity for fan-out duplicates is a follow-up call.

## Proof

- Social suites: SocFeed 15/15 (incl. the 2 new cases), SocFormats
  and SocShell green inside the full run.
- Full frontend suite: 297/297 (295 on main + 2 new). Vite build
  clean.

## Gate round: Rosa HOLD, fixed

Rosa's gate reproduced a third path through the same defect
class: `handlePostUpdated` preserved the chain annotation only
one way. `SocPostCard` builds update payloads by spreading the
card's own post, so an update issued FROM a fan-out card carried
that card's `repostedById` onto the plain original entry —
changing the original's entry key and recreating the duplicate.
Her repro: comment on the repost entry → both cards render the
chain line, 1 duplicate-key warning.

Fix: the annotation pin is now symmetric. Every non-embed entry
keeps its OWN `repostedById`/`repostedByName` through any update;
embed entries still take the payload whole (their repostOf embed
carries the repost path's count bumps). A third regression case
pins Rosa's exact path (comment from the fan-out card: both
entries survive, counts move on both, chain stays on exactly
one, zero key warnings) and was verified to FAIL against the
pre-fix `handlePostUpdated` and pass with the fix.

Re-proof after the fix round: full frontend suite 298/298,
vite build clean, Chromium demo pass still 17/17.
- Real-Chromium pass against the demo entry with the demo backend
  up (merged launcher, this worktree): **17/17**, at 1440px and
  390px. Desktop: top bar + wordmark, three columns in order,
  member card live (Maya Torres), people rail 3 rows from HTTP,
  Tonight attribution ("Demo data · Source: Denver demo events
  feed"), bell badge 4, 5 feed cards, the fan-out entry carrying
  "Priya Nair reposted", both shared-id entries rendered, member
  switch Maya Torres → Deshawn Carter, video view mounts, zero
  page errors. Mobile: stacks center-first, rails after, no
  horizontal overflow, zero page errors. Before the fix the same
  pass was 13/15 with the duplicate-key warning as the only
  errors and no chain line on the fan-out entry.
