"""Structural test: the platform boundary has no forbidden surface.

Twistor classifies, verifies, blocks, and provides discovery,
scheduling, records, and lead and SaaS fees. It never bids, quotes
binding prices, contracts, supervises, guarantees, pulls permits,
lends licenses, splits jobs, or holds homeowner money. This test reads
every HTTP route in app/ (path and handler name, by AST, no import) and
every Stripe call, and fails if any route or call has that shape.

The one allowed money route is the shop's own SaaS subscription
checkout (shop pays Twistor), allowlisted by exact path below.

Prepared by Twistor Holdings LLC
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"
HTTP_METHODS = {"get", "post", "put", "patch", "delete"}

FORBIDDEN = re.compile(
    r"(^|[/_\-.{])("
    r"bids?|bidding|quote|quotes|quoting|estimate[-_]?binding|"
    r"contracts?|contracting|subcontract\w*|"
    r"supervis\w*|guarantee\w*|warrant(y|ies)|"
    r"permits?[-_/]?(pull|apply|application|filing|file)\w*|pull[-_/]?permits?|"
    r"license[-_/]?(lend|loan|rent|share)\w*|lend\w*|"
    r"split[-_/]?jobs?|job[-_]?split\w*|"
    r"escrow\w*|payouts?|homeowner[-_]?pay\w*|collect[-_]?payment\w*|"
    r"payment[-_]?intents?|transfers?|deposits?"
    r")($|[/_\-.}])",
    re.IGNORECASE,
)

# Shop pays Twistor for its own subscription. Not homeowner money.
ALLOWED_MONEY_ROUTES = {
    ("POST", "/billing/checkout"),
    ("GET", "/billing/checkout/session/{session_id}"),
    ("POST", "/billing/portal"),
    ("POST", "/billing/webhook"),
}
FORBIDDEN_STRIPE = re.compile(
    r"stripe\.(PaymentIntent|PaymentLink|Transfer|Payout|Charge|Account|"
    r"ApplicationFee|Topup)\b"
)


def _routes():
    for path in APP.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        prefixes: dict[str, str] = {}
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Assign)
                and isinstance(node.value, ast.Call)
                and getattr(node.value.func, "id", "") == "APIRouter"
                and isinstance(node.targets[0], ast.Name)
            ):
                for kw in node.value.keywords:
                    if kw.arg == "prefix" and isinstance(kw.value, ast.Constant):
                        prefixes[node.targets[0].id] = kw.value.value
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for dec in node.decorator_list:
                if (
                    isinstance(dec, ast.Call)
                    and isinstance(dec.func, ast.Attribute)
                    and dec.func.attr in HTTP_METHODS
                    and dec.args
                    and isinstance(dec.args[0], ast.Constant)
                    and isinstance(dec.args[0].value, str)
                ):
                    owner = getattr(dec.func.value, "id", "")
                    yield (
                        dec.func.attr.upper(),
                        prefixes.get(owner, "") + dec.args[0].value,
                        node.name,
                        path.relative_to(APP.parent),
                    )


def test_scanner_finds_the_app_routes():
    routes = list(_routes())
    assert len(routes) > 100
    paths = {(m, p) for m, p, _, _ in routes}
    assert ("POST", "/compliance-router/route") in paths
    assert ("POST", "/billing/checkout") in paths


def test_pattern_catches_forbidden_shapes():
    for bad in [
        "/jobs/{id}/bid",
        "/quotes",
        "/contracts/sign",
        "/permits/pull",
        "/license-lend",
        "/escrow/hold",
        "/payouts",
        "submit_bid",
        "split_job",
        "homeowner_payment",
        "/warranty",
    ]:
        assert FORBIDDEN.search(bad), bad
    for ok in ["/compliance-router/classify", "/leads", "/follow-ups/due", "/shop-map"]:
        assert not FORBIDDEN.search(ok), ok


def test_no_route_has_a_forbidden_shape():
    offenders = [
        f"{m} {p} ({name}, {src})"
        for m, p, name, src in _routes()
        if (m, p) not in ALLOWED_MONEY_ROUTES
        and (FORBIDDEN.search(p) or FORBIDDEN.search(name))
    ]
    assert offenders == []


def test_no_stripe_call_can_move_homeowner_money():
    offenders = []
    for path in APP.rglob("*.py"):
        for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if FORBIDDEN_STRIPE.search(line):
                offenders.append(f"{path.relative_to(APP.parent)}:{i}")
    assert offenders == []


def test_compliance_router_module_has_no_forbidden_functions():
    names = []
    for path in (APP / "compliance_router").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                names.append(node.name)
    assert [n for n in names if FORBIDDEN.search(n)] == []
