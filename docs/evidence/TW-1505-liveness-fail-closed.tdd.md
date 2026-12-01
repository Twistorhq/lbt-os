# TW-1505 TDD Evidence: Liveness Fail-Closed, Server-Side Landmarks (Finding V2)

Prepared by Twistor Holdings LLC

## 1. Source

Ticket TW-1505, from the Claude Code Phase 1 review of the verify
service (finding V2, Major; Blocker if the passive model is absent
at deploy). Base `origin/main` e31a923. Branch
`zeke/tw-1505-liveness-fail-closed`, own worktree
`~/workspace/repos/lbt-os-zeke-tw1505`. Commits: RED `15d643a`,
GREEN `075e68f`, format-only follow-up `29285fb`. No merge, no
deploy.

The finding, in three parts: (a) active challenges were scored on
landmark coordinates the client sent, never derived from the
selfie; any single frame could satisfy a challenge, in any order;
the review's probe passed turn_left, turn_right and follow_target
with synthetic numbers and no image. (b) With
VFY_MINIFASNET_MODEL_PATH unset, the passive-liveness score was
None and the verdict treated None as clean. (c) The
AI-generated-face score was hardcoded to None.

Proof level: unit level with the repo's test doubles, exactly as
the review did. The heavy models (MediaPipe, MiniFASNet, YuNet)
are NOT installed in this sandbox, so no live model ran; the
landmark port is exercised through a fake that derives landmarks
from the staged frame bytes, which is the seam the production
MediaPipe adapter also sits behind.

## 2. What the landmark fix does and does not prove

DOES prove, after this change:

- Landmark coordinates are computed by the server, from frame
  images, by the server-side landmark port. There is no code path
  by which a client can submit coordinates: the selfie endpoint
  takes base64 frame images, and the pipeline's only landmark
  source is `ports.landmarks` over staged burst frames.
- The burst is bound to the session's issued challenge set and
  answered in issued order: the burst is partitioned into one
  consecutive window per challenge, and a frame answers only the
  challenge whose window it falls in. The review's probe shape
  (synthetic numbers, any order, one frame for everything) has no
  input surface left and fails at the unit level.
- A burst of stills (a photo held to the camera) answers nothing:
  the derived landmarks never move, every challenge fails, the
  verdict is review.
- Burst frames are destroyed as soon as their landmarks are
  derived, on every path, under the same staging discipline as
  the selfie and the document.

Does NOT prove:

- That the burst frames depict the same live person as the
  selfie, or a live person at all. The burst and the selfie are
  separate payloads in one request; nothing in this change binds
  the burst cryptographically or biometrically to the selfie
  image. A determined attacker who can synthesize or replay
  video frames matching the issued challenges in order can still
  answer them. Challenge randomization (the issued set is
  unpredictable before begin_liveness) is the replay defense
  that exists; per-frame freshness proof (for example a signed
  capture from a trusted client) does not exist in this engine
  and is not claimed here.
- That the underlying models are accurate. MediaPipe landmark
  quality, MiniFASNet's bona-fide discrimination and YuNet's
  detection are model properties, unmeasured in this sandbox;
  the benchmark gate (TW-649 lineage) owns those numbers.
- Anything about the door service. `app/door/service.py` still
  scores challenges with the any-order `evaluate_challenges`
  over frames its own surface receives. That surface predates
  the burst boundary, was outside this finding's scope, and is
  flagged here and on the ticket as a sibling exposure for a
  separate ticket, not silently fixed or silently ignored.

## 3. Per-behavior task report

### Behavior A (part 1): a missing passive score routes to REVIEW

RED: `test_missing_passive_liveness_can_never_pass`
(test_verify_engine_core.TestVerdict) failed on base: with
`liveness_passive=None` the verdict was a pass, because the
review rule required a non-None score and the pass branch
computed `clean_liveness` as `None or >= 0.9`.

GREEN: `decide()` appends the review reason
`liveness_passive_unavailable` when the score is None, and the
pass branch's `clean_liveness` now requires a non-None score at
or above 0.9. Passive liveness remains a signal that can route
to review and never a sole fail, per the combiner's doctrine.

