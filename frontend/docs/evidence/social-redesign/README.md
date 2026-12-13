# Social redesign evidence (reels-first swipe home, desktop surface tabs)

Prepared by Twistor Holdings LLC

Date: December 13, 2026. Stack: `review/social-surface-foundation` ->
`review/social-feed-surface-lens` -> `review/social-reels-swipe-home`,
based on `claude/social-meat-finish` at 3c7faa4.

## What this proves, and what it does not

All of the browser evidence below is **fixture-client proof**. It
mounts the real `SocHome`, `SocFeedScreen` and `SocVideoScreen`
against the repo's fixture backend (`createFixtureFeedClient`) in
Chrome. It is **not** live-API proof and **not** a proof of the live
member flow. No backend, Clerk sign-in or network was involved.
Fixture video URLs do not resolve offline, so the reels slides are
black frames with their real captions and rail.

The sandbox could not install packages, so it had no vitest, no Vite
and no node_modules. The harness bundles the repo's own source with the
esbuild that was already installed, aliases `axios` to a stub that
always fails (the fixture client never calls it) and defines
`import.meta.env`. The scripts are in `harness/`. Their absolute paths
are this sandbox's.

## Screenshots (390x844 and 1440x900, light and dark)

| File | What it shows |
|---|---|
| `ev-mobile-reels-{dark,light}.png` | Mobile home: full-bleed reels, tab row, local chip, like / comment / repost / share rail |
| `ev-mobile-quick-*.png` | Quick surface: composer starts on Quick, quick-format cards only |
| `ev-mobile-posts-*.png` | Posts surface: text and picture cards, no video |
| `ev-mobile-nights-*.png` | Nights surface: Tonight and nights with your people, no composer |
| `ev-desktop-everything-*.png` | Desktop three-column shell with the surface tab row |
| `ev-desktop-nights-*.png` | Desktop Nights tab |

Reels stays dark in the light theme by design: the video surface is
the venue scheme, which tokens.css keeps dark in both themes.

## Member-flow journey (`harness/journey.py`), run in Chrome

There are 17 checks per theme. All 34 passed (17 dark, 17 light):

- the home opens on Reels, and the local chip reads "Local · Denver"
- tapping Quick moves the track to panel 1
- Quick keeps its scroll position (420 -> 420) after a trip to Nights
- a horizontal swipe to panel 2 activates Posts, and the URL becomes `?s=posts`
- the Posts and Quick lenses each render cards (3 and 3 on the fixture)
- only the active panel is interactive; the others are `inert`
- ArrowRight on the tab row moves to Nights
- a new Quick post lands at the top of Quick
- Posts refreshes after that write (fetchFeed 1 -> 2)
- the reels rail reads "Like (12) | Comment | Repost | Share"
- link sweep: 40 links, 0 unresolved
- 0 page errors

## Desktop (`harness/desk.py`, `harness/anchors.py`), run in Chrome

- The tabs set `?s=quick`, `?s=posts` and `?s=nights`. Everything clears the param.
- Card counts are quick 3, posts 3, nights 0 (no composer) and everything 5.
- Link sweep: 14 links, 0 unresolved, on every tab.
- The shell's Nights link (`#soc-tonight`), clicked while on Posts, widens the column to Everything, and Tonight scrolls into view.
- Mobile, Posts panel: `#soc-groups`, `#soc-people` and `#soc-safety` resolve inside Posts. `#soc-tonight` moves to Nights. All targets end up in view.

## Speed: reads on first paint (`harness/count.py`), run in Chrome

The four surfaces are mounted on a phone. Calls are counted at the client:

| Build | Reads on first paint |
|---|---|
| Without the read cache (identity stand-in) | 40 |
| With `withReadCache` (this stack) | 11 |

This is measured on the fixture client in a browser. It counts calls,
not milliseconds. Network latency on the live API is **unmeasured**.

## Unit tests

- `lib/__tests__/socialSurfaces.test.js`, 21 cases. RUN under a vitest stand-in on Node 22: 21 passed.
- `lib/__tests__/socialReadCache.test.js`, 8 cases. RUN the same way: 8 passed.
- `components/social/__tests__/SocFeedSurfaces.test.jsx` (9 cases) and `SocHome.test.jsx` (15 cases) are written but NOT RUN here, because they need Testing Library and jsdom. See the CI proof run noted in the PR for their result.

## Merge checks (`git merge-tree`, run)

The top of the stack merges with no conflicts against each of #11
(`claude/social-meat-build`), #12, #16, #18 and `main`. A scratch
branch merged #12, #16, #18 and this stack in sequence with 0
conflicts, and the harness built it.
