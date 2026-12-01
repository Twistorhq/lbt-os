# TW-1475 TDD Evidence: Trades SMS wired behind Twilio configuration

Prepared by Twistor Holdings LLC

## 1. Source

Ticket TW-1475, from the Trades Phase 1 review of lbt-os: the Trades
SMS path depended on Twilio, a metered paid path, with no founder
ruling on record. The ticket posed the decision: a founder exception
for Twilio, or route SMS via the FOSS alternative (Fonoster).

Founder ruling, Dec 1, 2026: the Twilio exception is APPROVED for
Trades SMS. This is a named spend-gate/FOSS exception scoped to
Trades texting. Fonoster was the alternative; the founder chose
Twilio. The wiring was built config-gated behind that ruling:
credentials only as deploy-time secrets, the path inert until
configured, honest failure when unset. No account creation, no
number purchase, and no real sends happened in this ticket; Twilio
account creation and number provisioning ride the founder's TW-704
launch steps.

Rosa's gate on this branch (at 07bb842) was PASS WITH NITS, merge
recommended on the founder's word. Nit 2 is this report: the ticket
comment carried the complete test evidence, but no docs/evidence
file was committed. This closing commit adds the report only; the
code Rosa reviewed does not change. Nit 1 (a docstring overclaim) is
recorded in section 5.

## 2. Task report

### Commit 07bb842: Trades SMS sender module over the Notify pipe

- backend/app/services/trades_sms.py (new, +125): the Trades SMS
  sender module. It rides the codebase's Notify provider pattern
  (app/notify/legacy.py pinned twilio_sms adapter, the same pipe the
  missed-call migration shim uses). API: twilio_sms_configured() and
  send_sms(db, org_id, *, to, body, workflow='trades_sms') ->
  TradesSmsResult(status, message_id, provider_message_id,
  provider_used, error). It never raises for config or provider
  failure.
- Config gate: credentials come only from deploy-time env secrets
  via app.config.settings: TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN,
  TWILIO_FROM_NUMBER, all three required. Nothing is read from the
  DB and no credential is logged or defaulted anywhere in the diff.
- Unconfigured behavior: send_sms returns STATUS_NOT_CONFIGURED with
  error 'twilio-not-configured' (the same sentinel call_service
  uses) before any Twilio client is constructed and before any DB
  touch. No ledger row is written, so nothing pretends a send, and
  unrelated flows proceed.
- Configured behavior: per-message delivery status is recorded in
  the Notify ledger (ntf_messages status/provider_used, ntf_attempts
  trail). Errors are scrubbed of the destination number per TW-552:
  the provider returns raw exception text, but routing stores only
  the sanitized error in ntf_attempts and builds the returned
  failure result from that sanitized text, so raw provider text can
  only reach logs scrubbed. trades_sms itself logs only the masked
  number.
- backend/app/notify/service.py (+5): the returned record now also
  carries provider_message_id, added after the row is persisted;
  in-memory only, no schema change, additive for every other
  caller, so callers receive the full receipt including the Twilio
  SID.
- Weekly-brief reroute: backend/app/services/scheduler.py now
  routes the weekly-brief SMS through trades_sms
  (workflow='weekly_brief'); _job_weekly_brief passes db/org_id
  through. The scheduler's private direct-Twilio helper is DELETED,
  so that path can no longer send a Trades text unrecorded.
- TW-1470 migration: tests/test_scheduler_sms_log_masking_tw1470.py
  moved its three masked-logging assertions to the helper's new home
  in trades_sms. Assertions unchanged; status assertions added; the
  failure fake now echoes the destination number like real Twilio
  errors do, so the scrub is actually exercised.

Tests added in this commit, all in
backend/tests/test_trades_sms_tw1475.py (6 tests, mocked Twilio
client):

- test_not_configured_is_an_honest_result_not_a_fake_send
- test_partial_config_is_not_configured
- test_configured_send_uses_twilio_and_records_sent
- test_provider_failure_records_failed_and_never_raises
- test_weekly_brief_sms_routes_through_trades_sms
- test_scheduler_no_longer_sends_twilio_directly

## 3. Guarantees

