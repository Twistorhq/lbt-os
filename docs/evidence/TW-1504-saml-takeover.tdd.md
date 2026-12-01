# TW-1504 TDD Evidence: SAML cross-org account takeover closed (finding V1, BLOCKER)

Prepared by Twistor Holdings LLC

## 1. Source

Ticket TW-1504, from the Claude Code Phase 1 cold review of the
Verify/Identity surface (finding V1, BLOCKER): every signup owns an
org and an org owner can register any IdP certificate, and the SAML
ACS auto-linked any asserted email to the existing account with that
email and opened a session as them (backend/app/identity/saml.py).
The org's domains list was stored but never enforced, and the user
need not belong to the org. The review's probe: an attacker org with
domain evil.example signed in an existing member.example user from a
different org; the victim got a session minted and a membership in
the attacker's org, and inherited the victim's verified status and
age band (Social keys verification to the account).

Rosa's gate on the original build (facadc5) was a FAIL, narrow: her
security probes all passed (cross-org assertion 403, subdomain and
suffix tricks 403, member + verified-domain control 200 — the
takeover is dead), but the legitimate path was broken. POST
/sso/config/domains/challenge and /verify returned 422 because
`_require_org_admin` declares `body: SsoConfigIn`, so FastAPI
demanded idp_entity_id / idp_sso_url / idp_x509_cert in the same body
as {org_id, domain}. Every test in test_identity_saml_tw1504.py
overrode `_require_org_admin`, so the suite could not see it.
Consequence: verified_domains could never be populated through the
API, so no org could ever complete onboarding. Fail-closed, but the
DNS-challenge mechanism did not work outside the harness. The fix
round (9d2daa0) closes exactly that; section 2 covers both commits.

## 2. Task report

### Commit facadc5: the takeover fix (original build)

- backend/app/identity/saml.py: the ACS mints a session only when
  (a) the asserted email's domain is in the org's verified_domains
  (DNS TXT challenge -> proof) AND (b) an existing user is already a
  member of that org; otherwise 403 — no session, no membership
  insert, no verified stamp. New users provision only under a
  verified domain. The B5 docstring claiming auto-link was safe is
  rewritten honestly. POST /sso/config stores the config DISABLED
  (any rewrite returns it to pending and clears in-flight
  challenges); the staff approval endpoint POST
  /identity/sso/config/{org_id}/approve is gated by
  TWISTOR_IDENTITY_STAFF_TOKEN (X-Twistor-Staff-Token header,
  hmac.compare_digest, fail-closed 503 when unset). The
  challenge/verify endpoints are org-admin gated; dnspython was
  added to backend/requirements.txt behind a monkeypatchable,
  fail-closed `_txt_records` helper.
- supabase/migration_identity_v2_sso_domain_ownership.sql: FILE only,
  never applied — verified_domains TEXT[] + domain_challenges JSONB
  on idn_sso_configs, both default empty = fail closed for existing
  configs.
- backend/tests/test_identity_saml_tw1504.py (new, 12 tests):
  Claude's probe reproduced as a test (attacker org asserting a
  victim's email minted a session pre-fix; all 10 new security/gate
  tests failed pre-fix, the 2 legitimate-flow tests passed before and
  after). backend/tests/test_identity_saml.py: 4 tests updated, each
  commented TW-1504, for the pending-until-approved config behavior.

### Commit 9d2daa0: domain-shaped admin dependency (Rosa FAIL round)

- backend/app/identity/saml.py: the org-admin gate logic moves
  verbatim into `_org_admin_claims(org_id, creds, db)` — same checks,
  same failures (401 missing token, 401 unverifiable token, 403
  non-admin). `_require_org_admin` keeps its exact contract for
  POST /sso/config and delegates. The new
  `_require_domain_org_admin` keys the same gate to the domain body
  shape (SsoDomainIn, moved up beside SsoConfigIn), and the
  challenge/verify endpoints depend on it, so they accept
  {org_id, domain} without IdP fields. The ACS session rules, the
  staff approval gate, and the migration file are untouched. One
  pre-existing nit removed in passing: a stray blank line splitting
  saml.py's import block (ruff I001, present at facadc5 and at base).

Tests added in this commit, all in
backend/tests/test_identity_saml_tw1504.py (12 -> 15 test functions),
exercising the REAL dependency chain — no admin override anywhere;
a real access token is minted with the service keypair and
membership rows are seeded; DNS is stubbed only at the existing
`_txt_records` seam:

- test_domain_challenge_and_verify_through_real_admin_dependency
  (a seeded org owner requests a challenge and completes
  verification end to end; verified_domains lands on the row)
- test_domain_challenge_through_real_dependency_rejects_plain_member
  (role "member" gets 403 through the real chain; no challenge is
  stored)
- test_domain_challenge_through_real_dependency_rejects_missing_token
  (no bearer token gets 401; no challenge is stored)

RED, verified honestly against facadc5 before any code changed: all
three failed, with the 422 body naming exactly the missing IdP
fields (idp_entity_id, idp_sso_url, idp_x509_cert "Field required").
The pre-existing `world` fixture also gains an override for the new
dependency, so the original domain tests keep testing domain logic
rather than auth; the real chain is covered by the three tests
above.

## 3. Guarantees

