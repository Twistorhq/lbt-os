# Twistor Social wiring map (TW-1828)

Prepared by Twistor Holdings LLC · branch `claude/social-meat-build` · Dec 9, 2026

Every control a member can touch on a Social surface, what it calls,
which endpoint answers, and what state changes. Every row is marked
**WIRED** (endpoint or route named) or **REMOVED**. Routes are under
`/api/v1/social`. "Client" is `frontend/src/lib/socialFeedClient.js`.

How each row was checked is labeled at the end of the row:
**[run]** exercised by running it (backend tests, the router-level
journey, or the fixture-preview browser run described under
Evidence), **[read]** confirmed by reading the code only.

## Summary

| | Count |
|---|---|
| Controls audited | 74 |
| WIRED to a named endpoint or route | 73 |
| REMOVED | 1 (the inert search note) |
| Decorative, dead, or faked remaining | 0 |
| Surfaces that do not exist yet (named gaps, no control shipped) | 11 |

## Release gate: safety card copy (Rosa B2, founder ruling Dec 9, 2026)

**FLAGGED. Do not deploy to production with this copy yet.**

The safety card (`frontend/src/components/social/SocSafetyCard.jsx`,
copy in `frontend/src/components/social/strings.js`: `safetyCardBody`,
`safetyCardHowBody`, and the trusted-contact lines, English and
Spanish) says in the present tense that Social alerts your trusted
contact. Welfare-alert delivery is not provisioned in production
(TW-1750), so today an alert reaches no one.

Founder ruling: this copy ships only together with the TW-1750
provisioning. **No production deploy may carry this copy until TW-1750
provisioning is proven end to end with a real alert delivered.** The
card and its copy are left as they are on this branch, by ruling; the
flag lifts only when that proof is recorded.

## Fixes this audit found and made

| # | Finding | Fix |
|---|---|---|
| 1 | **Video posts could not work in production.** The composer's Video format uploads a clip, but `POST /media` accepted images only and the `social-media` bucket allowed image types only. The seeded demo hid this with a hard-coded clip URL. | Upload accepts mp4 / mov / webm (extension, declared type, container signature, 50 MB cap; images stay 10 MB). Bucket widening in `supabase/migration_social_v9.sql` (renumbered from v8 when TW-1829 took v8 on main), **file only, awaiting the founder's deploy word**. |
| 2 | Top-bar search was inert. | `GET /search` built and wired (see Search). |
| 3 | No way to report a post from the feed. | Card **More > Report** files `POST /reports`. |
| 4 | No way to block from the feed. | Card **More > Block** with a confirm, `POST /blocks`. |
| 5 | Safety card described contact management it could not do. | Trusted contacts listed and added in the card (`GET`/`POST /me/trusted-contacts`). |
| 6 | (Copy gated: see Release gate above.) Safety card copy overclaimed: said contacts hear "when you check in" and that alerts go to "your contacts". The backend alerts the **first** contact added, and only on a help request or two unanswered welfare checks. | Copy rewritten to match the code; adds "Social never calls emergency services for you; if you are in danger, call 911." |
| 7 | A failed group join failed silently. | Says "Joining did not go through." |
| 8 | A failed mark-all-read failed silently and kept the badge. | Says so. |
| 9 | No per-notification read. | Each unread row has **Mark read** (`POST /notifications/{id}/read`). |
| 10 | Repost showed a pressed state, but a second tap POSTed again and got a 409 "action failed". | Pressed Repost undoes (`DELETE /posts/{id}/repost`), card and video surface. |
| 11 | Share copied `/social?post=<id>`, but nothing read `?post=`, so the link landed on the plain feed. | The feed reads `?post=` through `GET /posts/{id}` and pins it under "Shared with you"; a post the viewer may not see says "not available to you". |
| 12 | The live client's `fetchMyProfile` returned only id and name, so the member card never showed metro or follow counts outside tests. | Carries metro and bio from `GET /profiles/me`, counts from `GET /profiles/{own id}`. |
| 13 | Ended listings stayed in Tonight and the rails forever. | `list_listings` drops listings that have ended (no end time: 6 hours after start). `GET /listings/{id}` still resolves them. |
| 14 | Search was hidden below 720px, so phones had none. | Search gets its own full-width row on phones. |

## Desktop shell and top bar (`SocShell.jsx`, `SocSearch.jsx`)

