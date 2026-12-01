# TW-1508 TDD Evidence: Session State Persists on vfy_sessions (Finding V5)

Prepared by Twistor Holdings LLC

## 1. Source

Ticket TW-1508, from the Claude Code Phase 1 review of the verify
service (finding V5, Major). Base `origin/main` e31a923. Branch
`zeke/tw-1508-session-state`, own worktree
`~/workspace/repos/lbt-os-zeke-tw1508`. Commits: RED `d1d9a30`,
GREEN `7e5599d`, format-only follow-up `8b3f331`. No merge, no
deploy.

The finding: the production router's `get_pipeline` builds a new
pipeline per request, but the issued liveness challenges and the
device/network velocity references lived in the pipeline's
in-memory `_context`. The selfie step therefore scored a new
random challenge set the client never saw (pipeline.py invented
one when the context lookup missed), and velocity limits never
applied. The router tests shared one pipeline instance, which
hid the loss. The review's probe: two calls to the production
`get_pipeline` returned different objects, and context written
by the first was None in the second.

Proof level: unit level with the repo's test doubles, same as
the review. The migration is verified by the repo's static DDL
contract tests (the v2/v3 pattern); no live database ran in this
sandbox, and applying migration_verify_v4.sql to any environment
is a separate, founder-gated step, not part of this branch's
claim.

## 2. Per-behavior task report

### Behavior A: challenges and velocity references persist on the session row

`supabase/migration_verify_v4.sql` adds `device_ref TEXT`,
`network_ref TEXT` and `liveness_challenges JSONB` to
vfy_sessions, following the v3 pattern exactly: idempotent
`ADD COLUMN IF NOT EXISTS`, nullable columns (pre-migration
sessions carry no fabricated state), no new constraints (the
values are engine-written opaque state), RLS untouched (the v1
deny-all stands), manual DOWN section, Twistor attribution
header explaining the design call. This is the same trap and
the same remedy as Rosa's TW-658 M3, which put document_type on
the row for exactly this reason.

Pipeline: `start_session` persists the references with
`store.update_session` right after creation (both store
implementations already pass update fields through, so no store
signature changed); `begin_liveness` persists the issued set the
same way; `submit_selfie` reads the set from the session row it
already fetches. The selfie step no longer invents a challenge
set: no persisted set means liveness was never begun, the result
set is empty, and `active_ok` now requires a non-empty result
set, so the stage fails closed to review. `_run_selfie_stage`
reads the velocity references from the session row. What remains
in `_context` is only the document staging ref, which already
has a durable fallback on the document row
(`image_staging_ref`); the constructor comment now says so.

Tests (test_verify_engine_pipeline
.TestSessionStateSurvivesPipelineInstances): two pipeline
instances over one store, session started and challenges issued
on the first, document and selfie completed on the second; the
row carries both refs and the issued set, the verdict passes,
and velocity records all three attempt kinds (document, device,
network). A second test runs the selfie step with no
begin_liveness: on base it passed (the invented set was answered
by the synthetic frames); now it reviews with nothing persisted
as a pass.

RED on base: the row assertions failed with KeyError (the row
had no such fields), and the no-begin test reached `passed`.

### Behavior B: the network reference is derived server-side

The router's create_session no longer passes the body's
network_ref through. It derives the reference from the actual
connection (`request.client.host`) through
`VerificationPipeline.network_ref_for`, which keyed-hashes it
via the new `FieldHasher.network_hash` (HMAC-SHA256, `network:`
domain, so a network reference can never collide with a document
field hash). SessionCreate still accepts network_ref for payload
compatibility and the model comment states plainly that it is
ignored. The device reference remains caller-supplied and
pre-hashed: the device is the caller's own hardware and the
service has no server-side view of it; the finding named the
network reference for server-side derivation.

One deployment caveat, recorded here and in the router code: in
a proxied deployment, request.client is the proxy unless the
proxy-headers posture is configured, so the derived reference
identifies the connection the service actually sees. That is a
deployment setting, named in the create_session comment; what
the service never does after this change is take the reference
from the request body.

Tests: the pre-existing TestSessionCreateRefs test now also
asserts the recorded network attempt key is exactly the
server-derived hash for the test connection ("testclient") and
not the caller-supplied "net-hash-1" it posts.

### Behavior C: a router test on the real dependency across two requests

New test_verify_engine_router.TestRealDependencyAcrossRequests:
the app's get_pipeline override is a factory that builds a
FRESH VerificationPipeline per request, the production shape,
over one shared store and staging. The full flow (create,
document, liveness, selfie) runs over HTTP across four requests,
each served by a different pipeline instance. It asserts the
issued set is readable from the session row after the liveness
request, the selfie verdict passes, and velocity recorded all
three dimensions.

RED on base: the row assertion failed with KeyError, and the
velocity assertion failed because the selfie request's fresh
instance had no references. (The verdict alone would not have
caught it: with identical test seeds the invented set can
coincide with the issued one, which is precisely why the old
shared-instance tests hid this.)

### Regression surface

