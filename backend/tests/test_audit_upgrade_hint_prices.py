"""Audit cap upgrade hints name only plans checkout sells.

Prepared by Twistor Holdings LLC

The monthly-cap message used to offer "Growth ($129/mo)" and
"Scale ($299/mo)", plans checkout no longer sells (TW-550). The locked
prices are Trades Starter $299/mo and Trades Pro $499/mo. These tests
pin that the hint offers only those, at those prices, and that the
trades tiers have their own names in the message.
"""
import unittest

from app.routers import audit
from app.routers.stripe_webhooks import _ALLOWED_CHECKOUT_PLANS
from app.services.ai_audit import PLAN_AUDIT_LIMITS


class AuditUpgradeHintTests(unittest.TestCase):
    def test_hints_offer_only_sold_plans_at_locked_prices(self):
        allowed = {"Trades Starter ($299/mo)", "Trades Pro ($499/mo)"}
        self.assertEqual(_ALLOWED_CHECKOUT_PLANS, {"trades_starter", "trades_pro"})
        for plan, hint in audit._NEXT_PLAN.items():
            self.assertIn(hint, allowed, plan)

    def test_no_stale_prices_in_any_hint(self):
        for plan in PLAN_AUDIT_LIMITS:
            cap = PLAN_AUDIT_LIMITS[plan]
            if cap is None:
                continue
            detail = audit._audit_limit_detail(plan, cap)
            self.assertNotIn("$129", detail)
            self.assertNotIn("Growth (", detail)
            self.assertNotIn("Scale (", detail)

    def test_trades_starter_cap_message(self):
        detail = audit._audit_limit_detail("trades_starter", 20)
        self.assertTrue(detail.startswith("Trades Starter plan includes 20 AI audits/month."))
        self.assertIn("Upgrade to Trades Pro ($499/mo)", detail)


if __name__ == "__main__":
    unittest.main()
