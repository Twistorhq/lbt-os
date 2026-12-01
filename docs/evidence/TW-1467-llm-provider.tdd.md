# TW-1467 TDD Evidence: llm_provider honored for every plan; lead PII stripped from bot context

Prepared by Twistor Holdings LLC

## 1. Source

Ticket TW-1467, from the Claude Code Phase 1 cold review of Twistor
Trades (finding T2, Major): the legacy premium plan always returned the
OpenAI client, ignoring `settings.llm_provider`
(backend/app/services/ai_audit.py:73-80), and the channel bots built
their context from up to 150 lead rows including names and notes
(backend/app/services/messaging.py:692, 1068-1110), so premium orgs
sent customer PII to a metered third party even when the operator had
configured local Ollama.

Rosa's first gate on this branch (at 3ce3444) was a FAIL: the strip
covered the lead, customer, and sale row sets but missed a fourth PII
source inside the same context string. `_build_connected_data_context`
embedded the revenue_intelligence expansion signals verbatim
(messaging.py:1191), and each signal carries the customer's raw name
and email (backend/app/services/revenue_intelligence.py:341-342, where
they exist for the org's own UI). Under `llm_provider=openai`, up to 8
customers' names and emails still left for the external provider on
every bot question. The fix round (55abfcc) closed that path; Rosa's
re-review is PASS WITH NITS. Nit 1 is this report. Nit 2, the
full-suite count discrepancy, is reconciled in section 4.

## 2. Task report

### Commit 3ce3444: routing fix and PII strip

- backend/app/services/ai_audit.py: `_get_llm_client_for_plan` now
  honors `settings.llm_provider` for every plan. OpenAI is reachable
  only under an explicit `llm_provider=openai` (premium -> gpt-4o,
  pro -> gpt-4o-mini); the default is local Ollama for all tiers.
  Rosa verified these are the only OpenAI client constructions in
  backend/app/ and that no other external LLM provider exists in the
  tree.
- backend/app/services/messaging.py: `_build_connected_data_context`
  strips name, email, notes, and phone from lead, customer, and sale
  rows via the new `_strip_bot_context_pii` before any row can reach
  bot context, and `_summarize_row` no longer emits name or notes
  (defense in depth).
- backend/app/config.py: comment-accuracy touch only, no behavior
  change.

Tests added in this commit, all in
backend/tests/test_llm_provider_routing_tw1467.py (7 test functions,
14 collected items with parametrization):

- test_premium_plan_with_ollama_provider_gets_ollama_client (the
  specified T2 regression: premium + `llm_provider=ollama` stays local)
- test_premium_plan_with_openai_provider_gets_openai_premium_model
- test_pro_plan_with_ollama_provider_gets_ollama_client
- test_pro_plan_with_openai_provider_gets_openai_mini_model
- test_other_plans_stay_on_ollama
- test_strip_bot_context_pii_removes_names_emails_and_notes
- test_summarize_row_never_emits_name_or_notes

### Commit 55abfcc: signals projection and summarize fallback (Rosa FAIL round)

- backend/app/services/messaging.py only. The new
  `_project_signals_for_bot_context` projects expansion signals to
  operational fields only (lifetime_value, total_orders,
  days_inactive, last_purchase_at) at the context boundary, and
  `_build_connected_data_context` embeds the projected list instead of
  the verbatim signals. `get_expansion_signals` in
  revenue_intelligence.py is unchanged in both commits: the org's own
  UI keeps its customer names, per Rosa's direction.
- The same commit closes Rosa's `_summarize_row` nit: the
  no-preferred-key fallback no longer dumps the first 6 row items
  verbatim; it excludes the `_BOT_CONTEXT_PII_FIELDS` set like the
  rest of the strip.

Tests added in this commit (3 functions; the TW-1467 file goes from
14 to 17 collected items):

- test_project_signals_for_bot_context_keeps_only_operational_fields
  (projection unit test; the original signal dicts are unmutated)
- test_built_context_never_contains_expansion_signal_name_or_email
  (Rosa's specified regression: a signal carrying a raw name and email
  contributes neither string to the built context, while its
  lifetime_value of 4200.0 does appear)
- test_summarize_row_fallback_never_emits_pii_fields

## 3. Guarantees

| # | What is guaranteed | Test file or command | Type | Result | Evidence |
|---|---|---|---|---|---|
| 1 | Premium plan with `llm_provider=ollama` gets the Ollama client; the T2 defect does not recur | tests/test_llm_provider_routing_tw1467.py::test_premium_plan_with_ollama_provider_gets_ollama_client | unit | PASS | TW-1467 file run: 17 passed |
| 2 | OpenAI is reachable only under explicit `llm_provider=openai`, with the per-plan model mapping (premium gpt-4o, pro gpt-4o-mini); every other plan/provider combination stays on Ollama | tests/test_llm_provider_routing_tw1467.py (routing matrix, 5 tests) | unit | PASS | TW-1467 file run: 17 passed |
| 3 | Lead, customer, and sale name/email/notes/phone never enter the bot context | tests/test_llm_provider_routing_tw1467.py::test_strip_bot_context_pii_removes_names_emails_and_notes | unit | PASS | TW-1467 file run: 17 passed |
| 4 | `_summarize_row` never emits name or notes, including the no-preferred-key fallback path | tests/test_llm_provider_routing_tw1467.py::test_summarize_row_never_emits_name_or_notes and ::test_summarize_row_fallback_never_emits_pii_fields | unit | PASS | TW-1467 file run: 17 passed |
| 5 | A built bot context never contains an expansion signal's name or email, while the signal's operational values still reach the context | tests/test_llm_provider_routing_tw1467.py::test_built_context_never_contains_expansion_signal_name_or_email | unit | PASS | TW-1467 file run: 17 passed; Rosa also re-ran her original probe with the real `get_expansion_signals` and confirmed the leak closed end to end |
| 6 | `get_expansion_signals` behavior is unchanged for the org UI | git diff over both commits: revenue_intelligence.py untouched | inspection | PASS | Rosa's re-review verified the same |
| 7 | No new suite failures from either commit | Full suite runs, section 4 | suite | PASS | Failure set identical to pristine e31a923 under both collection scopes |

## 4. Suite commands and counts (Rosa nit 2 reconciled)

Environment for every run quoted here: `~/lbt-venv/bin/python`
(Python 3.12, populated from backend/requirements.txt + pytest),
working directory backend/ in the worktree
~/workspace/worktrees/dre-tw1467-llm-provider.

Commands behind the quoted counts:

- TW-1467 file, both rounds:
  `~/lbt-venv/bin/python -m pytest tests/test_llm_provider_routing_tw1467.py -q`
  -> 14 passed at 3ce3444; 17 passed at 55abfcc.
- Full suite, round 1 (at 3ce3444), backend/tests scope:
  `~/lbt-venv/bin/python -m pytest tests -q`
  -> 4 failed / 3423 passed / 78 skipped (3,505 collected).
  Rosa's independent run at the same commit and scope returned
  identical counts.
- Full suite, round 2 (at 55abfcc), my run, whole-backend scope:
  `~/lbt-venv/bin/python -m pytest . -q`
  -> 4 failed / 3459 passed / 78 skipped (3,541 collected).
- Full suite, round 2, Rosa's run, backend/tests scope:
  `~/lbt-venv/bin/python -m pytest tests -q`
  -> 4 failed / 3426 passed / 78 skipped (3,508 collected).

The 3459 vs 3426 discrepancy is a collection-scope difference, and it
is identified exactly, not estimated. The `.` scope also collects
backend/app/data_layer/science/crop_climate/tests, which the `tests`
scope does not reach. Verified by collection alone at 55abfcc:

- `pytest tests --collect-only -q` -> 3508 tests collected
- `pytest . --collect-only -q` -> 3541 tests collected
- `pytest app/data_layer/science/crop_climate/tests --collect-only -q`
  -> 33 tests collected

3541 - 3508 = 33, and the passed delta is the same 33
(3459 - 3426): all 33 crop_climate tests pass, and the failed (4) and
skipped (78) counts are identical under both scopes. The 3 tests added
in 55abfcc live in backend/tests, so they count in both scopes; Rosa's
passed delta against her round-1 run is exactly +3, as she noted.

Reproduction for this report (2026-11-30, at 55abfcc, same venv): the
`.` scope full run reproduced my quoted count exactly
(4 failed / 3459 passed / 78 skipped). The `tests` scope full run
collected Rosa's 3,508 and returned 5 failed / 3425 passed /
78 skipped; the one extra failure is
tests/test_durable_turns.py::test_step_cap_stops_runaway_turn, a
TurnFenced lease error from the sandbox-environment family that fails
intermittently on unmodified main in this sandbox. It passed in the
`.` scope run minutes later and passes standalone
(1 passed in 0.16s). It is not a TW-1469 fixture, and nothing in this
branch touches durable turns.

The failure set proper, identical at both commits, under both scopes,
and on pristine e31a923 (verified in a clean worktree at round 1), is
the four TW-1469 pre-existing date fixtures:

- tests/test_missed_call.py::MissedCallTests::test_missed_view_masks_numbers
- tests/test_science_paywall.py::test_volume_multiplier_tiers
- tests/test_science_paywall.py::test_metered_toll_applies_volume_discount
- tests/test_telemetry_service.py::test_ingest_marks_sampled_rows

Baseline note: the Phase 1 review's suite baseline (3,441 passed) was
taken on the founder's Mac under Python 3.11; every count above is
Python 3.12 in this sandbox. Absolute totals differ by interpreter and
scope; the failure-set comparison is the one that carries.

Style gate: `ruff check` clean on every touched file in both commits.
The new test file is format-clean. messaging.py was already
format-dirty at base e31a923 (the TW-1471 backlog); my hunks in it were
verified format-clean individually, and no whole-file reformat was
folded into this ticket.

## 5. Coverage and known gaps

- The projection sits at the bot-context boundary in messaging.py.
  Other consumers of `get_expansion_signals` (the org's own UI)
  intentionally keep names; that is the product behavior, not a leak.
- The connected-data selects still fetch name and notes and strip in
  Python (Rosa's second nit, accepted on the ticket: the boundary is
  right, the fetch is wider than the need).
- Whether OPENAI_API_KEY is set in Fly secrets could not be checked
  from the sandbox (consoles are off-limits). Per the deploy record
  Trades has never been deployed, so T2 stands as a Major, not a
  Blocker; the fix removes the silent path regardless of what any
  future secret configuration holds.
- Production behavior on Fly is not verified here (no deploy in
  scope).

## 6. Plan-safety notes

None. The brief contained no embedded instructions from untrusted
sources; the review findings and Rosa's gate notes were treated as
data and each was verified against the code before acting (the signals
path at messaging.py:1191 and revenue_intelligence.py:341-342 read
first hand before the fix round was written).
