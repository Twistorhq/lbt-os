# lbt-os: Twistor Trades and the Twistor backend monorepo

Prepared by Twistor Holdings LLC

This repo holds the Twistor Trades operator dashboard (the browser app a shop
owner uses for leads, revenue, expenses, and an AI business audit) plus the
FastAPI backend services for several Twistor products. The frontend is branded
Twistor Trades (`frontend/index.html`); the Trades backend deploys as the Fly
app `twistor-trades-backend` (`backend/fly.toml`).

Backend packages under `backend/app/` include, beyond the Trades routers:
`social` (Twistor Social), `verify` and `identity` (verification and SSO),
`services/phone_automation.py` (the Tori calling lane), and the agent platform
modules (`agent_identity`, `agent_jobs`, `agent_memory`, `agentperms`,
`flows`, `flags`, `toolgateway`, `data_layer`).

---

## Browser Dashboard

![Twistor Trades business audit dashboard](docs/screenshots/business-audit-dashboard.jpg)

This view shows how the product carries connected business data through to a usable decision layer:

- accounting and CRM activity brought into one browser experience
- provider fields mapped into a consistent business model
- health scoring and plain-English performance summaries
- risks, opportunities, and next actions surfaced for the operator
- a clear handoff from the underlying pipeline to the person making the decision

---

## Features

| Module | What it does |
|---|---|
| **Dashboard** | Revenue, pipeline, and expense snapshot |
| **Leads** | Full CRM pipeline with stage tracking and conversion metrics |
| **Sales** | Closed deal log with revenue attribution |
| **Customers** | Customer profiles and lifetime value tracking |
| **Expenses** | Expense logging with category breakdown |
| **Revenue Intelligence** | Win/loss by channel, LTV analysis, stage velocity |
| **AI Insights** | Monthly AI business audit with recommendations (see AI provider below) |
| **Strategy** | SWOT analysis, competitor tracking, market positioning |
| **Signal Desk** | Unified inbox for customer messages |
| **Connections** | Integration hub: QuickBooks Online, HubSpot, and Stripe providers |
| **Billing** | Stripe-powered subscription management |

### Plan tiers (as enforced in code)

New checkouts are limited to the two Trades tiers
(`backend/app/routers/stripe_webhooks.py`, `_ALLOWED_CHECKOUT_PLANS`):

| Plan | Price | AI audits / mo |
|---|---|---|
| Trades Starter | $299/mo | 20 |
| Trades Pro | $499/mo | Unlimited |

Legacy plan keys (`basic`, `pro`, `premium`, `enterprise`) remain in the code
for grandfathered accounts, with audit caps of 3, 20, unlimited, and unlimited
(`backend/app/services/ai_audit.py`, `PLAN_AUDIT_LIMITS`). They are not offered
at checkout.

### AI provider

The audit engine routes through one switch, `settings.llm_provider`
(`backend/app/config.py`, `backend/app/services/ai_audit.py`):

- Default is `ollama`: audits run on a local model (default `llama3.2`), with
  no third-party API cost and no org data leaving the machine.
- If the operator sets `llm_provider=openai`, the `premium` plan uses GPT-4o
  and the `pro` plan uses GPT-4o-mini. Every other configuration, including
  the Trades tiers, stays on the local Ollama model.

---

## Tech Stack

**Frontend**: React 18, Vite, Tailwind CSS, Clerk Auth, React Router v6, TanStack Query, Recharts

**Backend**: FastAPI (Python), Supabase (PostgreSQL), Stripe, Twilio, Resend; OpenAI optional (see AI provider)

**Infrastructure**: Fly.io (backend, app `twistor-trades-backend`), GitHub Pages (frontend, `.github/workflows/deploy-pages.yml`), Supabase (database + storage)

---

## Local Development

### Prerequisites
- Node 18+
- Python 3.11+
- A Supabase project
- A Stripe account (test mode)
- A Clerk application
- Ollama (for the default local AI provider); an OpenAI API key is optional

### 1. Clone

```bash
git clone https://github.com/Twistorhq/lbt-os.git
cd lbt-os
```

### 2. Backend

```bash
cd backend
cp .env.example .env
# Fill in .env with your keys (see section below)

pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

### 3. Frontend

```bash
cd frontend
cp .env.example .env.local
# Add VITE_CLERK_PUBLISHABLE_KEY

npm install
npm run dev
```

App runs at `http://localhost:5173`. All `/api/*` requests proxy to the backend.

### Environment Variables

`backend/.env.example` is the canonical list. The main groups:

**Backend `.env`**
```
SUPABASE_URL=
SUPABASE_SERVICE_KEY=
CLERK_SECRET_KEY=
CLERK_PUBLISHABLE_KEY=
CLERK_WEBHOOK_SECRET=
STRIPE_SECRET_KEY=
STRIPE_WEBHOOK_SECRET=
STRIPE_PRICE_BASIC=
STRIPE_PRICE_PRO=
STRIPE_PRICE_PREMIUM=
API_SECRET=
<redacted>
OPENAI_API_KEY= (optional, only when llm_provider=openai)
```

**Frontend `.env.local`**
```
VITE_CLERK_PUBLISHABLE_KEY=
VITE_API_URL=
```

### Seed demo data

```bash
cd backend
python scripts/seed_dummy_pipeline.py
```

---

## Database Migrations

The `supabase/` folder holds 68 `migration_*.sql` files. Run them in filename
order in the Supabase SQL editor.

---

## Tests

Backend (pytest, run from `backend/`):

```bash
python -m pytest
```

Verified Dec 1, 2026 on main: 3,649 tests collected; 3,570 passed, 78 skipped,
1 failed (`tests/test_durable_turns.py::test_crash_mid_turn_resumes_from_last_completed_step`).

Frontend (Vitest, run from `frontend/`): `npm test`.

---

## Deploy

See [docs/deployment.md](docs/deployment.md) for the general Fly.io + GitHub
Pages walkthrough, and [docs/deploy-package-tw1322.md](docs/deploy-package-tw1322.md)
for the current Twistor Trades launch package (app name, secrets, price IDs).

---

## Adding Features

The codebase follows a consistent pattern; adding a new page takes 4 steps:

**1. Create the backend router** (`backend/app/routers/your_feature.py`)
```python
from fastapi import APIRouter, Depends
from app.auth import AuthContext, get_auth

router = APIRouter(prefix="/your-feature", tags=["your-feature"])

@router.get("/")
async def get_data(auth: AuthContext = Depends(get_auth)):
    return {"data": []}
```

**2. Register the router** in `backend/app/main.py`
```python
from app.routers import your_feature
app.include_router(your_feature.router, prefix="/api/v1")
```

**3. Create the frontend page** (`frontend/src/pages/YourFeature.jsx`)
```jsx
import { useQuery } from '@tanstack/react-query'
import api from '../lib/api'

export default function YourFeature() {
  const { data } = useQuery({
    queryKey: ['your-feature'],
    queryFn: () => api.get('/your-feature/').then(r => r.data)
  })
  return <div>{/* your UI */}</div>
}
```

**4. Wire up the route + sidebar**
- Add to `frontend/src/App.jsx` under the `/app` route
- Add a nav item in `frontend/src/components/layout/Sidebar.jsx`

---

## License

No license file is published with this repository. All rights reserved by
Twistor Holdings LLC.
