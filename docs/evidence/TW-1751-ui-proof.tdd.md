# TW-1751 — Trades UI-path form proof (Sofia lane)

Prepared by Twistor Holdings LLC.

Base: lbt-os main `2685968`. Branch: `sofia/tw-1751-ui-proof`.
Scope: Twistor Trades surfaces a shop owner or their customer touches.
Prod-ready, NOT live. Nothing deployed.

## Baseline finding

`git diff c6a1e4f..2685968` (Nov 24 TW-1322 frontend merge → today):
**zero changes under `frontend/src/`** — the only frontend change is
`frontend/index.html` meta/OG tags. All backend movement since Nov 24
(Social, TW-1475 trades_sms, TW-1750 notify) touches no Trades API shape
the frontend consumes (messaging.py change is bot-context PII stripping
only; config.py is a comment move). Regression risk was therefore
contract drift, and none was found.

## Method

Same as TW-1322: component-level UI-path tests (real page components,
real React Query mutation flow, mocked `lib/api` transport) for every
form's success + forced-failure paths, plus a locally served production
build checked with agent-eyes at 1440/390. Store + readback means: the
mutation resolves, the list query refetches, and the new record renders
in the page. Error proof means: the mutation rejects with a backend
detail, the detail renders, and the typed input is still in the form.

## Results (form by form)

| Form | Store+readback | Error visible + input kept |
|---|---|---|
| Onboarding org create | mutation→navigate (TW-1322 trace; Dre owns HTTP proof) | YES — new test |
| Onboarding demo bootstrap | same | YES — new test |
| Onboarding F8 duplicate-workspace guard | n/a | YES — new test re-pins guard |
| Leads modal (+ convert) | TW-1322 tests | YES — TW-1322 tests, still green |
| Customers modal | YES — new test | YES — new test |
| Sales modal | YES — new test | YES — new test |
| Expenses modal | YES — new test | YES — new test |
| Messages channel create | TW-1322 tests | YES — TW-1322 tests, still green |
| Messages send | YES — new test (message renders after refetch) | YES — new test (notice + draft kept) |
| Messages upload | pending-file renders on success (code) | YES — new test (failed file named) |
| Connections manual credentials | overview refetch on success (code) | YES — new test (detail + key kept) |
| Connections CSV import | YES — new test (imported count renders) | YES — new test (detail + file kept) |
| Connections OAuth start | redirect on success (code) | YES — code (detail / not-configured copy) |
| Billing checkout entry | redirect on success (code) | YES — new test (detail, exactly one alert after fix) |
| Billing portal entry | redirect on success (code) | YES — new test (role=alert + detail) |
| Billing return banner | TW-1322 tests x3 | YES — TW-1322 tests, still green |
| Admin PlanEditor | TW-1322 code-verified | YES — rollback + inline error intact in code |
| BI dashboard create | code (house pattern) | YES — formError renders detail, form kept |
| Dashboard demo reseed/clear | code | YES — reseed error renders detail |
| Sample mode (/app signed out) | n/a | Writes blocked with SAMPLE_WRITE_BLOCKED + sign-in bounce handler + funnel event — unit-proven (sampleMode.test.js, 9 tests, green) |

## TW-1322 F1–F8 regression verdict

All eight fixes intact and behaving on 2685968: F1 role=alert blocks in
all four CRUD modals; F2 NewChannelModal error state; F3 isPending in
guard/button/spinner (React Query v5); F4 banner success only on
verified session, "Payment received" = 0 hits in source and bundle,
"Activating your plan…" present; F5 RequireAuth error panel + Retry;
F6 port-8002 copy = 0 hits in source and bundle; F7 PlanEditor rollback;
F8 Onboarding live-workspace guard. The Nov 390px marketing overflow
fix also holds (agent-eyes: no overflow at 390).

## Fixes landed on this branch

1. LOW — Billing checkout error duplicated: the shared checkout
   mutation rendered its error inside BOTH plan cards. Now renders once,
   under the clicked plan (`checkout.variables === plan.key`), with
   role=alert. Test updated to assert exactly one alert.
2. LOW (a11y) — Onboarding Business Name / City labels had no
   htmlFor/id association. Added; the onboarding test now finds the
   input by label.

## Nits documented, not fixed (not forms; no input can be lost)

- Messages file download / XLSX export swallow failures (`catch {}`):
  a failed download is silent. Read-path actions, no typed input lost.
- BI toggle-public / issue-embed / sync-connector mutations have no
  error rendering. Action buttons, not forms.
- Tenor GIF search failure is silent by design (read-only picker).

## Gate evidence

- Full frontend suite: **222/222 green, 31 files** (205 baseline from
  Nov 24 + 17 new TW-1751 tests). First run in this sandbox hit ENOSPC
  from the 512 MB /tmp tmpfs (3 suites failed to write, 0 assertion
  failures); re-run with TMPDIR on disk: fully green.
- Build: `vite build` green with a format-valid dummy Clerk key;
  bundle string checks above.
- Agent-eyes (local preview, plan /, /sign-in, /sign-up, /app at
  1440+390), run before and after the fixes: zero layout, overflow,
  motion, or console findings. Only findings are /api/v1 500s because
  no backend runs behind the local preview proxy — Dre's lane owns the
  live-stack proof; identical environmental note to Nov 24.

## Honest limits

- Clerk-hosted sign-in/sign-up cannot be exercised without live Clerk;
  Clerk owns those forms. Authed /app surfaces likewise cannot be run
  end-to-end in a real browser here (Clerk JS cannot load from the
  dummy host, so sample mode — which keys off Clerk's isLoaded — also
  cannot be browser-proven locally; its write-block is unit-proven).
  No E2E is claimed that was not run.
- There is no separate Settings page in the SPA; settings-shaped
  surfaces are Admin (PlanEditor), Billing, and Connections, all covered
  above.
- HTTP-level persistence (real backend + DB readback) is Dre's TW-1751
  lane; this lane proves the UI path up to and from the API boundary.
