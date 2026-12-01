"""TW-1468: tlm_bump_budget EXECUTE lockdown — migration contract tests.

Phase 1 finding T3: migration_telemetry_v1.sql defines tlm_bump_budget
as SECURITY DEFINER with no REVOKE. Postgres grants EXECUTE to PUBLIC
by default, so the anon key could call it via PostgREST RPC and change
any org's telemetry budget, bypassing RLS.

The fix is a NEW migration (the v1 file is applied and must not be
edited) that revokes EXECUTE from PUBLIC, anon, and authenticated and
grants it to service_role only, matching the function's exact
signature from v1. These tests pin that contract as SQL text, in the
same style as the other migration contract tests.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
V1_SQL_PATH = REPO_ROOT / "supabase" / "migration_telemetry_v1.sql"
FIX_SQL_PATH = (
    REPO_ROOT / "supabase" / "migration_telemetry_tw1468_tlm_bump_budget_revoke.sql"
)

# Exact argument types of tlm_bump_budget as defined in v1:
# (p_org_id UUID, p_delta BIGINT, p_cap BIGINT, p_period_start DATE, p_warn BOOLEAN)
SIGNATURE = r"tlm_bump_budget\(\s*UUID,\s*BIGINT,\s*BIGINT,\s*DATE,\s*BOOLEAN\s*\)"


def _sql(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_v1_defines_function_as_security_definer_with_matching_signature():
    sql = _sql(V1_SQL_PATH)
    definition = re.search(
        r"CREATE OR REPLACE FUNCTION\s+tlm_bump_budget\((.*?)\)\s*RETURNS",
        sql,
        re.IGNORECASE | re.DOTALL,
    )
    assert definition, "v1 must define tlm_bump_budget"
    # v1 declares named parameters (p_org_id UUID, p_delta BIGINT, ...);
    # the type list, in order, is what the fix migration's REVOKE/GRANT
    # signature must match.
    param_types = re.findall(
        r"\b(UUID|BIGINT|DATE|BOOLEAN|TEXT|INTEGER)\b", definition.group(1).upper()
    )
    assert param_types == ["UUID", "BIGINT", "BIGINT", "DATE", "BOOLEAN"]
    assert "SECURITY DEFINER" in sql.upper()


def test_fix_migration_exists_and_revokes_public_anon_authenticated():
    sql = _sql(FIX_SQL_PATH)
    revoke = re.search(
        r"REVOKE\s+EXECUTE\s+ON\s+FUNCTION\s+" + SIGNATURE + r"\s+FROM\s+([^;]+);",
        sql,
        re.IGNORECASE,
    )
    assert revoke, (
        "fix migration must REVOKE EXECUTE on tlm_bump_budget with the v1 signature"
    )
    revoked_from = revoke.group(1).upper()
    for role in ("PUBLIC", "ANON", "AUTHENTICATED"):
        assert role in revoked_from, f"REVOKE must include {role}"


def test_fix_migration_grants_service_role_only():
    sql = _sql(FIX_SQL_PATH)
    grant = re.search(
        r"GRANT\s+EXECUTE\s+ON\s+FUNCTION\s+" + SIGNATURE + r"\s+TO\s+([^;]+);",
        sql,
        re.IGNORECASE,
    )
    assert grant, "fix migration must GRANT EXECUTE on tlm_bump_budget"
    granted_to = grant.group(1).upper()
    assert "SERVICE_ROLE" in granted_to
    assert "PUBLIC" not in granted_to
    assert "ANON" not in granted_to


def test_fix_migration_does_not_redefine_the_function():
    # Strip comment lines: the header explains the v1 defect and names
    # SECURITY DEFINER in prose. Only executable statements count here.
    statements = "\n".join(
        line
        for line in _sql(FIX_SQL_PATH).splitlines()
        if not line.lstrip().startswith("--")
    ).upper()
    assert "CREATE OR REPLACE FUNCTION" not in statements
    assert "SECURITY DEFINER" not in statements
