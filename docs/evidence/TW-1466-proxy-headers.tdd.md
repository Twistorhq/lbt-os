# TW-1466 TDD Evidence: Twilio webhooks behind the Fly proxy

Prepared by Twistor Holdings LLC

## 1. Source

Ticket TW-1466, from the Claude Code Phase 1 cold review of Twistor
Trades (finding T1, Major): uvicorn trusts X-Forwarded-* only from
127.0.0.1 and the repo sets no FORWARDED_ALLOW_IPS, so behind Fly's TLS
proxy `request.url` is http while Twilio signs the https URL and every
Twilio webhook (routers/calls.py voice, SMS, AI answering) returns 401.
The same posture keys slowapi IP limits on the proxy address, one shared
bucket for all users.

## 2. Task report

Fix chosen: the Dockerfile option from the brief, not the
configured-public-base-URL option. One line in the only uvicorn
invocation in the repo (backend/Dockerfile CMD): add `--proxy-headers
--forwarded-allow-ips=*`. Fly is the only ingress, so trusting its
forwarded headers is safe, and uvicorn's proxy handling rewrites both
the request scheme (signature validation) and the client address
(slowapi's `get_remote_address` key) from the forwarded headers. The
base-URL alternative would have fixed only the signature path and left
the shared rate-limit bucket in place.

Tests first (prove-it), in backend/tests/test_missed_call.py, new class
ProxyHeadersTests:

- Control: sign the https URL, post over http with
  X-Forwarded-Proto: https against the bare app. Result before and
  after the fix: 401, no call log written. This is the production bug,
  reproduced in-process.
- Regression: the same delivery against the app wrapped in uvicorn's
  ProxyHeadersMiddleware with trusted_hosts="*" (the in-process form of
  the Dockerfile flags). Result: 200, one call log written.
- Deployment-config guard: read backend/Dockerfile and assert the CMD
  carries --proxy-headers and --forwarded-allow-ips.

Validation commands and outcomes:

- RED (tests committed before the fix, f72f3a6):
  `pytest tests/test_missed_call.py::ProxyHeadersTests -q`
  → 1 failed, 2 passed. The failure is the Dockerfile guard
  (AssertionError: '--proxy-headers' not found in the CMD).
- GREEN (fix committed, 7cfad88):
  `pytest tests/test_missed_call.py tests/test_outbound_calls.py -q`
  → 69 passed, 1 failed. The one failure is
  MissedCallTests::test_missed_view_masks_numbers, the TW-1469 date
  fixture that is red on main itself; not this branch's scope and not
  caused by this change (this branch changes no app code and no
  existing fixture).
- `ruff check tests/test_missed_call.py` → all checks passed.

## 3. Guarantees

| # | What is guaranteed | Test file or command | Type | Result | Evidence |
|---|---|---|---|---|---|
| 1 | An https-signed Twilio voice webhook delivered over http with X-Forwarded-Proto: https is rejected 401 when forwarded headers are not trusted (the bug) | tests/test_missed_call.py::ProxyHeadersTests::test_https_signed_webhook_401_without_proxy_trust | unit | PASS (before and after) | Combined run above |
| 2 | The same delivery validates and lands (200, call log written) under the production proxy posture | tests/test_missed_call.py::ProxyHeadersTests::test_https_signed_webhook_accepted_with_proxy_trust | unit | PASS | Combined run above |
| 3 | The deployed uvicorn CMD trusts forwarded headers, so the production posture matches guarantee 2 | tests/test_missed_call.py::ProxyHeadersTests::test_dockerfile_trusts_forwarded_headers | RED | FAIL before fix, PASS after | RED run and GREEN run above |
| 4 | No regressions in the calls/webhook surface | pytest tests/test_missed_call.py tests/test_outbound_calls.py | unit | 69 passed, 1 pre-existing TW-1469 failure | GREEN run above |

## 4. Coverage and known gaps

- The fix is deployment configuration; there is no app-code change to
  cover. The three webhooks in routers/calls.py share the one
  `str(request.url)` validation pattern, and the voice webhook stands
  in for all three in the tests.
- The full backend suite was run on the sibling TW-1469 branch (same
  base commit); this branch's full-suite result is reported on the
  ticket. Any failure beyond the known date fixtures and
  sandbox-environment items is this branch's to answer for; none is
  expected, as the diff touches only the Dockerfile and one test file.
- Production behavior on Fly itself is not verified here (no deploy in
  scope). The review's open question stands: if FORWARDED_ALLOW_IPS is
  already set in Fly secrets, this change is belt-and-braces; the repo
  now carries the correct posture either way.
- ruff format --check flags tests/test_missed_call.py wholesale, as it
  does 107 files on main (review finding T6, a separate ticket). The
  added test class follows the file's existing style; no whole-file
  reformat was folded into this ticket.

## 5. Plan-safety notes

None. The brief contained no embedded instructions from untrusted
sources; the review findings were treated as data and each was
verified against the code before acting (Dockerfile CMD read first
hand; the three `str(request.url)` validation sites confirmed in
routers/calls.py; limiter key function confirmed in app/limiter.py).
