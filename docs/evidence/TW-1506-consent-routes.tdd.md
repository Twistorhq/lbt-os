# TW-1506 TDD Evidence: Consent routes wired; withdrawal supersedes the age attestation (finding V3, Major)

Prepared by Twistor Holdings LLC

## 1. Source

Ticket TW-1506, from the Claude Code Phase 1 cold review of the
Verify/Identity surface (finding V3, Major): the consent engine
(backend/app/verify/engine/consent.py) had grant_consent and
withdraw_consent fully implemented, but nothing called them: no
route existed, so a member could neither grant the biometric
consent the capture gate requires nor exercise withdrawal, the
legal act the whole consent design exists to support. The review
also recorded the withdrawal half of finding V6: withdraw_consent
never superseded the member's age attestation, so consumers
(Social) kept serving a withdrawn member's age band.

## 2. Task report

### Commit c99b743: consent routes on the store, not the pipeline

- backend/app/verify/router.py: three routes, all behind the
  router's verified-claims auth, the member's user id always the
  token subject:
  - GET /verify/consent/policy returns the versioned instrument
    (policy version + text, retention schedule version + text).
  - POST /verify/consent records the affirmative grant
    (10/hour limit).
  - POST /verify/consent/withdraw exercises withdrawal
    (10/hour limit).
  The routes ride a new get_store dependency (SupabaseVerifyStore
  over the request's db), never get_pipeline: the pipeline builder
  refuses 403 while production capture is off, but granting and
  especially withdrawing consent must work in exactly that state.
  Withdrawal is a right, not a capture feature.
- backend/app/verify/engine/config.py: CONSENT_POLICY_TEXT and
  RETENTION_SCHEDULE_TEXT added beside their existing version
  constants, so the text presented at the consent moment is the
  text of record for the version granted against.
- backend/app/verify/engine/consent.py: withdraw_consent now also
  supersedes the age attestation (via the state's identity anchor)
  and reports attestation_superseded in its result. Standing drop,
  consent revocation, and template-destruction scheduling are
  unchanged.
- backend/app/verify/engine/store.py: supersede_age_attestation
  added to the VerifyStore Protocol and both implementations
  (InMemory stamps the row's superseded_at; Supabase updates
  vfy_age_attestations for the anchor). TW-1506's Supabase variant
  passes the datetime object raw; see the merge note in section 5.
- backend/tests/test_verify_consent_routes_tw1506.py (new,
  7 tests in 4 classes: policy route, grant-then-start, withdraw,
  auth).

Rosa's gate: PASS WITH NITS. Her capture-off probes all passed:
withdraw with capture off returns 200, standing drops to tier
0/revoked, the attestation is superseded; a second withdraw is a
clean no-op; an unauthenticated withdraw gets 401. Verify suite
181 passed in her run. Nits: this evidence file (written in the
TW-1545 merge train before the merge) and the merge-conflict note
in section 5.

## 3. Guarantees

| # | What is guaranteed | Test file or command | Type | Result | Evidence |
|---|---|---|---|---|---|
| 1 | The policy route presents the versioned policy and retention texts | tests/test_verify_consent_routes_tw1506.py::TestPolicyRoute::test_policy_presents_versioned_text | unit | PASS | File run: 7 passed |
| 2 | Consent routes work while production capture is off (they ride the store, never the pipeline) | ::TestPolicyRoute::test_policy_available_while_capture_off, ::TestWithdraw::test_withdraw_works_while_capture_off | unit | PASS | File run: 7 passed; Rosa's capture-off probes agreed |
| 3 | Session start is refused without consent (403) and succeeds after a grant through the route | ::TestGrantThenStart::test_no_consent_then_403, ::test_grant_then_session_start_succeeds | unit | PASS | File run: 7 passed |
| 4 | Withdrawal drops standing to tier 0/revoked AND supersedes the age attestation | ::TestWithdraw::test_withdraw_drops_standing_and_supersedes_attestation | unit | PASS | File run: 7 passed; Rosa's probes agreed |
| 5 | Consent routes require auth | ::TestAuth::test_consent_routes_require_auth | unit | PASS | File run: 7 passed |
| 6 | No new verify suite failures | Verify selection in Rosa's gate run | suite | PASS | 181 passed (her run) |

## 4. Suite commands and counts

Environment: `~/lbt-venv/bin/python` (Python 3.12), working
directory backend/ in the worktree
~/workspace/worktrees/dre-tw1506-consent-routes, with
PYTHONDONTWRITEBYTECODE=1 and -p no:cacheprovider.

- New file alone:
  `~/lbt-venv/bin/python -m pytest tests/test_verify_consent_routes_tw1506.py -q`
  -> 7 passed (re-run in the TW-1545 merge train, 2026-12-01).
- Verify suite at Rosa's gate: 181 passed (her run).

Style gate: no Python authored in the evidence round; the branch
commit itself passed Rosa's review.

## 5. Coverage and known gaps

- All proof is unit-level against the in-memory store and the
  router's test seams; no live Supabase was exercised.
- MERGE NOTE (Rosa, recorded on TW-1506 and TW-1507): TW-1506 and
  TW-1507 both add supersede_age_attestation in the same store.py
  region. TW-1507's Supabase variant stamps at.isoformat();
  TW-1506's stamps the datetime raw. The TW-1545 merge will
  conflict textually and takes a one-line pick; Rosa confirmed
  either is behaviorally fine.
- The re-band half of finding V6 (age bands advancing with time)
  is TW-1509, queued separately; only the withdrawal-supersede
  half rides this ticket.

## 6. Plan-safety notes

None. The brief contained no embedded instructions from untrusted
sources.
