# TW-1824 TDD Evidence: Follow-contract reconciliation (client moves to the backend /follows contract)

Prepared by Twistor Holdings LLC

## 1. Source

Ticket TW-1824, Sofia's post-merge live-path exercise (Dec 9,
2026, recorded on the ticket): with Dre's backend merged, the
follow buttons still landed on the client's typed NOT_LIVE state
against the real backend. The client called POST / DELETE
`/social/profiles/{id}/follow`; the merged backend serves
POST `/social/follows` with `{ user_id }` (201, `FollowCreate`)
and DELETE `/social/follows/{followee_id}`. The backend contract
is the established one; this round moves the client.

Second finding in the same exercise: GET `/social/profiles/local`
has no route yet (Dre adds it in parallel), so the request falls
into `/profiles/{user_id}` and fails UUID validation with 422.
The client mapped only 404 to NOT_LIVE, so the metro rail's
directory read surfaced as a hard error instead of an honest
state.

## 2. Task report

Branch `sofia/tw-1824-follow-contract` off main `ff53839`.
Files:

| File | Change |
|---|---|
| `frontend/src/lib/socialFeedClient.js` | `setFollow` rides the /follows contract (POST `{ user_id }`, DELETE by followee id), then re-reads the public profile whose `viewer_following` every surface renders; the follows 404-to-NOT_LIVE mapping is removed (on the live backend that 404 names an unavailable member, so failures throw to the surfaces' failure notes). `fetchLocalMembers` always resolves a typed result: 404 not-live, any other failure or off-contract payload error. Header and doc comments updated to post-merge truth. |
| `frontend/src/lib/__tests__/socialFeedClient.test.js` | New live-client contract tests against a recording stub HTTP client: exact call sequences for follow/unfollow, the 404-throws and 500-throws pins, a negative pin against the retired `/profiles/{id}/follow` shape, and the directory's ready / not-live / error (422, 500, network, off-contract) mapping. |

No component changes: every follow surface (card bylines,
SocPostCard; video byline, SocVideoScreen; people rail,
SocFeedScreen) already consumes `client.followMember` /
`client.unfollowMember` and renders both the typed results and a
thrown failure honestly.

## 3. Proof

- Contract tests: `socialFeedClient.test.js` 11/11 (9 at first
  commit, +2 in the Rosa fix round).
- SocFormats 12/12, SocFeed 13/13; full frontend suite 279/279 at
  first commit (baseline 270 + 9 new); vite build clean.
- Real-backend exercise (real social router + service over HTTP
  via FastAPI TestClient, test FakeDb, backend tree identical to
  main): follow via the new client shape POST /follows
  `{user_id}` -> 201, profile re-read `viewer_following=true`,
  `follower_count=1`; DELETE /follows/{id} -> 200,
  `viewer_following=false`. GET /profiles/local still 422 on this
  tree (route not yet landed) and now resolves to the client's
  typed error result; a 200 in the documented profile-list shape
  reads 'ready' in the stub tests with no further client change.
- Browser pass on the fixture preview (fixture client, named as
  fixture-level): rail follow/unfollow flips both ways, card
  byline toggle both ways, video byline toggle, zero JS page
  errors; the only failed requests were the fixture's deliberate
  example.invalid clip placeholders.

## 4. Gate

Rosa Delgado: PASS WITH NITS (no blockers), verified first-hand
(backend contract read in-tree, all three surfaces' failure
handling read in source, suites and build re-run). Fix round
closed her nits: stale "(proposed, TW-1824)" docstrings on the
profile read, repost, and media upload comments; test-isolation
pins (write-only 404, 500 follow, network-error directory); this
evidence file. Merge stays the founder's word.

Out of scope and untouched: the media upload response key
(`media_ref` vs `ref`) — Dre's alias round, recorded on TW-1824.
