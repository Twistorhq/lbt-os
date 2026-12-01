# TW-1498 Q4 TDD Evidence: a restriction releases the member's future RSVPs and notifies the hosts

Prepared by Twistor Holdings LLC

## 1. Source

Ticket TW-1498, Q4 half. The first half of finding X3 (a Safety
Desk restriction did not bind at location-reveal time) was built,
gated (Rosa PASS WITH NITS, Rex sign-off), and merged to main as
ddeb5e9 under TW-1545. The Q4 half (releasing the subject's future
RSVPs and notifying hosts when a restriction lands) stayed
founder-held until the founder's ruling of 2026-12-01 09:42 MST,
recorded on TW-1498: restricting a member ALSO releases their
future RSVPs and notifies the affected hosts. This branch builds
exactly that extension on top of the merged behavior, which is
unchanged.

## 2. Task report

Branch dre/tw-1498-q4-rsvp-release, off origin/main 86371ea,
worktree ~/workspace/worktrees/dre-tw1498-q4-rsvp-release.

- backend/app/social/service.py: new helper
  _release_rsvps_on_restriction, called from issue_sanction when
  (and only when) the issued level is 'restriction', after the
  sanction row and its 'sanction.issued' audit row are written.
  The helper walks the subject's rsn_rsvps rows in live statuses
  (going / waitlist / requested); for each whose event has not
  yet occurred (starts_at after now, the request_rsvp "already
  started" boundary; cancelled events skipped) it writes the
  terminal status 'released', audits 'rsvp.released'
  (actor = the issuing reviewer, target rsvp:<id>, detail
  carries sanction id, event id, prior status), and groups the
  event as affected. Per affected event it then enqueues ONE
  host notification and audits 'host.notify_enqueued'. A freed
  'going' seat promotes the waitlist via the existing
  _promote_waitlist, mirroring withdraw_rsvp.
- supabase/migration_social_v5.sql (FILE ONLY, NOT APPLIED):
  rsn_rsvps.status CHECK gains 'released'. 'declined' could not
  carry this meaning (it already means a member withdrawal or a
  host decline). The code must not deploy live before this file
  is applied on the founder's word, the same posture as v3 / v4.
- backend/tests/test_social_rsvp_release_tw1498q4.py (new,
  11 tests), RED first: 8 failed / 3 passed against the merged
  code (the 3 passes are the negative guards), 11/11 after the
  implementation.

Behavior decisions, stated plainly for the gate:
- Unrestriction does NOT resurrect. 'released' is terminal the
  way 'declined' already is: after an appeal overturns the
  sanction, the member context clears but the RSVP stays
  'released', and the terminal row blocks a fresh RSVP on that
  event (ConflictError), matching today's withdrawn-row
  semantics. Pinned by test.
- Only 'restriction' triggers the release. A strike changes no
  attendance; a suspension is time-boxed (72h cap), so RSVPs
  past its window stay the member's. Both pinned by test. If
  the founder wants suspension to release too, it is a one-line
  widening of the level check, deliberately not taken here.
- Host notification rides the TW-1496 outbox seam:
  enqueue_notification into rsn_notifications, kind
  'host_rsvp_released', case_ref = the sanction id, status
  'queued'. This layer never writes 'sent'; the TW-1515 Notify
  delivery worker drains the same table shape, so no TW-1515
  change is needed for these rows. A host is never notified
  about their own restriction (self-hosted RSVP rows still
  release; the notification is skipped).
- The pass is idempotent: a second restriction from a second
  case finds no live RSVPs, releases nothing, notifies nobody.
  Pinned by test.
- Out of scope, untouched: the subject's plus-one guests' rows
  and a couple partner's own row (they are those members' own
  RSVPs, not the restricted member's), and past-event records.

## 3. Guarantees

| # | What is guaranteed | Test file or command | Type | Result | Evidence |
|---|---|---|---|---|---|
| 1 | A future 'going' RSVP is released when a restriction takes effect | tests/test_social_rsvp_release_tw1498q4.py::test_future_going_rsvp_released_on_restriction | unit | PASS | File run: 11 passed |
| 2 | A future 'requested' RSVP (home event awaiting host decision) is released too | ::test_future_requested_rsvp_released_on_restriction | unit | PASS | Same run |
| 3 | An RSVP on an event that has already started is untouched, and its host is not notified | ::test_past_event_rsvp_untouched | unit | PASS | Same run |
| 4 | Every release and every enqueued host notification writes an rsn_audit_log row naming the issuing reviewer | ::test_release_and_notify_are_audited | unit | PASS | Same run |
| 5 | The host is notified exactly once per affected event (two events, one host = two notices; a second host gets their own), queued only, case_ref = the sanction | ::test_host_notified_once_per_affected_event | unit | PASS | Same run |
| 6 | A second restriction releases and notifies nothing (idempotent) | ::test_second_restriction_releases_and_notifies_nothing | unit | PASS | Same run |
| 7 | Lifting the restriction (appeal-overturn write shape) does not resurrect a released RSVP; the terminal row blocks re-RSVP | ::test_lifted_restriction_leaves_rsvps_released | unit | PASS | Same run |
| 8 | Other members' RSVPs on the same event are unaffected | ::test_other_members_rsvps_unaffected | unit | PASS | Same run |
| 9 | A strike does not release RSVPs or notify hosts | ::test_strike_does_not_release | unit | PASS | Same run |
| 10 | A suspension does not release RSVPs or notify hosts | ::test_suspension_does_not_release | unit | PASS | Same run |
| 11 | A freed 'going' seat promotes the waitlist, mirroring withdraw_rsvp | ::test_freed_seat_promotes_waitlist | unit | PASS | Same run |
| 12 | No new suite failures | Full backend suite, section 4 | suite | PASS | 3,549 passed / 0 failed = merged-main baseline 3,538/0 + the 11 new tests |

## 4. Suite runs (~/lbt-venv, this worktree)

- RED, before the implementation:
  pytest tests/test_social_rsvp_release_tw1498q4.py:
  8 failed, 3 passed.
- New file after the implementation: 11 passed.
- Social + events selection
  (pytest tests -k 'social or event'):
  719 passed, 8 skipped, 0 failed = merged-main 708/8 + 11 new.
- Full backend suite (pytest tests):
  3,549 passed, 78 skipped, 0 failed in 314.88s
  = merged-main baseline 3,538 passed / 0 failed + 11 new.
- Ruff check and format clean on both touched Python files.

## 5. Plan-safety notes

- Migrations: migration_social_v5.sql ships as a file only and
  is NOT applied; the merge must carry the standing note that it
  is applied before/with any deploy of this code.
- TW-1515 interaction: none required. This branch is separate
  from the TW-1515 worktree/branch; host notifications are
  enqueued through the TW-1496 rsn_notifications shape already
  on main, which is the table TW-1515's worker drains.
- NOT merged. Rosa gate next; merge only on the founder's word.