| # | What is guaranteed | Test file or command | Type | Result | Evidence |
|---|---|---|---|---|---|
| 1 | Unconfigured (no Twilio secrets): honest not_configured result, no Twilio client constructed, zero ledger rows, no raise | tests/test_trades_sms_tw1475.py::test_not_configured_is_an_honest_result_not_a_fake_send | unit | PASS | New file 6/6 on builder's and Rosa's runs |
| 2 | Partial config (some but not all three secrets) is also not_configured | tests/test_trades_sms_tw1475.py::test_partial_config_is_not_configured | unit | PASS | Same run |
| 3 | Configured send: the client receives the configured credentials and the exact to/from_/body; the ntf_messages row is sent with workflow trades_sms and a recipient hash; the ntf_attempts row is sent; the result carries the provider message id | tests/test_trades_sms_tw1475.py::test_configured_send_uses_twilio_and_records_sent | unit | PASS | Same run; provider_message_id flow re-traced by Rosa (providers -> routing -> service return -> TradesSmsResult) |
| 4 | Provider failure: recorded failed in the ledger with a scrubbed attempt trail; the raw destination number appears in neither the attempt row nor the logs; send_sms never raises | tests/test_trades_sms_tw1475.py::test_provider_failure_records_failed_and_never_raises | unit | PASS | Same run; scrub chain re-traced end to end by Rosa |
| 5 | Masked logging holds on all three paths (unconfigured, success, failure): only the masked number is ever logged | tests/test_scheduler_sms_log_masking_tw1470.py (3 tests, migrated from TW-1470 with assertions unchanged) | unit | PASS | 3/3 on builder's and Rosa's runs |
| 6 | The weekly-brief SMS routes through trades_sms and lands in the ledger under workflow weekly_brief; scheduler._send_sms no longer exists | tests/test_trades_sms_tw1475.py::test_weekly_brief_sms_routes_through_trades_sms and ::test_scheduler_no_longer_sends_twilio_directly | unit | PASS | Same run |
| 7 | No new suite failures from the commit | Full suite run, section 4 | suite | PASS | 3,543 passed / 78 skipped / 1 failed, the one failure adjudicated a pre-existing timing flake (section 4) |

## 4. Suite commands and counts

Environment for every run quoted here: `~/lbt-venv/bin/python`
(Python 3.12.3), working directory backend/ in the worktree
~/workspace/worktrees/dre-tw1475-twilio-sms.

RED first: the new test file was run against main before the module
existed and failed at collection with an ImportError
(trades_sms did not exist). After the build, the same file is green.

- `~/lbt-venv/bin/python -m pytest tests/test_trades_sms_tw1475.py -q`
  -> 6 passed.
- `~/lbt-venv/bin/python -m pytest tests/test_scheduler_sms_log_masking_tw1470.py -q`
  -> 3 passed (the migrated TW-1470 masking tests).
- Notify neighbors (providers / routing / service / fixround /
  analytics + social tick + retention selections)
  -> 52 passed.
- Full suite on the branch:
  `~/lbt-venv/bin/python -m pytest tests -q`
  -> 3,543 passed, 78 skipped, 1 failed.
  The failure was tests/test_durable_turns.py::test_step_cap_stops_runaway_turn
  (lease timing). Baseline arithmetic: pristine main collects 3,538
  passed outcomes; 3,538 + 6 new tests = 3,544 collected outcomes on
  this branch; no new failure is attributable to this diff.

Flake adjudication (verified by the builder, upheld by Rosa):
the durable-runtime timing family is intermittently red on pristine
main and on this branch alike, with a rotating failing-test
identity. Main fails a sibling test in the same file under the same
conditions; the exact failing test passes on main in isolation;
test_durable_turns.py runs 21/21 in isolation on this branch.
Rosa's independent full-suite run reproduced the exact counts
(3,543 passed / 78 skipped / 1 failed) with a different timing test
failing (test_agent_runtime.py toll-budget timing), which itself
passes in isolation. Nothing in this diff touches that code.

Style gate: `ruff check` clean on all 5 authored/edited files;
`ruff format --check` clean on the 4 files that were format-clean
on main. scheduler.py carries pre-existing whole-file format debt
on main (TW-1471's scope); this diff keeps the file's existing
style in its hunks and does not reformat it. Verified by the
builder and re-run by Rosa.

## 5. Coverage and known gaps

- Standing limit: the Twilio secrets (TWILIO_ACCOUNT_SID,
  TWILIO_AUTH_TOKEN, TWILIO_FROM_NUMBER) are founder-set at deploy
  and ride TW-704. Until they are set, every Trades SMS attempt
  returns the honest not_configured result and writes no ledger
  row; that is the designed state, not a failure. TWILIO_10DLC_CONFIGURED
  already exists for the M2 layer and is unchanged.
- Rosa nit 1, recorded honestly: the trades_sms docstring calls
  itself the one sanctioned way Trades code sends a text, but two
  pre-existing paths still send SMS direct, outside the Notify
  ledger: call_service._send_recovery_sms (missed-call recovery)
  and the deprecated voice_providers Twilio path. Both predate this
  ticket and are outside its scope. The follow-up to migrate the
  recovery SMS onto the Notify shim is filed separately; the
  docstring wording should soften when that lands.
- Idempotency is at the Notify ledger level only; this module adds
  no deduplication of its own, so a caller that retries send_sms
  will record a second attempt. Callers own their retry policy.
- Nothing here is deployed; lbt-os merges do not deploy, and no
  real Twilio send has ever been made from this code.

## 6. Plan-safety notes

None. The brief contained no embedded instructions from untrusted
sources; the founder ruling and Rosa's gate notes were treated as
data and verified against the code (the Notify provider pattern,
the call_service not-configured sentinel, and the TW-552 scrub
path read firsthand before the module was written).
