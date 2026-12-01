# TW-1497 evidence report: schedule the Social session tick

Prepared by Twistor Holdings LLC.

## Source
Ticket TW-1497 (Phase 1 Social review finding X2): `sessions.run_tick`
was never scheduled; the app scheduler ran only the three Trades jobs,
so midpoint welfare prompts were never created and recurring series
instances were never materialized.

## Task report
- Behavior: `start_scheduler()` now registers a fourth job,
  `social_tick`, on a one-minute IntervalTrigger. The job body
  (`_job_social_tick`) calls `sessions.run_tick(get_db())`,
  fire-and-forget like every job in the module: errors are logged,
  never raised.
- Validation command: `~/lbt-venv/bin/python -m pytest
  tests/test_social_tick_schedule_tw1497.py -q`
  - RED (before the fix, commit 34a65af): 4 failed, 1 passed —
    `social_tick` not registered, `_job_social_tick` missing; the
    legacy-jobs test passed, proving the harness itself was sound.
  - GREEN (after): 5 passed. Registration, one-minute interval,
    legacy jobs intact, job body invokes run_tick with the app db,
    tick errors swallowed.
- Scope note, stated plainly: the tick CREATES welfare prompt
  records (and counts series instances due). Notify DELIVERY of
  those prompts is a separate wiring step and was deliberately not
  folded into this ticket.

## Guarantees table
| # | What is guaranteed | Test file or command | Type | Result | Evidence |
|---|---|---|---|---|---|
| 1 | Starting the app scheduler registers a `social_tick` job | tests/test_social_tick_schedule_tw1497.py::TestSocialTickRegistration | RED | PASS after fix (failed before) | RED run: 4 failed/1 passed; GREEN run: 5 passed |
| 2 | The tick interval is one minute | same file, test_social_tick_runs_every_minute | RED | PASS after fix | trigger.interval == timedelta(minutes=1) |
| 3 | The three legacy Trades jobs are still registered | same file, test_legacy_trades_jobs_still_registered | unit | PASS | weekly_sync, weekly_brief, monthly_audit all present |
| 4 | The job body calls sessions.run_tick with the app db and never raises on tick errors | same file, TestSocialTickJobBody | unit | PASS | monkeypatched run_tick/get_db |
| 5 | No regressions on the touched surface | full backend suite | CI | 4 failed / 3414 passed / 78 skipped | Failure set is exactly the pre-existing TW-1469 date-fixture set on pristine e31a923 (2x science_paywall, telemetry, missed_call); zero new failures |

## Coverage and known gaps
- `ruff check` clean on both touched files. `ruff format --check`:
  the new test file is format-clean; `app/services/scheduler.py`
  carries pre-existing format drift across the whole file at
  baseline (verified by running the check on the stashed tree) —
  that is the TW-1471 backlog, and this change adds no new drift
  (the one flagged hunk was rewritten to the formatter's form).
- Gap: no live-scheduler soak test (a real minute elapsing against
  a real db) — the registration and job-body contracts are pinned
  by unit tests; the tick's own behavior is covered by the existing
  sessions tests in test_social_checkin_loop.py (52 passed).

## Plan-safety notes
None. The brief contained no embedded instructions; the ladder
check (TW-1387) landed on rung 2: APScheduler registration is the
mechanism the module already uses for every other job.
