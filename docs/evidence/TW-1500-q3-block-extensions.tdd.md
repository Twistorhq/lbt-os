# TW-1500 Q3 TDD Evidence: attendee blocks extend to RSVPs, check-ins, and reveals

Prepared by Twistor Holdings LLC

## 1. Source

Ticket TW-1500, founder ruling Dec 1, 2026 09:42 MST (tap, Q3):
attendee blocks extend beyond the social layer. When member A
blocks member B, the block also applies to (a) RSVPs, (b) check-ins,
and (c) location reveals involving both of them. The base block
writer (block_member / unblock_member over rsn_blocks) merged in
the TW-1545 train at 24202d0; this branch is the Q3 extension only.

Branch zeke/tw-1500-q3-block-extensions off main 86371ea, worktree
~/workspace/repos/lbt-os-zeke-tw1500q3. Ladder receipt (TW-1387):
rung 2, reuse. Seven of the ten guarantees below are enforced by
code that already existed on main (every surface consults
_blocked_between); the build adds the helper at the only two write
paths that could still surface a blocked pair, and pins the rest
with tests so the behavior cannot silently regress.

## 2. Task report

### Commit 1 (RED): tests only

backend/tests/test_social_blocks_q3_tw1500.py, 10 tests.
Command: `~/lbt-venv/bin/python -m pytest tests/test_social_blocks_q3_tw1500.py -q`
Result before the fix: 3 failed, 7 passed. The 3 failures are
exactly the unbuilt paths: the plus-one anchor crossing a block,
the couple paired write crossing a block, and the no-notification
test that depends on the anchor refusal. The 7 passes pin surfaces
already enforced through _blocked_between.

### Commit 2 (GREEN): two gates in request_rsvp + one comment

backend/app/social/service.py only:

- Plus-one anchor (request_rsvp): `_blocked_between(db, ctx.user_id,
  anchor["user_id"])` joins the existing anchor-validity condition,
  so an anchor across a block is refused with the same generic
  ConflictError as any other unusable anchor. The refusal is
  indistinguishable from a bad anchor: it does not reveal that a
  block caused it, and the member can still RSVP plainly.
