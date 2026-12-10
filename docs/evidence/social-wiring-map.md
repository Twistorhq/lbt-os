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
| Controls audited | 99 (74 in PR #11, 25 added by the meat-finish build) |
| WIRED to a named endpoint or route | 98 |
| REMOVED | 1 (the inert search note) |
| Decorative, dead, or faked remaining | 0 |
| Member-journey gaps (a journey step with no member surface) | 0 |
| Surfaces still absent outside the member journey (named below) | 6 |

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


## Meat-finish build (claude/social-meat-finish)

Prepared by Twistor Holdings LLC. Built to the founder's card spec
(header, body, media, actions, footer) and the TW-1830 events
settlement: member events and listings are sibling kinds, never merged.

### New backend reads

| Route | What it serves | Rules that bind | Tests |
|---|---|---|---|
| `GET /social/nights` | Composite list. Every card has `kind`, `id`, `title`, `starts_at`, `ends_at`, `venue_label`, `city`. `member_event` cards add group, host, `going_count`, `friends_going` (up to 5 names) and `friends_going_count`, `viewer_rsvp_status`. `listing` cards add neighborhood, band, attribution, source URL, and **no** going, social-proof, or RSVP keys. Sorted by start; ended entries drop off. | `_can_view_event` for member events, `_listing_visible` (through `list_listings`) for listings, each **before** the merge. Who's going names a member only if the viewer follows them, their `show_attendance_default` is on, there is no block either way, and they are not banned. | `test_social_nights_tw1828.py` (24) [run, service level] |
| `GET /social/events/{id}` (extended) | The member-event detail now also carries `group_name`, `host_display_name`, `friends_going`, `friends_going_count`, and `has_ended`. | The same social layer, computed only after the existing visibility check. | same file [run, service level] |
| `GET /social/me/moderation` | The member's own sanctions and bans in the existing subject-safe projections. Each carries its appeal position (`eligible`, `pending`, `cooldown` with `next_eligible_at`, `limit_reached`, or `not_appealable`) and the member's own appeals, with status and dates only. | The same `_appeal_position` rule that `create_appeal` now enforces. Never the staff note, issuer, anchor, reporter, report text, assignee, decider, or outcome note. Readable by suspended and banned members. Audited. | `test_social_my_moderation_tw1828.py` (10) [run, service level]. The existing appeal and desk suites are unchanged (73) [run]. |

`GET /social/nights/{id}` from the parked draft was dropped: member-event
detail goes through `GET /social/events/{id}`, and listing detail
through `GET /social/listings/{listing_id}`.

### New and changed controls

| Surface | Control | Calls | Endpoint / route | State change | Status |
|---|---|---|---|---|---|
| Account menu | Edit profile | opens the panel, closes the menu | | | WIRED [run] |
| Account menu | Moderation and appeals | opens the panel, closes the menu | | | WIRED [run] |
| Profile panel | Display name (1 to 80, required) | payload | `PUT /profiles/me` | | WIRED [run] |
| Profile panel | Bio (up to 500) | payload | `PUT /profiles/me` | | WIRED [run] |
| Profile panel | Home metro (Denver at launch; an existing other value is kept) | payload | `PUT /profiles/me` | | WIRED [run] |
| Profile panel | Show my attendance to people who follow me | payload `show_attendance_default` | `PUT /profiles/me` | controls the "who's going" read | WIRED [run] |
| Profile panel | Save profile | `saveMyProfile`: reads the row, then PUTs it whole | `GET` then `PUT /profiles/me` | saved, refused (403), or error; picture, locale, and standing setting carried through | WIRED [run] |
| Profile panel | Close | closes the panel | | | WIRED [run] |
| Appeals panel | Close | closes the panel | | | WIRED [run] |
| Appeals panel | Try again | reload | `GET /me/moderation` | loading, error, empty, or list | WIRED [run] |
| Appeals panel | Appeal text | payload | `POST /safety/appeals` | Send disabled until filled | WIRED [run] |
| Appeals panel | Send appeal | `fileAppeal`, then re-read | `POST /safety/appeals`, `GET /me/moderation` | in; a refusal is never shown as sent | WIRED [run] |
| Nights section | Event card: I'm going | `rsvpEvent` | `POST /events/{id}/rsvps`, `GET /events/{id}` | footer shows the server's state | WIRED [run] |
| Nights section | Event card: Details | opens `?night=<id>` | `GET /events/{id}` | RSVP card | WIRED [run] |
| RSVP card | Back to your feed | clears the URL | route `/social` | | WIRED [run] |
| RSVP card | I'm going | `rsvpEvent` | `POST /events/{id}/rsvps`, `GET /events/{id}` | going, requested, or waitlist; refusals say why | WIRED [run] |
| RSVP card | Can't make it / Leave the waitlist | opens the confirm | | warns that no new RSVP is taken afterwards | WIRED [run] |
| RSVP card | Cancel my RSVP | `withdrawRsvp` | `POST /rsvps/{id}/withdraw`, `GET /events/{id}` | declined; I'm going is no longer offered | WIRED [run] |
| RSVP card | Keep it | closes the confirm | | | WIRED [run] |
| RSVP card | Try again (error state) | reload | `GET /events/{id}` | | WIRED [read] |
| Listing detail | Back to your feed | clears the URL | route `/social` | | WIRED [run] |
| Listing detail | See it on the source | link | the listing's own event page (`primary_source_url`), never an API URL | opens the source | WIRED [run] |
| Notifications | Row text (when it has a post) | `openNotification` | `GET /posts/{id}` (`?post=<id>`) | the post is pinned under "Shared with you" | WIRED [run] |
| Tonight strip | Card (changed; counted once, in the PR #11 table) | opens `?listing=<id>` instead of linking straight out | `GET /listings/{id}` | listing detail | WIRED [run] |

Video surface: no new controls. Playback refs, the observer, and the
active slide now key on the feed entry (`feedEntryKey`), so an original
and its fan-out repost play, pause, and report separately. Proven in
Chromium with the real `SocVideoScreen` and one post carrying two
entries [run]:

- **main:** with the first entry on screen, both videos stayed paused and the active marker showed only the bare post id;
- **this branch:** the visible entry plays, the other pauses, and the active marker shows each entry's own key.

The demo now seeds a video repost (Maya reposts Deshawn's clip), so
Tomás's local video feed holds both entries.

### Member-journey gap count: 0

| Earlier gap | Now |
|---|---|
| Member-hosted night page and RSVP UI | BUILT (event card, RSVP card) |
| Profile edit | BUILT (profile panel) |
| Member appeal surface | BUILT (appeals panel) |
| Listing RSVP | Not a gap: listings have no native RSVP by design (TW-1830). Every listing surface shows none, and the journey asserts the route answers 404. |
| Safety Desk staff surface | Out of scope by brief (staff tooling). It is a STAFF step in the journey; the HTTP suite runs the desk. |
| Messaging | Omitted on purpose. |

Still absent, and outside the member journey (no control ships for any
of them):

1. Group detail and group create.
2. Unblock (`DELETE /blocks/{id}` exists).
3. Followers and following lists.
4. Welfare check-in during a night, and check-in state on the RSVP card. The detail read carries no check-in state, and check-in needs an on-device location verdict.
5. Showing the exact location: the reveal route exists, but the RSVP card says only "Location not listed yet" and never claims a reveal.
6. The standing screen, which is still not routed.

### Questions for the founder

1. Card spec action bar: keep Like in the bar and move Congrats and Celebrate into a picker on Like? I have not changed the reactions yet.
2. Notification "actor avatar": the v7 inbox carries no actor identity by design. Add it, or keep the row without one?
3. Check-in state on the RSVP card: in this build or a later one?
4. After a member withdraws an RSVP, the backend refuses a new one (409). The UI warns before cancelling. Is that permanent-decline rule intended?
5. Home metro accepts any string server-side. Should the server validate against a metro list?
6. The appeal screen leaves out the staff `outcome_note`. Is any part of the decision text meant for the member?

### Evidence for this build

- **Backend social suite, with import stubs in place of FastAPI and friends (not installable here):** 748 passed. The only failures are the router tests that need real FastAPI. The 14-step HTTP journey passes only through the router-level dispatcher kept outside the repo. [run, with that limit]
- **Lib tests under a vitest-compatible shim:** `socialAvatarClient` 10, `socialDemoClient` 12, `socialFeedClient` 11, `socialTheme` 6; 39 of 39. The shim caught one real regression from merging main, now fixed: `fetchMyProfile` had drifted from main's pinned contract. [run]
- **Fixture-preview browser run (Chromium, sample data, React 19 from the workspace), light and dark at 1360 and 390 wide:** every new flow exercised, 0 page errors, 0 purple controls out of 61 per view. [run]
- **Not run here:** real vitest, including the new `SocNights`, `SocAccountPanels`, and `SocVideoEntries` component tests; `vite build`; the browser journey against the demo; the backend suite over real FastAPI.


### Card spec pass (founder's card system document)

The post card now follows the five-part form: header, body, media,
action bar, footer.

- **Header:** round avatar and name. The context line carries time, group or metro scope, and the chain line ("Priya Nair reposted"). Follow and the More menu sit at the right edge.
- **Body by format:** video posts put the clip first with the caption under it. A photo on a quick post renders small. An update longer than 600 characters collapses behind "See more".
- **Action bar:** Like, Comment, Repost, Share, in that order, with stroke icons and counts. On phones it shows icons and counts only; the words stay in each button's accessible name.
- **Footer line:** "From your metro and the people you follow" on video posts.

Other cards in this pass:

- **People card** (people rail and search results): avatar, name, bio, home metro, and follower count.
- **Notification row:** the avatar slot shows the notification's kind, never an actor, because the v7 inbox carries no actor identity by design. This is founder question 2, still open.

| Surface | Control | Calls | Endpoint | State change | Status |
|---|---|---|---|---|---|
| Post card | More reactions (beside Like) | toggles the picker | | shows Congrats and Celebrate | WIRED [run] |
| Post card | Congrats / Celebrate (now inside the picker; counted once, in the PR #11 table) | `addReaction` / `removeReaction` | `POST` / `DELETE /posts/{id}/reactions` | count, pressed | WIRED [run] |
| Post card | See more / See less (long updates) | expands the body | | full text | WIRED [run] |
| Post card | More (moved to the header's right edge; counted once) | toggles Report / Block | | | WIRED [run] |

Founder question 1 is resolved provisionally, pending the founder's
word: the bar is exactly Like, Comment, Repost, Share, with the two
existing reactions kept and wired behind "More reactions" rather than
deleted.

Fix found by the re-run: blocking a member left a night they host on
screen until a refresh. The server already hides it (`_can_view_event`
binds blocks with the host); the feed now re-reads the nights after a
block. `SocNights.test.jsx` pins this; the fixture-preview re-run
showed 0 leftover cards in all four combinations [run].