| Control | Calls | Endpoint / route | State change | Status |
|---|---|---|---|---|
| Wordmark | link | route `/social` | navigates home | WIRED [read] |
| Search field | `client.searchSocial(q)` after 250 ms, 2+ chars | `GET /search?q=` | dropdown: idle, loading, error, empty, results | WIRED [run] |
| Search result: person Follow / Following | `followMember` / `unfollowMember`, then profile re-read | `POST /follows`, `DELETE /follows/{id}`, `GET /profiles/{id}` | follow edge; rails and cards update | WIRED [run] |
| Search result: group Join | `joinGroup` | `POST /groups/{id}/join`, `GET /groups` | membership row; shows Joined or Requested | WIRED [run] |
| Search result: night | link | the listing's own source page from `GET /search` (never a raw API URL) | opens source in new tab | WIRED [run] |
| Search keys Up / Down / Enter / Escape | runs the active result's action | as the three rows above | active option, action | WIRED [run] |
| Nav: Feed | link | route `/social` | | WIRED [read] |
| Nav: Video | link | route `/social/video` | | WIRED [read] |
| Nav: Nights | anchor | `#soc-tonight` (Tonight row, fed by `GET /listings`) | scroll | WIRED [run] |
| Nav: Your groups | anchor | `#soc-groups` (fed by `GET /groups`) | scroll | WIRED [run] |
| Nav: Safety | anchor | `#soc-safety` (safety card) | scroll | WIRED [run] |
| Theme toggle (moon / sun) | `setTheme` | none needed: saved in local storage under `twistor.social.theme:<member id>` (ProfileIn has no settings field) | light / dark | WIRED [run] |
| Bell | toggles panel | panel state from `GET /notifications` | open / closed, badge = unread | WIRED [run] |
| Avatar | toggles account menu | | open / closed | WIRED [run] |
| Menu: Feed | link | route `/social` | | WIRED [read] |
| Menu: Local video | link | route `/social/video` | | WIRED [read] |
| Menu: Switch to dark / light mode | `setTheme` | local storage, as above | theme | WIRED [run] |
| Search "not live yet" note | | | | **REMOVED** (search is real) |

## Left rail (`SocFeedScreen.jsx`)

| Control | Calls | Endpoint / route | State change | Status |
|---|---|---|---|---|
| Shortcut: People in your metro | anchor | `#soc-people` (`GET /profiles/local`) | scroll | WIRED [run] |
| Shortcut: Your groups | anchor | `#soc-groups` | scroll | WIRED [run] |
| Shortcut: Local video | link | route `/social/video` | | WIRED [read] |
| Shortcut: Your safety net | anchor | `#soc-safety` | scroll | WIRED [run] |
| Group row: Join | `joinGroup` | `POST /groups/{id}/join`, `GET /groups` | Joined / Requested; failure says so | WIRED [run] |
| Your nights: listing title | link | source page from `GET /listings` | opens source | WIRED [run] |

## Center column

| Control | Calls | Endpoint / route | State change | Status |
|---|---|---|---|---|
| Tab: Video | link | route `/social/video` | | WIRED [read] |
| Composer format: Quick | local shape | posts through `POST /posts` | cap 280 | WIRED [run] |
| Composer format: Update | local shape | `POST /posts` | cap 4000 | WIRED [run] |
| Composer format: Video | local shape | `POST /media` then `POST /posts` | needs a clip | WIRED [run] |
| Composer text | body | `POST /posts` | count, too-long warning | WIRED [run] |
| Composer audience select | `group_id` | `POST /posts` | metro or a joined group | WIRED [run] |
| Add a photo | `uploadMedia` | `POST /media` (image) | attached ref | WIRED [run] |
| Add a video | `uploadMedia` | `POST /media` (video, TW-1828) | attached ref | WIRED [run] (service tests + journey; real upload needs v8 applied) |
| Post | `createPost` | `POST /posts` | card lands on top | WIRED [run] |
| Tonight card | link | source page from `GET /listings` | | WIRED [run] |
| Group filter chips (Metro + each joined group) | `fetchFeed({ groupId })` | `GET /feed?group_id=` | filtered feed | WIRED [run] |
| Error state: Try again | reload | `GET /feed`, `/profiles/me`, `/groups`, `/listings` | ready / error | WIRED [read] |
| Shared post (`/social?post=<id>`) | `fetchPost` | `GET /posts/{id}` | pinned card, or unavailable / error | WIRED [run] |

## Post card (`SocPostCard.jsx`)

