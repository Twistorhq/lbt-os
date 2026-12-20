# Twistor Trades: from these branches to a paying shop

Prepared by Twistor Holdings LLC

Code can finish everything above the line below. Every step under it is a founder step: a dashboard, an account, a secret, or a merge word. Nothing here has been run against a real project.

## The line

Code stops at: draft PRs open, migrations written and ordered, config names documented, health and readiness endpoints in place, Stripe checkout code calling `STRIPE_PRICE_TRADES_STARTER` and `STRIPE_PRICE_TRADES_PRO`. Code cannot create the Stripe products, hold the keys, register the webhook, create the Fly app, set secrets, or apply SQL.

## Founder steps, in order

1. **Gate and merge.** Rosa gates the Trades draft PRs; founder gives the merge word per PR. Suggested order: platform boundary and compliance persistence, deploy readiness, shop map API, shop map UI, lead intake. When a PR that adds a `supabase/*.sql` file merges after the deploy readiness PR, add its filename to `supabase/MIGRATION_ORDER.txt` (CI fails until it is listed).
2. **Supabase project.** Create it (free tier). Apply every file in `supabase/MIGRATION_ORDER.txt`, top to bottom, once, in the SQL editor. Run the TW-710 verification queries in `docs/deploy-package-tw1322.md` section 4.
3. **Stripe (test mode first).** Create two recurring monthly prices: Trades Starter $299, Trades Pro $499. Decide how the $500 Money-Leak Audit credit is applied (a one-time Stripe coupon or a manual credit; founder and counsel call). Register the webhook to `https://<fly host>/api/stripe/billing/webhook`.
4. **Clerk.** Production instance, JWT audience set, allowed origin for the frontend.
5. **Fly.** `flyctl launch --no-deploy` for `twistor-trades-backend` (see `backend/fly.toml`). Set every secret in `docs/trades-env.md` "Required at boot" and "Required when APP_ENV=production", plus `FRONTEND_URL`, `CORS_ORIGINS`, `TRUSTED_HOSTS`. Deploy. Check `GET /health` (liveness) and `GET /health/ready` (database and compliance rules) both answer 200.
6. **Frontend.** Set the GitHub Actions repo variable `VITE_API_URL` to the Fly address and run the Pages deploy workflow.
7. **First shop, test mode.** Sign up, onboard as HVAC, start the 14-day trial on Starter with a Stripe test card, create a website form key on Follow-ups, post one test lead through it, see it on Follow-ups after 15 minutes, mark it contacted, see it on the Shop Map once it has a location.
8. **Switch Stripe to live** and repeat step 7 with a real card on the founder's own shop before the first customer.

## Open decisions that block nothing in code

- Map tiles: the Shop Map uses OpenStreetMap's public tiles, whose policy does not cover heavy commercial traffic. Before scale, pick a self-hosted or free-tier tile source.
- Geocoding: records only show on the map with stored coordinates. A keyless option is the US Census geocoder; wiring it is a follow-up.
- Follow-up sending: the queue drafts messages and sends nothing. Twilio and Resend are paid; pick a provider (or keep owner-sent) before turning on automatic sends.
