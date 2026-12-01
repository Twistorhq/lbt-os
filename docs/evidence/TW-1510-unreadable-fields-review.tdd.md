# TW-1510 TDD Evidence: Unreadable Expiry and Name Route to Review (Finding V7)

Prepared by Twistor Holdings LLC

## 1. Source

Ticket TW-1510, from the Claude Code Phase 1 review of the verify
service (finding V7, Minor). Base `origin/main` e31a923. Branch
`zeke/tw-1510-unreadable-fields-review`, own worktree
`~/workspace/repos/lbt-os-zeke-tw1510`. Commits: RED `f4d76ea`,
GREEN `d32a06a`. No merge, no deploy.

The finding: an unreadable expiry counted as not expired
(pipeline.py computed `expired` as False whenever no expiry was
read), and an unreadable name silently skipped the identity
anchor, ban and duplicate checks (the anchor is built only when
name, DOB and document number are all present). A pass in either
case was stopped only by the persist path crashing on the
database NOT NULL anchor column.

Proof level: unit level with the repo's test doubles, same as the
review. The heavy models are not installed in this sandbox; no
live database was involved. The NOT NULL crash the finding cites
is a Supabase-side behavior; the fix makes the verdict stop the
pass before persistence, so the crash is no longer load-bearing
on either store.

## 2. Per-behavior task report

### Behavior A: unreadable expiry routes to REVIEW in the combiner

RED (commit f4d76ea), command:
`python -m pytest tests/test_verify_engine_core.py::TestVerdict tests/test_verify_engine_pipeline.py::TestUnreadableFieldsRouteToReview -q`
Result: 4 failed, 16 passed. The two pipeline tests failed with
`assert 'passed' == 'review'`: a legible license with no expiry
anywhere on it reached a full pass on the base code.

GREEN (commit d32a06a): `VerdictInputs` gains
`expiry_unreadable: bool = False`; `decide()` appends the review
reason `document_expiry_unreadable` when it is set. The pipeline
passes `expiry_unreadable=not payload.get("expiry")` next to the
existing `document_expired` computation, so "no expiry read" and
"expiry read and in the future" are distinct inputs now.

### Behavior B: unverifiable identity routes to REVIEW in the combiner

RED: same run as above. A legible license whose holder name no
reader can recover (number, DOB and a future expiry all readable)
also reached `passed` on the base code, with the anchor, ban and
duplicate checks never run.

GREEN: `VerdictInputs` gains `identity_unverifiable: bool =
False`; `decide()` appends the review reason
`identity_unverifiable` when it is set. The pipeline passes
`identity_unverifiable=anchor is None`, which is exactly the
condition under which the ban and duplicate checks were skipped.
The pipeline tests also assert `store.verification_states == {}`
after the review, proving the stop came from the combiner and
nothing was persisted as a verified pass.

### Regression surface

Full verify + identity surface, exact command:
`python -m pytest tests/test_verify_benchmark.py tests/test_verify_benchmark_stages.py tests/test_verify_engine_core.py tests/test_verify_engine_gate.py tests/test_verify_engine_migration.py tests/test_verify_engine_pipeline.py tests/test_verify_engine_router.py tests/test_verify_engine_secondary.py tests/test_verify_engine_store.py tests/test_identity.py tests/test_identity_email.py tests/test_identity_kid_strict_tw721.py tests/test_identity_oauth.py tests/test_identity_saml.py tests/test_identity_service.py -q`
Base result: 237 passed. Branch result: **241 passed** (237 + 4
new), 0 failures.

The door service shares the engine package; its suite was run as
a neighbor check: `python -m pytest tests/test_door_pass_biometric.py -q`
Result: **35 passed**. The door service does not call
`verdict.decide` (it has its own decision logic), and the two new
`VerdictInputs` fields default to False, so no existing caller
changes behavior.

Style gate on every authored or edited file:
`python -m ruff check app/verify/engine/verdict.py app/verify/engine/pipeline.py tests/test_verify_engine_core.py tests/test_verify_engine_pipeline.py`
Result: All checks passed.
`python -m ruff format --check` on the same files: 4 files
already formatted.

## 3. Guarantees

| Case | Before | After |
| --- | --- | --- |
| Expiry readable, in the future | pass path unchanged | pass path unchanged |
| Expiry readable, in the past | fail (`document_expired`) | fail (`document_expired`) |
| Expiry unreadable | counted as not expired; could pass | review (`document_expiry_unreadable`) |
| Name/DOB/number all readable | anchor, ban, duplicate checks run | unchanged |
| Any anchor field unreadable | checks silently skipped; pass stopped only by a DB NOT NULL crash at persist | review (`identity_unverifiable`), nothing persisted as a pass |

## 4. Coverage and known gaps

- `crosschecks.DocumentEvaluation.expired()` (crosschecks.py)
  states the same conflation (returns False when no expiry is
  present), but it has no production caller: the pipeline computed
  expiry inline from the payload, and that live computation is
  what this fix routes through the combiner. `expired()` is
  exercised only by its own unit tests, which assert its behavior
  for documents with a present expiry. It was left unchanged; if
  a future caller wires it into a decision path, it must pass
  the unreadable case through the same combiner flag.
- The fix covers the two cases the finding names (expiry, name).
  An unreadable DOB already routed to review before this ticket
  (`dob_unreadable`, Rosa's M1), and an unreadable document
  number already routes via `document_unreadable`; both now also
  set `identity_unverifiable`, since the anchor cannot be built
  without them. That overlap is deliberate: the reason names the
  check that did not run.

## 5. Plan-safety notes

- No schema change, no migration, no config change. The two new
  verdict inputs default to False, so every other constructor of
  `VerdictInputs` (tests, the secondary-identity flow) keeps its
  exact prior behavior unless the pipeline sets the flags.
- Fail-closed direction only: both new rules can move a verdict
  from pass to review, never the reverse, and never to fail.