| Control | Calls | Endpoint | State change | Status |
|---|---|---|---|---|
| Like | `addReaction` / `removeReaction` | `POST /posts/{id}/reactions`, `DELETE /posts/{id}/reactions/like` | count, pressed | WIRED [run] |
| Congrats | same | same, `congrats` | | WIRED [run] |
| Celebrate | same | same, `celebrate` | | WIRED [run] |
| Comment (open) | `fetchComments` | `GET /posts/{id}/comments` | loading / error / empty / list | WIRED [run] |
| Comment text + Reply | `createComment` | `POST /posts/{id}/comments` | comment appended; held tombstone respected | WIRED [run] |
| Repost | `repostPost`, pressed: `undoRepost` | `POST` / `DELETE /posts/{id}/repost` | fan-out to followers; count; undo | WIRED [run] |
| Share | Web Share or clipboard of `/social?post=<id>` | the link resolves through `GET /posts/{id}` | "Link copied" | WIRED [run] |
| Byline Follow / Following | `followMember` / `unfollowMember` | `POST` / `DELETE /follows` | feed reloads behind it | WIRED [run] |
| More | toggles safety pair | | | WIRED [run] |
| Report | opens form | | | WIRED [run] |
| Report: category select | payload | `POST /reports` `category` | | WIRED [run] |
| Report: what happened | payload | `POST /reports` `description` | Send disabled until filled | WIRED [run] |
| Report: Send report | `reportPost` | `POST /reports` (target_type post, subject the author) | sent / failed, never a fake success | WIRED [run] |
| Report: Cancel | closes form | | | WIRED [run] |
| Block | opens confirm | | | WIRED [run] |
| Block confirm | `blockMember` | `POST /blocks` | author leaves the feed and directory; follows severed server-side | WIRED [run] |
| Block: Cancel | closes confirm | | | WIRED [run] |

## Right rail

| Control | Calls | Endpoint | State change | Status |
|---|---|---|---|---|
| People: Follow / Following | `followMember` / `unfollowMember` | `POST` / `DELETE /follows`, `GET /profiles/{id}` | follow state, feed reload | WIRED [run] |
| Happening near you: venue link | link | source page from `GET /listings` | | WIRED [run] |
| Safety card: trusted contact list | `fetchTrustedContacts` | `GET /me/trusted-contacts` | loading / error / empty / listed | WIRED [run] |
| Add a trusted contact | opens form | | | WIRED [run] |
| Contact name / phone or email / relationship | payload | `POST /me/trusted-contacts` | Save disabled until name and channel | WIRED [run] |
| Save contact | `addTrustedContact` | `POST /me/trusted-contacts` then `GET` | saved / failed; channel never shown back | WIRED [run] |
| Cancel | closes form | | | WIRED [run] |
| How it works | disclosure | | shows the safety copy (gated, see Release gate) | WIRED [run]; copy FLAGGED until TW-1750 is proven |

## Notifications panel (`SocNotificationsPanel.jsx`)

| Control | Calls | Endpoint | State change | Status |
|---|---|---|---|---|
| Close notifications | closes panel | | | WIRED [run] |
| Mark all read | `markAllNotificationsRead` | `POST /notifications/read-all`, `GET /notifications` | badge clears; failure says so | WIRED [run] |
| Mark read (each unread row) | `markNotificationRead` | `POST /notifications/{id}/read`, `GET /notifications` | badge drops by one | WIRED [run] |

## Local video surface (`SocVideoScreen.jsx`, venue scheme)

| Control | Calls | Endpoint | State change | Status |
|---|---|---|---|---|
| Back to feed | link | route `/social` | | WIRED [run] |
| Like (rail) | reactions | `POST` / `DELETE /posts/{id}/reactions` | | WIRED [run] |
| Comment (rail) | `fetchComments` | `GET /posts/{id}/comments` | sheet opens | WIRED [read] |
| Comment text + Reply | `createComment` | `POST /posts/{id}/comments` | | WIRED [read] |
| Repost (rail) | repost / undo | `POST` / `DELETE /posts/{id}/repost` | | WIRED [read] |
| Follow on byline | follows | `POST` / `DELETE /follows` | | WIRED [read] |
| Try again | reload | `GET /feed` (video posts) | | WIRED [read] |

## Standing screen (`SocStandingScreen.jsx`)

| Control | Calls | Endpoint | State change | Status |
|---|---|---|---|---|
| Try again | reload | `GET /me/standing` | | WIRED [read]. The screen is **not mounted on any route** in `App.jsx`; see gaps. |

## Surfaces that do not exist yet (named gaps)

No control ships for these, so nothing here is decorative. Each has a
working backend route unless noted.

1. **Listing RSVP: no endpoint.** Listings (`evt_gold_listings`, the
   Denver events index) are read-only and link out to their source. The
   journey asserts `POST /listings/{id}/rsvps` answers 404.
2. **Member-hosted night page and RSVP UI.** `POST /events/{id}/rsvps`,
   withdraw, check-in, and reveal exist and are proven over HTTP; there
   is no event page in the app.
3. **Profile edit.** `PUT /profiles/me` exists; no edit screen. A new
   member cannot set a display name or home metro from the app.
4. **Group detail and group create.** `GET /groups/{id}`, `POST /groups`
   exist; the app only lists and joins.
5. **Safety Desk staff surface.** Every desk route exists and is proven
   over HTTP; no staff UI.
