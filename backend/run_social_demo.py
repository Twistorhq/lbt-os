"""TW-1825 Twistor Social local demo: backend entry point.

Run via the repo-root run-social-demo.sh, which sets SOCIAL_DEMO=1.
Without that flag this script exits before importing any app code:
the demo app exists only behind the flag, and production (app.main)
never imports it.

The dummy env values below exist for one reason: app.config
instantiates Settings at import time and requires these keys to be
present. They are obvious placeholders in the TW-178 test pattern,
never real credentials, and the demo never opens a network
connection to any of them: the demo's database is the seeded
in-memory store in app.social.demo.

Prepared by Twistor Holdings LLC
"""

import os
import sys

_DUMMY_ENV = {
    "SUPABASE_URL": "https://demo-only.invalid",
    "SUPABASE_SERVICE_KEY": "demo-only-dummy",
    "CLERK_SECRET_KEY": "demo-only-dummy",
    "CLERK_PUBLISHABLE_KEY": "demo-only-dummy",
    "CLERK_WEBHOOK_SECRET": "demo-only-dummy",
    "STRIPE_SECRET_KEY": "demo-only-dummy",
    "STRIPE_WEBHOOK_SECRET": "demo-only-dummy",
    "STRIPE_PRICE_BASIC": "demo-only-dummy",
    "STRIPE_PRICE_PRO": "demo-only-dummy",
    "STRIPE_PRICE_PREMIUM": "demo-only-dummy",
    "STRIPE_PRICE_TRADES_STARTER": "price_demo_starter",
    "STRIPE_PRICE_TRADES_PRO": "price_demo_pro",
}
for _key, _value in _DUMMY_ENV.items():
    os.environ.setdefault(_key, _value)

if os.environ.get("SOCIAL_DEMO") != "1":
    sys.exit(
        "SOCIAL_DEMO=1 is not set. The Social demo runs only behind "
        "that flag; start it with ./run-social-demo.sh from the repo root."
    )

import uvicorn  # noqa: E402

from app.social.demo import build_demo_app  # noqa: E402

if __name__ == "__main__":
    print("Twistor Social demo backend: http://localhost:8000 (demo data)")
    uvicorn.run(build_demo_app(), host="127.0.0.1", port=8000)
