# TW-1469 TDD Evidence: CI red on main from aged-out date fixtures

Prepared by Twistor Holdings LLC

## 1. Source

Ticket TW-1469, from the Claude Code Phase 1 cold review of Twistor
Trades (finding T4, Major): five tests fail on main because their
fixtures pin fixed October 2026 dates that have aged out of the
windows the services compute from `now`, plus one fixture that uses
the local date against a UTC-keyed service.

## 2. Task report

Only fixture time bases changed. No behavior under test was modified,
no assertion was touched, and no service code was edited.

| Test | Fixture | Was | Now |
|---|---|---|---|
| test_missed_call.py::MissedCallTests::test_missed_view_masks_numbers | call_log started_at | "2026-10-16T10:00:00Z" | now(UTC) - 1 day, ISO Z format |
| test_science_paywall.py::test_volume_multiplier_tiers and ::test_metered_toll_applies_volume_discount | _spend_db toll event occurred_at | "2026-10-18T00:00:00+00:00" | now(UTC) - 1 day |
| test_telemetry_service.py::test_ingest_marks_sampled_rows | _budget_row period_start | "2026-10-01" | first day of the current UTC month |
| test_flows_tick.py::MaybeAutoResumeTests::test_no_rollover_stays_paused | budget counter day | date.today() (local) | datetime.now(timezone.utc).date() |

Why each was red, verified against the service code before editing:

- The missed view serves `started_at >= now(UTC) - days` (default 7).
  A 2026-10-16 call is outside the window, so the view returned zero
  rows.
- The paywall volume curve sums toll events with
  `occurred_at >= now(UTC) - 30 days`. The 2026-10-18 event aged out,
  every tier read zero spend, and the multiplier stayed 1.0.
- Telemetry `get_or_create_budget` rolls a budget row whose
  period_start month differs from the current UTC month and resets
  `used` to 0. The October row rolled over, so the over-cap sampling
  the test exercises never triggered.
- The flows service keys budget counters by UTC day. A counter seeded
  with the local date is invisible to it anywhere the local date
  differs from the UTC date.

Sibling fixed dates in the same files were checked and deliberately
left alone because they are not now-dependent: the other three
started_at seeds in test_missed_call.py feed id-keyed lookups, the
released_at values in test_science_paywall.py only order version
rows, the remaining 2026-10 dates in test_telemetry_service.py are
self-consistent explicit arguments on both sides of the call, and the
2026-10-18 Sunday in test_flows_tick.py is a calendar fact.

Validation commands and outcomes (venv: Python 3.12.3, CI's install
set, requirements.txt + requirements-speedstd.txt + pytest):

- Baseline, the four files, sandbox TZ (UTC):
  4 failed, 57 passed. The flows failure does not reproduce under UTC.
- Baseline, flows file under TZ=America/Denver:
  test_no_rollover_stays_paused FAILED (1 failed, 7 passed). RED for
  the fifth test, reproduced.
- After the fix, the four files under UTC: 61 passed.
- After the fix, flows file under TZ=America/Denver: 8 passed.
- After the fix, full suite: 3435 passed, 11 failed, 78 skipped,
  8 subtests passed (141.77s).
- ruff check on the four edited files: all checks passed.

## 3. Guarantees

| # | What is guaranteed | Test file or command | Type | Result | Evidence |
|---|---|---|---|---|---|
| 1 | The five review-named tests pass | pytest on the four files (UTC) + flows under TZ=America/Denver | RED | FAIL before, PASS after (61 passed; 8 passed) | Runs above |
| 2 | No other test in the four files changed state | Same runs | unit | 61 passed, 0 failed | Runs above |
| 3 | Zero failures attributable to dates remain in the full suite | Full-suite run + failure list inspection | CI | 11 failures, all in test_durable_turns.py (10) and test_agent_runtime.py (1), none date-related | Full-suite log |
| 4 | The 11 remaining failures are pre-existing on unmodified main in this sandbox, not caused by this change | Same two files run on the pristine main checkout | unit | Identical 11 failures (TurnFenced lease errors) | Baseline log |

## 4. Coverage and known gaps

- The 11 pre-existing sandbox failures are a durable-turns lease
  fencing behavior ("lease no longer held by w1 (held by w1)") that
  reproduces on unmodified main in this sandbox and did not appear in
  the review's Mac baseline (3441 passed, 5 failed). They are not
  date failures and are outside this ticket; they are named here so
  the count is never misread as this branch's doing. One additional
  timing-sensitive failure appeared in a single baseline run and did
  not repeat.
- The review's Mac baseline total (3524 tests) matches this sandbox's
  total exactly (3435 + 11 + 78), so the two baselines are the same
  suite.
- ruff format --check flags test_missed_call.py and
  test_science_paywall.py wholesale, as it does 107 files on main
  (review finding T6, a separate ticket). The edited hunks follow each
  file's existing style; no whole-file reformat was folded into this
  ticket. CI runs ruff check only, and it is clean.

## 5. Plan-safety notes

None. Every finding was verified against the service code before any
fixture was touched, and two plausible extra fixes (the sibling fixed
dates) were rejected on evidence rather than applied on pattern-match.