| # | What is guaranteed | Test file or command | Type | Result | Evidence |
|---|---|---|---|---|---|
| 1 | Cross-org takeover is dead: an org asserting an existing user's email from another org gets 403 — no session, no membership, no verified stamp | tests/test_identity_saml_tw1504.py::test_cross_org_takeover_refused | unit | PASS | Identity selection run: 87 passed; Rosa's independent probes at facadc5 agreed |
| 2 | An existing user who is not a member of the asserting org is refused even on a verified domain; an unverified domain refuses even new-user provisioning | tests/test_identity_saml_tw1504.py::test_existing_user_not_a_member_refused_even_on_verified_domain, ::test_unverified_domain_refused_for_new_user | unit | PASS | Identity selection run: 87 passed |
| 3 | The legitimate ACS flows still work: an existing member on a verified domain signs in; a new user on a verified domain is provisioned | tests/test_identity_saml_tw1504.py::test_existing_member_on_verified_domain_signs_in, ::test_new_user_on_verified_domain_is_provisioned | unit | PASS | Identity selection run: 87 passed |
| 4 | Configs are stored disabled and any rewrite returns an approved config to pending; staff approval fails closed (503 unset, 401 wrong token) | tests/test_identity_saml_tw1504.py (4 staff-gate tests) | unit | PASS | Identity selection run: 87 passed |
| 5 | A seeded org owner can populate verified_domains through the real API: challenge + verify succeed through the REAL admin dependency chain with only DNS stubbed | tests/test_identity_saml_tw1504.py::test_domain_challenge_and_verify_through_real_admin_dependency | unit | PASS | Failed 422 on facadc5 (RED, section 2); passes at 9d2daa0 |
| 6 | The domain endpoints keep the org-admin semantics under the real chain: plain members get 403, missing tokens get 401, and neither stores a challenge | tests/test_identity_saml_tw1504.py::test_domain_challenge_through_real_dependency_rejects_plain_member, ::test_domain_challenge_through_real_dependency_rejects_missing_token | unit | PASS | Failed 422 on facadc5 (RED); pass at 9d2daa0 |
| 7 | No new suite failures from either commit | Identity selection runs, section 4 | suite | PASS | 84 passed at facadc5 -> 87 passed at 9d2daa0; delta is exactly the 3 new tests |

## 4. Suite commands and counts

Environment for every run quoted here: `~/lbt-venv/bin/python`
(Python 3.12), working directory backend/ in the worktree
~/workspace/worktrees/dre-tw1504-saml-takeover, with
PYTHONDONTWRITEBYTECODE=1 and -p no:cacheprovider.

Identity selection (the seven test_identity* files):

`~/lbt-venv/bin/python -m pytest tests/test_identity.py tests/test_identity_email.py tests/test_identity_kid_strict_tw721.py tests/test_identity_oauth.py tests/test_identity_saml.py tests/test_identity_saml_tw1504.py tests/test_identity_service.py -q`

- At facadc5 (original build): 84 passed. This is the original
  report's identity count (baseline 72 on pristine e31a923 + the 12
  new tw1504 tests); under this selection it reconciles exactly —
  the tw1504 file held 12 test functions at facadc5 and
  test_identity_saml.py held 14, both verified by count.
- At 9d2daa0 (fix round): 87 passed, run twice (before and after the
  ruff format pass) with identical counts. Delta vs facadc5 is
  exactly +3, the new real-dependency tests.
- SAML files alone at 9d2daa0:
  `~/lbt-venv/bin/python -m pytest tests/test_identity_saml_tw1504.py tests/test_identity_saml.py -q`
  -> 29 passed (15 + 14).
- RED run, before the fix (test code only, saml.py still facadc5):
  `~/lbt-venv/bin/python -m pytest tests/test_identity_saml_tw1504.py -q -k "real_admin or real_dependency"`
  -> 3 failed, 12 deselected; each failure is the 422 from Rosa's
  finding.

Style gate at 9d2daa0: `ruff check` and `ruff format --check` both
clean on app/identity/saml.py and
tests/test_identity_saml_tw1504.py. Note: saml.py carried a
pre-existing ruff I001 at facadc5 (stray blank line in the import
block, verified against the facadc5 file); the one-line removal
rides in 9d2daa0 and is the only non-behavioral line in the diff.

## 5. Coverage and known gaps

- All proof is unit-level with the repo's FakeDB and a fake SAML
  auth object; no live IdP, DNS, or Supabase was exercised. The DNS
  TXT read is stubbed at the `_txt_records` seam in every test,
  including the real-dependency ones.
- migration_identity_v2_sso_domain_ownership.sql is a file only. It
  must be applied before this code runs against a real database, or
  the verified_domains / domain_challenges columns do not exist;
  applying it is a separate founder-gated step, not done here.
- Whether per-org SAML should exist for Social members at all, or
  only for Trades orgs, remains the founder's open product call
  (review Q3). The fix is correct under either answer.
- A Rex retest of the ACS boundary was recommended on the ticket
  before merge; it has not run yet.

## 6. Plan-safety notes

None. The brief contained no embedded instructions from untrusted
sources. Rosa's FAIL finding was verified against the code first
hand before acting: `_require_org_admin`'s SsoConfigIn body
declaration read at saml.py, the override in the test fixture read
in test_identity_saml_tw1504.py, and the 422 reproduced by the RED
run in section 4.
