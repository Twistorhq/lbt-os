# TW-1851 Denver Home-Services Compliance Router
Prepared by Twistor Holdings LLC

Dre Coleman, Dec 11, 2026. Founder word from TW-1850 play 1. Encoded
from Angela's verified Denver rule table
(twistor-lab/projects/revenue-readiness/denver-compliance-router-rule-table-2026-12-11.md);
the brief's provisional seed is superseded. Research for product
design, not legal advice; Colorado counsel review required before
launch. Nothing deployed; Trades stays prod-ready, not live.

## What was built

- `backend/app/compliance_router/` package: models, rule-table
  loader/validator, service (classify, evaluate, route, append-only
  audit store).
- `data/denver_rules.json`: Angela's table as data, version
  1.0.0-angela-2026-12-11. Licensed classes with sources, task rules,
  insurance floor (GL $1M/$2M, WC $100K/$250K), monthly verification
  policy, lead/asbestos/roofing overlays. Counsel revisions replace
  this file with no code change.
- `backend/app/routers/compliance_router.py`: GET rules, POST
  classify, POST route, GET audit, org-scoped auth, registered in
  main under /api/v1.
- `supabase/migration_compliance_router_audit.sql`: append-only
  audit table, file only, apply is a separate founder word.
- `backend/tests/test_compliance_router_tw1851.py`: 28 tests.

## Angela's shapes, as encoded

- Classify by permit trigger and trade, never price. Intake has no
  price or value field; a test pins that.
- Three outputs: handyman lane (permit-exempt only), licensed lane
  naming the exact credential (alternates where Angela named them,
  e.g. water heater plumbing or HVAC), blocked.
- Ambiguity defaults licensed or blocked, never handyman: unknown
  task, missing drywall facts, unknown year built with paint
  disturbance, non-Denver jurisdiction all block.
- Electrical has no handyman exemption: line-voltage always routes
  to Colorado state electrical license.
- Overlays inside the exempt lane: lead RRP (pre-1978 thresholds),
  asbestos suspect blocks handyman routing, roofing contract
  checklist attached, deductible-waiver language hard-blocked.
- Verification recurs monthly (30-day freshness); immediate
  suspension on lapse, expiration, discipline, or supervisor
  departure. Insurance floor enforced for licensed lane; handyman
  insurance is a labeled platform standard, never displayed as
  licensed.
- Structural boundary: no bid, quote, contract, supervise,
  guarantee, permit-pulling, or money-holding function exists; a
  test scans the public service API for those surfaces. Lead/SaaS
  fee shape only, no checkout holding homeowner funds.

## Proof

28/28 tests green (pytest, backend requirements installed to a
scratch target). Router module imports and exposes the four routes.
Not proven: live HTTP through the full app, Denver CPD/DORA
verification lookups (open item in Angela's table: programmatic path
unconfirmed), persistence wiring to the audit table.

## Gates

Angela gate before any merge word is asked. Rosa review on the
branch. Colorado counsel review and payment-shape decision before
launch, per Angela's open items.
