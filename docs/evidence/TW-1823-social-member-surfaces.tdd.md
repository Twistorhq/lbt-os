# TW-1823 / TW-1824 TDD Evidence: Social member surfaces (inbox, public profile, media, follows, repost fan-out)

Prepared by Twistor Holdings LLC

## 1. Source

Ticket TW-1823 (Sofia's feed audit, Dec 9, 2026): the Social
backend was strong on the core loop but missing four member-facing
endpoints — a member notifications inbox, a public profile read, a
media upload endpoint, and a repost/share endpoint. Ticket
TW-1824 (founder refinement, Dec 9, 2026): the repost must work
the TikTok way — fan-out to the reposter's followers — which
required a follow graph that did not exist anywhere in the backend
(verified by search: no table, no service code, no routes), so the
follow graph was built in the same round and named on TW-1824.

Contracts: Sofia's proposed shapes in
`frontend/src/lib/socialFeed.js` / `socialFeedClient.js` on
`sofia/tw-1823-social-feed` (notification `{id, kind, text,
post_id, created_at, read}`; the client calls
`POST /social/notifications/read-all`).

## 2. Task report

Branch `dre/tw-1823-social-feed-backend` off main `09e67b3`
(includes the Dec 9 TW-945 merges). Files:

| File | Change |
|---|---|
| `backend/app/social/service.py` | Inbox (`rsn_member_notifications`, writers hooked into comment/reaction/join/repost/follow via `_notify_member`), follow graph + block severs follows both ways, public profile read, repost create/undo + feed fan-out, media upload validation/storage, `ValidationError` |
| `backend/app/social/router.py` | Routes for all of the above; `ValidationError` → 400 mapping; async `POST /social/media` |
| `backend/app/social/models.py` | `FollowCreate`, `PublicProfileOut` |
| `supabase/migration_social_v7.sql` | FILE ONLY: `rsn_follows`, `rsn_member_notifications`, `rsn_media_uploads` (RLS deny-all), `rsn_posts.repost_of_id` + post_type CHECK widened for `'repost'`, `social-media` bucket. Deploy order v4 → v5 → v6 → v7 → code |
| `backend/tests/test_social_member_surfaces_tw1823.py` | 47 tests (45 build round + 2 Rosa fix round) |

Design points the tests pin:

- The inbox is a new table, never the TW-1496 welfare outbox
  (`rsn_notifications`); a migration-contract test asserts v7
  never alters `rsn_notifications`.
- `_notify_member` is the single writer: no self-notification,
  no notification across a block, actor never named in text.
- Public profile serves the public field list only; blocked
  pair, banned target, and missing profile all answer the
  restricted shell (404); the payload carries no settings,
  locale, or standing (asserted by key absence).
- A repost is a post row pointing at the ROOT original;
  fan-out happens at feed read, entry id stays the root's id,
  and every viewer re-passes `_can_view_post` on the root plus
  block and group-ban checks — fan-out never widens access
  (private-group and block-kills-edge tests assert the negative).
- Upload validation is the messaging posture (extension +
  declared type + magic signature) at social limits (images
  only, 10 MB); the minted ref round-trips into `PostCreate`.

RED/GREEN record for the build round: the new test file's first
full run failed 1 of 45 (an assertion that ignored the fixture's
own group-join notification — test bug, fixed by counting rows
before/after). The second run failed 7: five were the same
cross-FakeDb fixture mistake in the media tests (members seeded
in one in-memory DB, exercised against another — test bug), one
was seeding a banned member's profile through an API that rightly
refuses banned members (test now seeds the row directly), and one
was a genuine behavior clarification — a group-banned member's
repost answers NotFoundError, not ForbiddenError, because the
TW-945 enforcement already makes the group's content invisible to
them; the test now asserts the shell and that no repost row
lands. No service code changed in that round; in all seven
failures the service behavior was the correct one.

Rosa fix round (HOLD → fixes): finding 1 (storage failure was
mislabelled as a 400) — storage exceptions now raise the unmapped
`SocialError` base so they surface as 500s, with a test asserting
the raised error is not a `ValidationError`; finding 2 (orphaned
storage object) — a failed `rsn_media_uploads` insert now triggers
a best-effort storage `remove`, test-asserted; finding 3 —
`mark_notification_read` now carries the same skeleton refusal as
the other two inbox paths; finding 6 — `ruff format` applied to
the new test file and to the one new-code hunk in service.py (the
two remaining format hunks in service.py are pre-existing TW-945
code, left untouched).

## 3. Validation

Commands (venv `~/workspace/.venvs/lbt-os`, Python 3.12):

- New file: `pytest tests/test_social_member_surfaces_tw1823.py -q`
  — build round: 45 passed. After Rosa fix round: 47 passed.
- Social suite: `pytest tests/ -q -k social` — 657 passed before
  the fix round, 659 passed after.
- Full suite: `pytest tests/ -q` — 3681 passed, 13 failed,
  78 skipped. The 13 failures (12×
  `test_llm_provider_routing_tw1467.py`, 1×
  `test_map_overlay_router_tw1778.py`) reproduce identically on
  the untouched main checkout and are outside this diff's blast
  radius; Rosa independently confirmed the social totals.
- `ruff check` on all touched files: clean. `ruff format --check`:
  clean on router.py, models.py, and the new test file; service.py
  retains only the two pre-existing TW-945 format hunks.
- Rosa Delgado gate: HOLD at `617caf3` with two closers (this
  evidence report; the storage-error mapping) — both closed in
  the fix round; re-gate requested on the new tip.

Nothing merged. The founder's merge word and the migration apply
word (v7 joins the launch stack) are both still his.