### Behavior B (part 1): startup refusal with capture on and a model path unset

`adapters.missing_model_paths(env)` names the env-configured
model paths that are unset or blank (VFY_YUNET_MODEL_PATH,
VFY_MINIFASNET_MODEL_PATH: the two operator-supplied model files;
the remaining stages load library-bundled models and already
fail closed per request with StageUnavailable). The router's
`get_pipeline` raises HTTPException 503 naming every missing
path, after the capture-flag check (a flag-off deployment still
answers the honest 403 first, Rosa's m3) and before any key
material is read.

Tests (test_verify_engine_router.TestModelPathGate):
`missing_model_paths` names both paths when unset, one when one
is set, none when both are set; `get_pipeline` with capture on
and both paths unset raises 503 whose detail names both paths;
with both paths set and keys provisioned it builds the real
VerificationPipeline. RED on base: the helper did not exist and
`get_pipeline` built a pipeline with no model paths set.

### Behavior C (part 2): server-side landmarks from a session burst, answered in order

`VerificationPipeline.submit_selfie` now takes
`frame_images: list[bytes]`. It stages each burst frame (capped
at 64; frames past the cap are ignored, never staged), derives
landmarks through `ports.landmarks`, and destroys every burst
frame in a finally block once derivation completes.
`_run_selfie_stage` scores the derived frames with the new
`liveness.evaluate_challenges_in_order`, which partitions the
burst into consecutive per-challenge windows in issued order and
drops frames too short to carry the geometry (server-side
extraction returns an empty list for a frame with no face: such
frames satisfy nothing and never crash evaluation). The router's
SelfieSubmit carries `frame_images_b64` in place of landmark
`frames`; its comment records that this supersedes the
client-side MediaPipe shape spec S5.2.4 originally described.

Tests:
- Core (TestLiveness): the reversed burst passes the old
  any-order evaluator and fails both challenges under the
  in-order evaluator; an in-order burst passes; empty and
  faceless frames fail closed without crashing.
- Pipeline (TestServerSideLandmarks): a still burst of six
  identical frames yields review with nothing persisted as a
  pass; a burst answering only the last challenge in its own
  window (stills elsewhere) yields review.
- The pre-existing pass-path tests across the pipeline, router,
  secondary and store suites were re-pointed at the burst API
  (their fakes derive landmarks from the staged bytes), so the
  full pass flow is still proven end to end at this level.

RED for this behavior: 21 failures across the pipeline, router,
secondary and store suites on base (every test exercising the
old client-coordinates path, plus the new tests), recorded in
commit 15d643a's run.

### Behavior D (part 3): AI-generated-face score

Repo-wide grep at e31a923: the AI-face score is referenced only
inside the engine (the config threshold `ai_face_review_at`, the
VerdictInputs field, the combiner's signal rule, and the
pipeline's hardcoded None). No API response, page, document or
other surface claims an AI-generated-face check to anyone.
Conclusion: internal-only. The score stays honestly uncomputed,
and the pipeline's construction site now carries a comment
saying exactly that, so the None is a documented decision rather
than a silent stub. Wiring a real detector is a separate,
ticketed decision; removing the combiner rule was rejected
because the input is the honest seam for that future detector
and the rule is signal-only (it can route to review, never
fail).

### Regression surface

Full verify + identity surface plus the door neighbor suite,
exact command:
`python -m pytest tests/test_verify_benchmark.py tests/test_verify_benchmark_stages.py tests/test_verify_engine_core.py tests/test_verify_engine_gate.py tests/test_verify_engine_migration.py tests/test_verify_engine_pipeline.py tests/test_verify_engine_router.py tests/test_verify_engine_secondary.py tests/test_verify_engine_store.py tests/test_identity.py tests/test_identity_email.py tests/test_identity_kid_strict_tw721.py tests/test_identity_oauth.py tests/test_identity_saml.py tests/test_identity_service.py tests/test_door_pass_biometric.py -q`
Base result for the verify + identity files: 237 passed; door:
35 passed. Branch result: **280 passed** (245 verify + identity,
35 door), 0 failures. New tests: 8 (3 core, 2 pipeline, 3
router).

Style gate on every authored or edited file:
`python -m ruff check` over liveness.py, verdict.py, adapters.py,
pipeline.py, router.py and the four touched test files: All
checks passed. `python -m ruff format --check` on the same
files: all formatted (four files needed formatting on the new
code only; applied and committed separately as 29285fb so the
GREEN diff stays functional).

## 4. Guarantees

| Case | Before | After |
| --- | --- | --- |
| Client submits landmark coordinates | scored directly; synthetic numbers passed | no such input exists; endpoint takes frame images only |
| Burst answers challenges out of order | passed (any frame could satisfy any challenge) | the misplaced challenges fail; verdict review |
| Burst of stills | passed if the numbers said so | every challenge fails; review |
| Passive score None (model absent) | counted as clean; high-confidence pass possible | review (`liveness_passive_unavailable`); never clean |
| Capture on, a model path unset | service built pipelines; failure surfaced as None scores | startup refusal, 503 naming the unset paths |
| Capture off | 403 (D3) | unchanged, still ahead of every other check |
| AI-face score | hardcoded None, undocumented | still uncomputed, documented as internal-only at the site |
| Burst frames after the request | n/a (no burst existed) | destroyed on every path once landmarks are derived |

## 5. Coverage and known gaps

- The remaining liveness gap is stated in section 2: the burst
  is bound to the session and the issued set, but not
  biometrically or cryptographically bound to the selfie image.
  Closing that (burst-to-selfie face continuity, or signed
  capture) is a design step beyond this branch and is named on
  the ticket as the follow-up, per the brief's instruction to
  state a remaining gap plainly rather than shrink it silently.
- The door service's any-order challenge scoring over its own
  frames is a sibling exposure, out of this finding's scope,
  flagged in section 2.
- Session-state persistence across requests (the reason a
  burst's binding to the issued set still relies on the
  pipeline's in-memory context on this branch) is TW-1508's
  finding (V5); the two branches are independent off the same
  base and will need a merge-order decision from Rosa and the
  founder like the other Phase 1 pairs.
- No live model ran in this sandbox; MediaPipe derivation is
  proven at the port seam with the repo's test doubles, the same
  proof level as the review itself.

## 6. Rebase addendum (2026-12-01, TW-1545 merge train)

The founder's Dec 1 merge word (TW-1545) merged 15 of 18 Phase 1
branches; this branch and TW-1508 held on conflicts and were
rebased instead. This branch was rebased onto `origin/main`
320cd6f (which by then carried TW-1510). New commits: RED
`e1cc99e`, GREEN `a0ea050`, format-only `de0fc36`, evidence
`57f3339`, post-resolution format-only `9af0e18`. New tip:
`9af0e18`. The original report above describes the work as built
on e31a923 and is unchanged.

Conflicts, all resolved keeping both sides' substance:

- `verdict.py` module docstring: both branches rewrote the same
  combiner paragraph. Merged wording keeps TW-1510's review
  reasons (an unreadable expiry; an identity whose anchor fields
  could not be read) and this branch's widened phrase (a weak or
  missing passive liveness score).
- `test_verify_engine_core.py`: TW-1510's two combiner tests
  and this branch's missing-passive test all kept. Union count
  verified: 51 (main) + 52 (branch) - 49 (base) = 54 test
  functions.
- `test_verify_engine_pipeline.py`: TW-1510's
  TestUnreadableFieldsRouteToReview and this branch's
  TestServerSideLandmarks both kept in full. One trap handled:
  the merge had folded the final two asserts of TW-1510's last
  test into a shared suffix; they were restored to that test so
  no assertion was lost. Union count verified: 32 + 32 - 30 =
  34 test functions.

Fresh results on the rebased branch (2026-12-01): verify +
identity selection `pytest tests/ -k 'verify or identity'`:
**410 passed, 0 failed**; the two conflicted test files alone:
88 passed. `ruff check` and `ruff format --check` clean on all
9 touched .py files (one extra blank line from the conflict
resolution removed in `9af0e18`).

The section 5 note about the issued set living in the
pipeline's in-memory context is now addressed by TW-1508,
stacked on top of this branch; its evidence file carries the
composed-state results.
