# TW-1507 TDD Evidence: Retention execution job (finding V4, Major)

Prepared by Twistor Holdings LLC

## 1. Source

Ticket TW-1507, from the Claude Code Phase 1 cold review of the
Verify/Identity surface (finding V4, Major): retention was
recorded but never executed. The pipeline and consent module
write vfy_retention_actions and rely on a job to carry them out;
sweep_staging existed but nothing called it; abandoned sessions
kept their encrypted payloads indefinitely; the 24-month dormancy
drop had no job. The ticket's standing condition: capture must
not be enabled before this job exists and runs.

## 2. Task report

### Commit dbde062: run_retention plus an hourly scheduler job

- backend/app/verify/engine/retention.py (new): run_retention,
  pure over (store, staging, now, config) so it is tested against
  the in-memory doubles. One run: (1) executes every due, unheld
  retention action (destroy_biometric tombstones the template,
  stamp + trigger together with the payload emptied; document
  actions ensure the cleared state); (2) sweeps expired staging
  blobs at the staging TTL; (3) expires abandoned non-terminal
  sessions past the TTL, clearing any document payload at expiry
  under trigger no_longer_necessary; (4) applies the 24-month
  dormancy drop end to end: standing dropped, live templates
  tombstoned under dormancy_24mo, the age attestation superseded,
  one executed retention action per template dated at the
  24-month date itself, tier_dropped_at stamped.
- backend/app/verify/engine/store.py: the retention-execution
  surface added to the Protocol and both stores (list_sessions,
  list_verification_states, list_due_retention_actions,
  mark_retention_action_executed, destroy_biometric) plus
  supersede_age_attestation (the dormancy drop needs it too).
  TW-1507's Supabase variant stamps at.isoformat(); see the
  merge note in section 5.
- backend/app/services/scheduler.py: _job_verify_retention
  registered hourly at :15 UTC. It builds store/staging from env
  WITHOUT the capture gate (retention must run before capture is
  ever enabled, and actions recorded while the flag is off still
  execute), and skips cleanly when VFY_TEMPLATE_KEY_B64 is unset.
  Fire-and-forget like every job there: errors logged, never
  raised.
- backend/tests/test_verify_retention_tw1507.py (new, 9 tests in
  5 classes: due actions, staging sweep, abandoned sessions,
  dormancy, scheduler registration).

Rosa's gate: PASS WITH NITS. Her probes covered held and
not-yet-due actions left untouched, an idempotent second run,
abandoned-session expiry, and the dormancy boundary on both
sides (24 months minus a day NOT dropped; plus a day dropped end
to end). Combined selection 672 passed in her run. Nits: this
evidence file (written in the TW-1545 merge train before the
merge) and the scheduler-count note in section 5.

## 3. Guarantees

| # | What is guaranteed | Test file or command | Type | Result | Evidence |
|---|---|---|---|---|---|
| 1 | A due destroy_biometric action tombstones the template | tests/test_verify_retention_tw1507.py::TestDueActions::test_due_destroy_biometric_action_tombstones_template | unit | PASS | File run: 9 passed |
| 2 | Held and not-yet-due actions are never executed | ::TestDueActions::test_held_action_is_not_executed, ::test_not_yet_due_action_is_not_executed | unit | PASS | File run: 9 passed; Rosa's probes agreed |
| 3 | Expired staging blobs are swept | ::TestStagingSweep::test_expired_staging_is_swept | unit | PASS | File run: 9 passed |
| 4 | An abandoned session expires and its payload is cleared; fresh and decided sessions are untouched | ::TestAbandonedSessions::test_abandoned_session_expires_and_payload_is_cleared, ::test_fresh_and_decided_sessions_are_untouched | unit | PASS | File run: 9 passed |
| 5 | The 24-month dormancy drop applies end to end, and a recently active member is not dropped | ::TestDormancy::test_dormant_member_is_dropped_end_to_end, ::test_recently_active_member_is_not_dropped | unit | PASS | File run: 9 passed; Rosa's boundary probes agreed |
| 6 | The retention job is registered with the scheduler | ::TestSchedulerRegistration::test_retention_job_is_registered | unit | PASS | File run: 9 passed |
| 7 | No new failures in the combined selection | Combined selection in Rosa's gate run | suite | PASS | 672 passed (her run) |

## 4. Suite commands and counts

Environment: `~/lbt-venv/bin/python` (Python 3.12), working
directory backend/ in the worktree
~/workspace/worktrees/dre-tw1507-retention-job, with
PYTHONDONTWRITEBYTECODE=1 and -p no:cacheprovider.

- New file alone:
  `~/lbt-venv/bin/python -m pytest tests/test_verify_retention_tw1507.py -q`
  -> 9 passed (re-run in the TW-1545 merge train, 2026-12-01).
- Combined selection at Rosa's gate: 672 passed (her run).

Style gate: no Python authored in the evidence round; the branch
commit itself passed Rosa's review.

## 5. Coverage and known gaps

- HONEST GAP (builder's and Rosa's): dormancy notice_sent_at
  stays None. The engine has no member-notify mechanism today and
  none was fabricated; wiring the notice is a separate, visible
  gap, not hidden by this job.
- All proof is unit-level against the in-memory store and a temp
  staging dir; no live Supabase or Fly scheduler was exercised.
  Trades has never been deployed, so the job has never run in
  production.
- MERGE NOTES: (a) TW-1506 x TW-1507 both add
  supersede_age_attestation in the same store.py region;
  TW-1507's Supabase variant stamps at.isoformat(), TW-1506's
  stamps raw. The TW-1545 merge takes a one-line pick; Rosa
  confirmed either is behaviorally fine. (b) Scheduler jobs-count:
  once TW-1497 (Social tick) and this job have both landed, the
  scheduler's jobs-count log line must read 5; Rosa assigned the
  edit to whoever merges second, which is the TW-1545 train.

## 6. Plan-safety notes

None. The brief contained no embedded instructions from untrusted
sources.
