# TW-1496 evidence report: the welfare escalation executes

Prepared by Twistor Holdings LLC.

## Source
Ticket TW-1496 (Phase 1 Social review finding X1, BLOCKER). The
review's probe: a silent alert plus a need-help answer wrote 1
welfare row, 0 reports, 0 evidence packets, 0 notifications, while
the response claimed `notify_trusted_contact: true` and
`evidence_packet_freeze_requested: true`. The design spec
(05-checkin-loop.md) promises the long press notifies the trusted
contact and the staff safety queue and freezes evidence.

## What the notify seam is, and its limits (the honest statement)
No enqueue mechanism existed for Social. The Flows engine is
org-scoped Trades workflow automation; services/messaging.py is
Trades channel chat; the Social schema had no outbox table, and
`rsn_trusted_contacts` stores only a channel HASH, so no stored
record can address a real send on its own. The smallest honest
seam, built here:

- `supabase/migration_social_v4.sql` (FILE ONLY, not applied —
  founder's word required, per standing rule) adds
  `rsn_notifications`: a queued intent carrying the member, the
  trusted-contact row, the channel hash, the event, and the case
  ref. RLS deny-all, same posture as v1–v3.
- `service.enqueue_notification` writes the row at escalation
  time with status `queued`. `service.mark_notification_sent` is
  the delivery layer's completion hook and the ONLY writer of
  `sent`. Until a Notify delivery worker exists, a welfare notice
  honestly sits at `queued`, and the API says so.
- The escalation response reports `notify_status` derived from
  that row: `sent`, `queued`, or `no_contact_on_file`. The old
  claim keys (`notify_trusted_contact`,
  `evidence_packet_freeze_requested`) are deleted, and a
  client-sent `help_action="trusted_contact_notified"` is
  sanitized to `none` at the write boundary: a notification
  outcome is a server fact, never a client claim.

## Task report
- Trusted contacts: `add_trusted_contact` / `list_trusted_contacts`
  in service.py, routes POST/GET `/social/me/trusted-contacts`.
  The raw channel crosses the wire once, at set time; only
  sha256 of the canonicalized channel is stored (email folds
  case, phone folds to digits with a leading 1 for 10-digit
  numbers), so the same channel written two ways is one contact.
- Case: `_open_welfare_case` inserts an rsn_reports row
  (reporter = the member, target = the event, category
  other_serious, description stamped `WELFARE ESCALATION
  (priority)`). rsn_reports has no priority column; priority is
  expressed as an immediately-open staff case, and staff-only
  visibility comes from stamping NO metro, which makes the desk's
  ambassador scoping fail closed (the codebase's own
  `_report_metro` rule). No column was invented on this ticket.
- Freeze: `_freeze_welfare_evidence` snapshots the member's
  welfare rows for the event into a hash-chained manifest
  (safety.evidence_item_hash, the desk's own chain) on an
  rsn_evidence_packets row with `legal_hold=True` — the hold is
  the freeze, since attach_evidence refuses a held packet.
- Triggers: need_help or silent_alert in respond_welfare_check,
  and the second unanswered prompt inside prompt_welfare_check
  (so the tick path fires it too, not only a later read). Every
  step is idempotent; repeat asks and console reads land on the
  same case, packet, and notification.
- Validation commands (all run fresh in this worktree):
  - RED, commit b40f02f: `pytest
    tests/test_social_welfare_escalation_tw1496.py -q` →
    9 failed, 2 errors (the v4 migration absent).
  - GREEN: `pytest tests/test_social_welfare_escalation_tw1496.py
    tests/test_social_checkin_loop.py tests/test_social_router.py
    -q` → 73 passed.
  - Full suite: `pytest tests/ -q` → 4 failed, 3420 passed,
    78 skipped; the 4 failures are the pre-existing TW-1469
    date-fixture set, identical on the sibling branch with no
    Social changes. Zero new failures.
  - `ruff check` and `ruff format --check` clean on every touched
    file.

## Guarantees table
| # | What is guaranteed | Test file or command | Type | Result | Evidence |
|---|---|---|---|---|---|
| 1 | Silent alert opens 1 staff-only welfare case, freezes 1 packet (legal hold, chained manifest), enqueues 1 notification to the contact on file; response says queued | test_social_welfare_escalation_tw1496.py::test_silent_alert_opens_case_freezes_packet_enqueues_notify | RED | PASS after fix | RED run 9F/2E; GREEN 73 passed across the three files |
| 2 | Need-help with no contact on file still opens the case and freezes the packet, enqueues nothing, and reports no_contact_on_file | same file::test_need_help_without_contact_reports_no_contact_on_file | RED | PASS after fix | as above |
| 3 | A client-claimed trusted_contact_notified is never stored; the stored help_action is sanitized and the status reflects reality | same file::test_client_claim_of_notification_is_never_stored | RED | PASS after fix | as above |
| 4 | Escalation is idempotent across repeat asks and console reads: 1 case, 1 packet, 1 notification | same file::test_escalation_is_idempotent | RED | PASS after fix | as above |
| 5 | The second unanswered prompt executes the escalation on the prompt path itself | same file::test_two_unanswered_prompts_execute_escalation | RED | PASS after fix | as above |
| 6 | `sent` is reachable only through mark_notification_sent | same file::test_sent_is_reachable_only_through_the_delivery_hook | RED | PASS after fix | as above |
| 7 | Trusted-contact add stores only the channel hash, dedupes by channel, lists without the hash, and requires voice | same file, TestTrustedContacts (3 tests) | RED | PASS after fix | as above |
| 8 | rsn_notifications is created idempotently with RLS deny-all | same file, TestNotifyMigrationContract (2 tests) | RED | PASS after fix | migration_social_v4.sql |
| 9 | Existing welfare behavior otherwise intact | tests/test_social_checkin_loop.py (52) + tests/test_social_router.py | unit | PASS | 73 passed combined run |

## Coverage and known gaps
- One existing test changed, disclosed: checkin-loop
  `test_silent_alert_requests_evidence_freeze` pinned the removed
  claim field; it now asserts the real packet under legal hold
  and is renamed `test_silent_alert_freezes_evidence`. One of my
  own RED assertions was also corrected during GREEN: staff-only
  routing is proven by the case's metro being None (the desk's
  fail-closed scoping rule), not by the category-derived queue
  label, which reads category alone.
- Gap: no router-level test drives the trusted-contact endpoints
  with a real db (the router contract test pins the routes'
  existence; service behavior is covered directly). The router
  harness stubs the db by design.
- Gap: migration_social_v4 is a file only. The escalation must
  not deploy live until the founder approves applying it
  (TW-1496 ticket carries this note).
- Gap: nothing sends yet. Delivery (resolving a channel hash to
  a reachable channel and calling mark_notification_sent) is the
  Notify layer's future wiring; until then every welfare notice
  sits honestly at `queued`.

## Plan-safety notes
None. Ladder receipt (TW-1387): rung 2 reuse — the desk case
table, the evidence packet machinery and its hash chain, and the
audit log are all existing machinery; the only new artifact is
the outbox table the codebase had no equivalent for.