- Couple RSVP (request_rsvp): after the partner eligibility gates
  and before any row exists, `_blocked_between(db, ctx.user_id,
  partner_id)` refuses the paired write with a reason-free
  ForbiddenError ("couple partner is not available for a paired
  RSVP"). Atomic like every couple gate: zero rows written. This
  gate also covers the rsn_rsvp_couple RPC path, because all
  validation runs before the RPC is attempted.
- The Blocks section comment no longer calls Q3 unbuilt; it records
  where each Q3 surface is enforced.

Semantics pinned in the tests and stated on the ticket:

- Existing RSVPs STAND when a block lands. Rows, statuses, and
  plus-one anchors are untouched; going_count still counts both
  members. A block never cancels: cancelling a member's RSVPs is
  the Safety Desk restriction path (TW-1498 Q4), not the block path.
- A plain RSVP to a third party's event the blocked member attends
  is ALLOWED. The ruling refuses new RSVPs only "in a way that
  surfaces them to each other, per the existing RSVP visibility
  rules", and no payload lists attendees, so a plain RSVP surfaces
  nothing. The two writes that do surface a pair (anchor, couple)
  are the ones refused.
- Neither party is notified, and no refusal names the block. The
  block and every block-caused refusal write no rsn_notifications
  row and no trust event. Reveals and encounter confirms answer
  with their surfaces' generic NotFoundError.
- Unblocking restores every surface going forward (proven for
  RSVP-to-host, anchor, couple, encounter confirm, and reveal).
  Nothing was removed by the block, so nothing needs resurrecting.
- Considered and unchanged, deliberately: host operations on
  pre-existing rows (decide_rsvp on a requested RSVP, the door
  host-confirm) are the host's roster tools, not attendee-to-
  attendee surfaces; the Q3 ruling governs the pair's surfaces,
  and the rows they act on predate the block and stand per the
  first point above.

## 3. Guarantees table

| # | What is guaranteed | Test file or command | Type | Result | Evidence |
|---|---|---|---|---|---|
| 1 | New RSVP to an event hosted by the blocked pair member is refused in both directions; unblock restores | test_social_blocks_q3_tw1500.py::TestRsvpSurfacing::test_rsvp_to_blocked_pairs_own_event_refused_both_directions | unit | PASS | Q3 file run: 10 passed |
| 2 | Plus-one anchor across a block is refused (generic ConflictError), no row written, both directions; unblock restores anchoring | ::test_plus_one_anchor_across_block_refused | RED | PASS (failed before, passes after) | RED run: DID NOT RAISE ConflictError; GREEN run: 10 passed |
| 3 | Plain RSVP to a shared third-party event still succeeds across a block (surfaces nothing) | ::test_plain_rsvp_to_shared_event_still_allowed | unit | PASS | Q3 file run |
| 4 | Couple RSVP across a block between the partners is refused atomically (zero rows); unblock restores the paired write | ::test_couple_rsvp_across_block_refused_atomically | RED | PASS (failed before, passes after) | RED run: DID NOT RAISE ForbiddenError; GREEN run: 10 passed |
| 5 | Existing RSVPs (incl. an anchored plus-one) stand untouched when a block lands | ::test_existing_rsvps_stand_when_block_lands | unit | PASS | Q3 file run |
| 6 | Encounter confirms are refused in both directions across a block; unblock restores | ::TestCheckinInvisibility::test_encounter_confirm_refused_both_directions | unit | PASS | Q3 file run |
| 7 | A "did not meet them" probe across a block writes no no-show trust event against the blocked member | ::test_no_show_probe_across_block_writes_nothing | unit | PASS | Q3 file run |
| 8 | Location reveal is refused in both directions across a block and writes no evidence row; unblock restores | ::TestRevealRefusal::test_reveal_refused_both_directions_no_evidence_row | unit | PASS | Q3 file run |
| 9 | Third parties are unaffected: anchoring to the blocked member's RSVP and revealing the host's event still work for a non-party | ::TestThirdPartiesAndPrivacy::test_third_party_surfaces_unaffected_by_pair_block | unit | PASS | Q3 file run |
| 10 | The block and a block-caused refusal write no notification row and no trust event for either party | ::test_block_and_refusals_write_no_notification | RED | PASS (failed before, passes after) | RED run: DID NOT RAISE ConflictError; GREEN run: 10 passed |
| 11 | No regression in the base block suite | tests/test_social_blocks_tw1500.py with the Q3 file: 20 passed | unit | PASS | Combined run after the fix |
| 12 | No regression in the social+events selection | `pytest tests/ -k "social or event"`: 718 passed, 8 skipped, 0 failed | integration | PASS | Selection run after the fix |
| 13 | Ruff clean on both touched files | `ruff check` + `ruff format --check` on app/social/service.py and the Q3 test file | CI | PASS | "All checks passed!", "2 files already formatted" |

## 4. Coverage and known gaps

Full backend suite on this branch:
`~/lbt-venv/bin/python -m pytest tests/ -q` gave 3,547 passed,
1 failed, 78 skipped in 307.81s. Baseline (merged main, per the
TW-1545 record): 3,538 passed, 0 failed. 3,538 + 10 new = 3,548;
the one failure is tests/test_durable_turns.py::
test_attempts_counter_counts_every_handler_run, a lease-timing
assertion in app/durable_turns that this diff cannot reach (the
diff touches only app/social/service.py). Verified flaky, not
caused: repeated file-level runs of test_durable_turns.py
intermittently fail on BOTH this branch (pass, 1 fail, 2 fail)
and pristine main (pass, pass, 1 fail), and the single test
passes in isolation on both. Failure set vs base is therefore
unchanged apart from the pre-existing flake, which is named here
rather than hidden; it is not this ticket's to fix.

Known gaps, stated: no router-level test for the two new refusals
(the service seams are the house test level for this wave, matching
the base TW-1500 file); the FakeDb has no rsn_rsvp_couple RPC, so
the couple gate is proven on the service-insert path (the gate sits
before the RPC call, so the RPC path inherits it by construction).

## 5. Plan-safety notes

The brief was Marcus's dispatch on TW-1500 carrying the founder's
tap ruling; nothing in it asked for destructive, credential, or
off-record handling. No untrusted plan content was encountered.
Pre-review self-scan of the diff: no secrets, no PII, no embedded
instructions, no new network, subprocess, or file behavior; the
diff is two _blocked_between consultations and comments.
