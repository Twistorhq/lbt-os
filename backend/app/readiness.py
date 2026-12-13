"""Readiness probe for uptime monitoring (Trades deploy).

GET /health stays the cheap liveness check Fly uses. GET /health/ready
answers whether this instance can serve a shop: the database answers
and the compliance rule table loads and validates. It reports pass or
fail per check, never a config value, a secret name, or an error text.

Prepared by Twistor Holdings LLC
"""

from __future__ import annotations

from collections.abc import Callable


def run_checks(checks: dict[str, Callable[[], object]]) -> tuple[bool, dict[str, bool]]:
    results: dict[str, bool] = {}
    for name, check in checks.items():
        try:
            check()
            results[name] = True
        except Exception:
            results[name] = False
    return all(results.values()), results


def database_check() -> None:
    from .database import get_db

    get_db().table("organizations").select("id").limit(1).execute()


def compliance_rules_check() -> None:
    from .compliance_router.rules import load_table

    load_table()


DEFAULT_CHECKS: dict[str, Callable[[], object]] = {
    "database": database_check,
    "compliance_rules": compliance_rules_check,
}