6. **Member appeal surface.** `POST /safety/appeals` exists; no UI.
7. **Unblock.** `DELETE /blocks/{id}` exists; no blocked-members list.
8. **Followers / following lists.** Routes exist; counts only in the UI.
9. **Welfare check-in during a night.** Routes exist; no in-app flow.
10. **Standing screen** is built but not routed in `App.jsx`.
11. **Messaging:** omitted on purpose (per the brief).

"Nearest first" for listings: the member listing payload deliberately
carries no coordinates (spec Section 10, recorded in `service.py`), so
the surfaces order soonest first. Ordering by distance needs a
coarse distance field from the server; that is a founder question,
not a client fix.

## Evidence

### Correction to commit 682fe34 and to the first report (fix round, Dec 9, 2026)

Commit 682fe34's message says the journey test runs "over the real
social router (FastAPI TestClient)". That overstates what ran. At that
point:

- **The journey's FastAPI TestClient harness had never run.** FastAPI is
  not installed in the authoring workspace and could not be installed.
  The 13 steps were run only through a separate router-level dispatcher
  (kept outside the repo) that **replaced** `make_transport` with its
  own code. That dispatcher called the real route functions with real
  pydantic validation, but it never built the FastAPI app. So it could
  not see the harness's own bug: in the real assembly every route
  answered **422** ("Field required" on a phantom `request` query
  parameter). "HTTP half: all 13 pass" was not true of the test as
  written.
- **The "30 pre-existing HTTP-only failures" figure was an artifact of
  that workspace.** They were the router tests failing against the
  import stubs used there in place of FastAPI and friends. The proof
  run in a real environment found no such failures: main 681 passed;
  this branch 715 passed and 2 failed, both in the journey file.

What this fix round did and ran:

- Found the 422 cause by reading the code. The module used
  `from __future__ import annotations`, so the harness dependency
  `claims(request: Request)` carried `"Request"` as a string, and
  FastAPI could not resolve it from module globals. The fix drops the
  future import, pins the annotation with an assert, and adds
  `test_harness_reaches_the_router_not_a_422`.
  **Not run over real FastAPI here**: still not installable in this
  workspace. Real totals must come from the next proof run.
- Merged current `main` (TW-1827, TW-1829) into the branch. This was a
  merge, not a rebase, because CLAUDE.md forbids rebasing pushed
  history and force-pushing. This branch's bucket migration is
  renumbered from v8 to **v9**, since TW-1829 took v8 on main first.
- Backend social suite in this workspace, still on import stubs:
  711 passed. The 30 stub-caused router failures remain, plus the 2
  journey-harness tests, which need real FastAPI. Read these numbers
  as a smoke check only, not as a total.
- Fixture-preview browser audit re-run after the token swaps: 4 of 4
  combinations, 0 purple controls out of 57 per view, 0 page errors.
  Sample data and React 19, so it checks the styling, not the live
  wiring.
- Not run here: frontend vitest suite, `vite build`, the browser
  journey against the demo (no node_modules, backend venv, or
  Playwright install).

Totals reported by the proof run (Zeke), not run by the author:
frontend vitest 314/314, `vite build` clean, search tests 33/33, dark
mode and buttons verified in a real browser in both themes at both
widths, and the video upload proven with a real mp4 post.

### Original evidence as first written (superseded where it conflicts with the correction above)

- Backend social suite with HTTP-layer import stubs (FastAPI, slowapi,
  supabase, and others are not installed here and could not be
  installed): **686 passed** (650 before this branch, +33 search /
  video / listings, +3 journey). The same 30 router tests fail before
  and after, all from the stub (`fastapi stub: HTTP layer unavailable`);
  the failure list was diffed and is identical. [run]
- Member journey, 13 of 13 steps, run through a router-level dispatcher
  that calls the real router functions with real pydantic validation
  (not FastAPI's own routing). The test file itself drives FastAPI
  TestClient and has **not** been run over real HTTP here. [run, with
  that limit]
- Fixture-preview browser run (esbuild bundle of `social-preview.jsx`,
  Chromium via Playwright), light and dark at 1360 and 390 wide: search,
  keyboard Enter, empty state, report, block, per-item read, trusted
  contact add, repost toggle, shared link, theme toggle and reload,
  video surface. 0 page errors, 0 purple controls out of 57 audited per
  view. This used React 19 from the workspace, not the repo's React 18,
  and fixture data, so it proves the components, not the live wiring. [run]
- Frontend vitest suite and `vite build`: **not run** (no node_modules,
  installs blocked). Lib tests (`socialDemoClient`, `socialFeedClient`,
  `socialTheme`) were run under a small vitest-compatible shim: 28 of 28
  pass. Component tests were written but not run. [partly run]
