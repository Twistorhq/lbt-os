# TW-1861 Trades readiness, verified Dec 13, 2026

Prepared by Twistor Holdings LLC

Founder focus Dec 13, 2026: Twistor Trades end-to-end working,
website current, ready to make money in the new year.

## Verified state (first-hand, Dec 13, 2026)

- origin/main `b9b4f60`: compliance router merged Dec 11, 2026.
- Backend prod-ready merges landed Nov 24, 2026 (TW-1322).
- `twistor-trades-backend.fly.dev/health` does not resolve: no Fly
  app, nothing deployed, no paying shop can sign up today.
- twistor.co and twistor.co/trades/ serve 200; offers.json lists
  Trades Money-Leak Audit $500 credited and Trades tiers, contact
  by email, no checkout on site.
- Compliance audit log was in-memory only. TW-1861 wires Supabase
  persistence in production (append failures raise), in-memory
  elsewhere. Tests: 50 passed (3 new + 47 router).

## Gaps to a paying HVAC shop, end to end

1. Deploy: Fly app creation, 10 secrets + 4 config values, deploy,
   /health smoke (docs/deploy-package-tw1322.md section 3).
2. Database: Supabase schema + migrations applied, incl. TW-710
   RLS and migration_compliance_router_audit.sql.
3. Auth: Clerk app confirmed, JWT audience + webhook secret.
4. Billing: Stripe products $299/$499, webhook endpoint, live keys.
5. Frontend hosting: production origin decided, VITE_API_URL and
   VITE_CLERK_PUBLISHABLE_KEY set, CORS/FRONTEND_URL matched.
6. Compliance gates: Colorado counsel review, payment-shape
   decision (lead/SaaS fees, never homeowner money), CPD/DORA
   programmatic license verification wiring, platform liability
   insurance.
7. Known-red CI frozen-clock test masks real failures; fix before
   launch merges stack.
8. Proof: one real signup to trial to first lead to paid checkout
   from outside, browser-shaped, before outreach.

## Founder steps, exact taps

1. Supabase dashboard, Trades project, SQL Editor: apply schema,
   rls_policies, migration_*.sql in order, TW-710, compliance audit.
2. Clerk dashboard: confirm app, copy JWT audience + webhook secret
   into secure entry only.
3. Stripe dashboard: create Trades Starter $299 and Pro $499
   recurring prices, webhook to
   https://twistor-trades-backend.fly.dev/api/stripe/billing/webhook
   with the four subscription/checkout events.
4. Terminal, one line at a time, from lbt-os/backend:
   flyctl launch --no-deploy
   flyctl secrets set (names in deploy package section 2)
   flyctl deploy
5. Say the deploy word and the counsel/payment-shape calls; merge
   word for dre/tw-1861-trades-readiness after Rosa gate.
