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
  policy, lead/asbestos/roofing overlays, and the dynamic-branch
  thresholds and credential names (dynamic_rules). Counsel revisions
  to those values replace this file with no code change; a new task
  shape or new routing logic still needs code.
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

## Angela HOLD fix round (Dec 11, 2026)

All seven probe-confirmed holds fixed, each with a probe-case test;
39/39 tests green, ruff check and format clean. Rule table bumped
to 1.1.0-angela-2026-12-11.

1. Structural class follows building type/height (C residential,
   B2/B/A by high-rise status and highest floor); unknown building
   facts on multifamily/commercial block. No default Class C.
2. Demolition: Class B only at 30 ft or less; over 30 ft or height
   unknown requires Class A.
3. Refrigerant circuit encodes the mechanical license as an
   additional-required credential slot in the rule data
   (additional_credentials), property-gated, not a note.
4. Anti-splitting aggregation per property/project: drywall sq ft
   and paint disturbance aggregate across the intake's tasks
   (20+20 drywall and 4+4 pre-1978 paint probes now licensed/RRP).
5. Unknown year built with window replacement or painted-surface
   demolition blocks (lead ambiguity), including in mixed jobs.
6. HVAC-residential property-gated (multifamily/commercial block);
   residential-only credentials are stripped from alternates and
   additional slots on non-residential property.
7. Credential evidence requires license number, expiration, and
   supervisor of record; EPA 608 type modeled and matched to
   equipment class (universal satisfies any, unknown equipment
   requires universal); RRP certified renovator of record required.

Completeness nits addressed where the table names the credential:
new dishwasher/water softener/backflow/new fixture location
(plumbing), boiler, refrigeration system (Class B residential
5 tons or less, else A), HVAC commercial, low-voltage access/signal,
specialty siding/masonry/concrete-foundations/fence/deck/insulation,
small accessory/fence/deck exempt lane gated on the 130.3
size-limit fact (unknown blocks, over limits licensed specialty).
Asbestos suspect material now routes to the licensed Colorado
Regulation No. 8 certified inspection/abatement lane instead of
blocking every lane; handyman routing stays blocked.

Ready for Angela re-gate, then Rosa. Nothing deployed, no merge
word asked. Colorado counsel and payment-shape decisions remain
pre-launch.

## Rosa HOLD fix round (Dec 11, 2026)

All three probe-confirmed holds and four nits fixed, each with a
probe-case test; 47/47 tests green, ruff check and format clean.
Rule table bumped to 1.2.0-angela-2026-12-11 (dynamic_rules added,
values unchanged from Angela's table).

1. Future-dated verification: freshness now has a lower bound
   (0 <= age <= interval). A credential verified +1 day or +10
   years out is suspended until rechecked, never eligible; future-
   dated insurance verification likewise fails both lanes.
2. Insurance expiry evidence: a certificate with no expires_on
   fails the licensed floor (and the handyman platform standard),
   same evidence rule as credentials.
3. Audit immutability: AuditStore deep-copies records on append
   and on list, so no caller-held reference (list result, append
   return, routing result, original record) can mutate stored
   history. Append-only interface, now immutable records.

Nits: dynamic thresholds and credential names moved into rule data
(dynamic_rules: drywall/demolition/refrigeration/structural
thresholds, class names, property-scope credential lists, EPA 608 /
RRP / asbestos credential names, lead year; small-structure
over-limit credential/specialty on the task rules), validated at
load; evidence claim corrected above. Duplicate credentials
decided: one usable copy satisfies a slot and an expired duplicate
beside it does not suspend, either order, alternates included;
expired copies only still suspend. Suspension is decided by a
structured reason flag on each problem, never message substring
(test: a credential named "suspended-..." with a non-suspending
problem does not suspend). Negative and zero audit limits return
empty, clamped in the router as well.

Ready for Rosa re-gate. Nothing deployed, no merge word asked.
Colorado counsel and payment-shape decisions remain pre-launch.