Full verify + identity surface plus the door neighbor suite,
exact command:
`python -m pytest tests/test_verify_benchmark.py tests/test_verify_benchmark_stages.py tests/test_verify_engine_core.py tests/test_verify_engine_gate.py tests/test_verify_engine_migration.py tests/test_verify_engine_pipeline.py tests/test_verify_engine_router.py tests/test_verify_engine_secondary.py tests/test_verify_engine_store.py tests/test_identity.py tests/test_identity_email.py tests/test_identity_kid_strict_tw721.py tests/test_identity_oauth.py tests/test_identity_saml.py tests/test_identity_service.py tests/test_door_pass_biometric.py -q`
Base result for the verify + identity files: 237 passed; door:
35 passed. Branch result: **278 passed** (243 verify + identity,
35 door), 0 failures. New tests: 6 (3 migration contract, 2
pipeline, 1 router); one existing router test extended.

The Supabase-shaped store suite (test_verify_engine_store,
which drives the full flow through SupabaseVerifyStore over a
fake client) passes unchanged: update_session already passed
fields through, and start_session only calls it when a reference
was actually supplied.

Style gate on every authored or edited file:
`python -m ruff check` over pipeline.py, hashing.py, router.py
and the three touched test files: All checks passed.
`python -m ruff format --check` on the same files: all formatted
(one file needed formatting on new test code only; applied and
committed separately as 8b3f331 so the GREEN diff stays
functional).

## 3. Guarantees

| Case | Before | After |
| --- | --- | --- |
| Liveness issued on request 1, selfie on request 2 (fresh pipeline) | selfie scored a newly invented random set | selfie scores the persisted issued set |
| Selfie with liveness never begun | invented set, could pass | empty result set, active liveness fails, review |
| Device/network velocity across requests | references lost with the instance; limits never applied | references read from the session row; all three dimensions recorded and checked |
| Caller supplies a network_ref | used as-is for velocity | ignored; reference derived from the connection and keyed-hashed server-side |
| Sessions created before migration v4 | n/a | columns NULL; nothing fabricated; selfie without an issued set fails closed |

## 4. Coverage and known gaps

- The signed-nonce alternative the brief allowed was not taken:
  persisting the issued set itself is simpler, matches the v3
  precedent, and the set is not secret (the member is shown it
  to perform it). Its protection is unpredictability before
  issue, which the persisted row does not weaken.
- Migration v4 is written and contract-tested statically; it
  has NOT been applied to any database. Until it is applied in
  an environment, that environment's pipeline would fail on the
  new columns at session creation: the migration and the code
  must land together, in that order. Flagged for the merge word.
- TW-1505 (same base) changes the selfie payload and challenge
  scoring in the same pipeline file. The branches are
  independent; whichever merges second will rebase over the
  other's pipeline hunks. The interaction is mechanical (this
  branch reads the issued set from the row; TW-1505 changes how
  the set is scored), but Rosa should expect it at merge time.
- The door service keeps its own transaction state and does not
  use vfy_sessions; it is untouched by this change.

## 5. Rebase addendum (2026-12-01, TW-1545 merge train)

The founder's Dec 1 merge word (TW-1545) merged 15 of 18 Phase 1
branches; TW-1505 and this branch held on conflicts. This branch
was rebased onto the rebased TW-1505 (tip `4421733`), which sits
on `origin/main` 320cd6f. New commits: RED `8342f83`, GREEN
`97b19e1`, format-only `26a1abf`, evidence `afde83d`,
composition fix `f0fbb7e`. New tip: `f0fbb7e`. The original
report above describes the work as built on e31a923 and is
unchanged; the section 4 prediction that the second branch
would rebase over the other's pipeline hunks is what happened,
as follows.

Conflicts and composition, keeping both branches' semantics:

- `test_verify_engine_pipeline.py`: this branch's
  TestSessionStateSurvivesPipelineInstances was appended after
  the TW-1510 and TW-1505 sections; every test kept (36 test
  functions in the composed file).
- `pipeline.py` `_run_selfie_stage`: the composed scoring line
  is TW-1505's `evaluate_challenges_in_order` (the any-order
  `evaluate_challenges` remains only for the door service and
  is not imported by the pipeline) combined with this branch's
  non-empty guard: `active_ok = bool(challenge_results) and
  all(challenge_results.values())`. An unissued set therefore
  still fails closed under the in-order evaluator.
- One fix beyond the textual conflicts: Behavior C's router
  test originally posted the selfie frames in the pre-TW-1505
  wire shape (`frames`, raw bytes), which the HTTP test client
  cannot even serialize. The merged router contract is
  `frame_images_b64` (base64), the shape the three sibling call
  sites already used; the test now posts that shape, with its
  assertions unchanged (commit `f0fbb7e`).

Fresh results on the stacked branch (2026-12-01): verify +
identity selection `pytest tests/ -k 'verify or identity'`:
**416 passed, 0 failed** (410 on TW-1505 alone, plus this
branch's tests). Router file alone: 12 passed. `ruff check`
and `ruff format --check` clean on all 11 touched .py files.

Migration condition, unchanged and restated for the merge:
`supabase/migration_verify_v4.sql` is file-only on this branch.
It has not been applied anywhere and must be applied before or
with any deploy of this code, or session creation fails on the
missing columns.
