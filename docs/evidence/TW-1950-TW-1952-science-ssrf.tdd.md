# TDD Evidence: TW-1950 science org binding + TW-1952 strategy SSRF redirects

**Prepared by Twistor Holdings LLC**

Branch: `dre/tw1950-science-ssrf` from `origin/main` @ 54e2ef0 (fetched
2026-12-18; main checkout was 69 behind and left untouched).
Founder word: "Maybe all" — branch-only. No merge, deploy, production
change, or migration apply in this lane.

## Findings re-verified on origin/main (not the stale checkout)

- TW-1937 finding 2 CONFIRMED: `carbon/router.py:443-444`
  `_org_id(x_org_id) -> x_org_id or "unscoped"` fed the subscription gate
  and toll metering. Same pattern in `subseasonal/router.py:311` and
  `crop_climate/router.py` `_gate(store, x_org_id)` — all three lanes fixed
  (same vuln class; fixing carbon alone would leave the hole open).
- TW-1937 finding 7 CONFIRMED: `backend/app/services/strategy.py:109,160`
  `follow_redirects=True`; `_assert_safe_url` ran only on the initial URL
  (and only checked one resolved address via `gethostbyname`);
  `_ddg_search` had no validation at all.

## TW-1950 fix: credential bound to org

- `science/auth.py`: new `require_science_read_key(x_api_key, db, lane,
  x_org_id=None) -> (key, org_id)`. Org comes from `sci_api_keys.org_id`
  only. Accepted scopes: `science:{lane}:read`, `science:{lane}:write`
  (write implies read), `science:*:read`, `science:*:write`. Missing/
  unknown/revoked key 401; wrong-lane scope 403; key with no org binding
  403 (fail closed, never "unscoped" serving); `X-Org-Id` present but not
  equal to the binding 403. Per-key rate limit enforced as before.
- `org_id_for_key(key, x_org_id, fallback)`: mutation toll org likewise
  comes from the binding; lab-only keys (no binding) meter to the lane
  fallback, never to a header-supplied org; mismatch 403.
- carbon / subseasonal / crop_climate: every paywalled read + Excel
  download now requires the org-bound key before the subscription gate;
  crop_climate gates now run before any data access (dataset/query/
  provenance previously touched the store first).
- Migration FILE only: `supabase/migration_sci_api_keys_org_binding_tw1950.sql`
  adds `sci_api_keys.org_id uuid REFERENCES organizations(id)`. NOT applied.
  Rollout order in the file header: apply migration, backfill bindings for
  read keys, then deploy code — otherwise unbound read keys fail 403
  (intended fail-closed, but a client-visible break if sequenced wrong).

Residuals flagged, NOT silently expanded (Rosa/Rex call):
- electrocatalysis / high_tc / pfas reads are open (rate-limit only, no
  credential, no subscription gate); turbulence reads require Clerk auth
  (`get_auth`, org server-resolved) but have no subscription gate. If the
  paywall doctrine is "everything paywalled", those lanes are the next
  ticket, with their own client-impact call.
- Clerk-JWT read access (turbulence pattern) was not added to the three
  fixed lanes; the science API credential is the org-bound API key. A
  browser client would need that lane added deliberately.

## TW-1952 fix: redirect revalidation (flows-guard pattern)

- `_assert_safe_url` now mirrors `flows/executor.py _safe_webhook_host`:
  `getaddrinfo` and EVERY resolved address must be public
  (private/loopback/link-local/multicast/reserved/unspecified + the
  explicit network list incl. CGNAT 100.64/10). Embedded URL credentials
  refused. Encoded IP hostnames (0x7f.0.0.1, 2130706433) resolve through
  getaddrinfo and are rejected on the resolved address.
- `_guarded_request`: `follow_redirects=False`; each hop is urljoin-
  resolved (relative + scheme-relative handled), https->http downgrade
  refused, target revalidated before it is requested, cap 5 hops.
  301/302/303 POST->GET semantics preserved. Used by both
  `_fetch_page_text` and `_ddg_search`.
- Residual (documented in code): DNS-rebinding TOCTOU between validation
  and connect remains, same as the flows guard; closing it needs
  connect-to-validated-IP with Host/SNI pinning. Headers forwarded across
  hops carry no credentials (UA/Accept/Content-Type only); a 307/308 DDG
  hop would re-send the search query to a validated public target.

## RED -> GREEN

- RED: new suites failed pre-fix (science: `require_science_read_key`
  missing, X-Org-Id alone served 200 per existing tests; SSRF: 8 failed /
  6 passed incl. mixed-DNS and embedded-credential cases).
- GREEN: `test_tw1950_science_org_binding.py` +
  `test_tw1952_strategy_ssrf.py` (36 tests) pass; affected suites
  carbon + subseasonal + crop_climate + new = 137 passed;
  electro/high_tc/pfas/turbulence = 126 passed;
  science ingest/paywall/rate-limit + flows executor = 102 passed.
  Existing subseasonal/crop tests updated to the credential contract
  (401 no credential, 403 header mismatch, 402 inactive subscription).
- `ruff check` clean on all edited files (CI bar). `ruff format --check`
  clean on new tests + auth.py; the router/strategy files were not
  format-clean on origin/main and were deliberately not whole-file
  reformatted (diff hygiene for Rosa).

## Gates still owed

Rosa review + Rex retest, founder merge word for this branch, migration
apply + key backfill sequencing (founder-only), deploy word. Nothing here
is merged, deployed, or applied.
