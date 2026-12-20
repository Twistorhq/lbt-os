# Twistor Trades backend environment

Prepared by Twistor Holdings LLC

Every setting the backend reads (`backend/app/config.py`, class `Settings`), by name only. Values live in Fly secrets (secret) or Fly `[env]` / `flyctl secrets` (config). Never put a value in this file, a ticket, or chat. `backend/tests/test_env_doc.py` fails when a setting is added to `Settings` and not listed here.

## Required at boot

The app refuses to start without these.

| Name | Kind |
|---|---|
| `SUPABASE_URL` | config |
| `SUPABASE_SERVICE_KEY` | secret |
| `CLERK_SECRET_KEY` | secret |
| `CLERK_PUBLISHABLE_KEY` | secret |
| `CLERK_WEBHOOK_SECRET` | secret |
| `STRIPE_SECRET_KEY` | secret |
| `STRIPE_WEBHOOK_SECRET` | secret |
| `STRIPE_PRICE_TRADES_STARTER` | config |
| `STRIPE_PRICE_TRADES_PRO` | config |

## Required when `APP_ENV=production`

Checked in `Settings.model_post_init` and `trusted_hosts_list`: the app refuses to start in production without them.

| Name | Rule |
|---|---|
| `CLERK_JWT_AUDIENCE` | Must be set (unless `CLERK_REQUIRE_AUDIENCE_IN_PRODUCTION=false`, an accepted risk) |
| `STRIPE_SECRET_KEY` | Starts with `sk_` |
| `STRIPE_WEBHOOK_SECRET` | Starts with `whsec_` |
| `STRIPE_PRICE_TRADES_STARTER` | Recurring Stripe Price ID for $299/mo, starts with `price_` |
| `STRIPE_PRICE_TRADES_PRO` | Recurring Stripe Price ID for $499/mo, starts with `price_` |
| `TRUSTED_HOSTS` | Comma list including the Fly hostname |

## Set for a working Trades deploy (not enforced at boot)

| Name | Why |
|---|---|
| `FRONTEND_URL` | Checkout return links; include the `/lbt-os` path if the app is served under it |
| `CORS_ORIGINS` | The frontend origin; the public lead intake path has its own open CORS |
| `COMPLIANCE_AUDIT_BACKEND` | Leave unset: production persists the compliance audit. `memory` only for local work |

Frontend build (GitHub Actions repo variable, not a secret): `VITE_API_URL`, the public backend address, no trailing slash.

## Optional

Unset or default is safe; each feature that needs one stays off or fails closed without it.

| Name | Kind | Default |
|---|---|---|
| `LLM_PROVIDER` | config | `'ollama'` |
| `OPENAI_API_KEY` | secret | unset |
| `OPENAI_MODEL` | config | `'gpt-4o-mini'` |
| `OPENAI_PREMIUM_MODEL` | config | `'gpt-4o'` |
| `OLLAMA_BASE_URL` | config | `'http://localhost:11434'` |
| `OLLAMA_MODEL` | config | `'llama3.2'` |
| `STRIPE_PRICE_BASIC` | config | `'legacy-grandfathered'` |
| `STRIPE_PRICE_PRO` | config | `'legacy-grandfathered'` |
| `STRIPE_PRICE_PREMIUM` | config | `'legacy-grandfathered'` |
| `APP_ENV` | config | `'development'` |
| `FRONTEND_URL` | config | `'http://localhost:5173'` |
| `CORS_ORIGINS` | config | `''` |
| `TRUSTED_HOSTS` | config | `''` |
| `OWNER_EMAILS` | config | `''` |
| `API_SECRET` | secret | unset |
| `DEMO_ALLOW_UNLIMITED_AUDITS` | config | `False` |
| `AUDIT_RATE_LIMIT` | config | `'5/hour'` |
| `ADMIN_USER_IDS` | config | `''` |
| `CLERK_JWT_AUDIENCE` | config | `None` |
| `CLERK_REQUIRE_AUDIENCE_IN_PRODUCTION` | config | `True` |
| `RESEND_API_KEY` | secret | unset |
| `FROM_EMAIL` | config | `'LBT OS <noreply@lbt-os.com>'` |
| `IDENTITY_FROM_EMAIL` | config | `'Twistor <noreply@twistor.co>'` |
| `IDENTITY_MAGIC_LINK_PATH` | config | `'/auth/magic-link'` |
| `IDENTITY_PUBLIC_API_URL` | config | `'http://localhost:8000'` |
| `TWILIO_ACCOUNT_SID` | secret | unset |
| `TWILIO_AUTH_TOKEN` | secret | unset |
| `TWILIO_FROM_NUMBER` | config | `None` |
| `TWILIO_10DLC_CONFIGURED` | config | `False` |
| `FLOWS_TICK_KEY` | secret | unset |
| `AGENT_EMAIL_DOMAIN` | config | `'agents.twistor.co'` |
| `AGENT_INBOUND_WEBHOOK_SECRET` | secret | unset |
| `PHONE_AUTOMATION_ENABLED` | config | `False` |
| `PHONE_AUTOMATION_MAX_ROUNDS` | config | `2` |
| `OPENAI_REALTIME_MODEL` | config | `'gpt-realtime'` |
| `PHONE_AUTOMATION_VOICE_STREAM_URL` | config | `None` |
| `PHONE_PROVIDER` | config | `'fonoster'` |
| `FONOSTER_API_ENDPOINT` | config | `None` |
| `FONOSTER_ACCESS_KEY_ID` | secret | unset |
| `FONOSTER_ACCESS_KEY_SECRET` | secret | unset |
| `FONOSTER_FROM_NUMBER` | config | `None` |
| `FONOSTER_AUTOPILOT_APP_REF` | config | `None` |
| `OUTBOUND_CALLS_ENABLED` | config | `False` |
| `OUTBOUND_TEST_MODE` | config | `True` |
| `OUTBOUND_TEST_NUMBERS` | config | `''` |
| `OUTBOUND_CALLER_ID` | config | `None` |
| `OUTBOUND_CNAM` | config | `'Twistor'` |
| `OUTBOUND_STIR_SHAKEN_ATTESTATION` | config | `None` |
| `OUTBOUND_DNC_POLICY_ON_FILE` | config | `False` |
| `OUTBOUND_PRIVACY_SECTION_LIVE` | config | `False` |
| `OUTBOUND_WEB_OPTOUT_LIVE` | config | `False` |
| `GOOGLE_CALENDAR_ID` | config | `None` |
| `AGENT_JOBS_ENABLED_ORGS` | config | `''` |
| `AGENT_JOBS_TICK_KEY` | secret | unset |
| `VIDEO_CONSULT_ENABLED` | config | `False` |
| `VIDEO_CONSULT_JITSI_BASE_URL` | config | `None` |
| `INTEGRATION_SECRET_KEY` | secret | unset |
| `QUICKBOOKS_CLIENT_ID` | config | `None` |
| `QUICKBOOKS_CLIENT_SECRET` | secret | unset |
| `QUICKBOOKS_REDIRECT_URI` | config | `None` |
| `HUBSPOT_CLIENT_ID` | config | `None` |
| `HUBSPOT_CLIENT_SECRET` | secret | unset |
| `HUBSPOT_REDIRECT_URI` | config | `None` |
