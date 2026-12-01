-- =============================================================
-- TW-1468 (Phase 1 finding T3): lock down tlm_bump_budget.
--
-- migration_telemetry_v1.sql defines tlm_bump_budget as
-- SECURITY DEFINER with no REVOKE. Postgres grants EXECUTE on a new
-- function to PUBLIC by default, so anyone holding the public anon
-- key could call this function through PostgREST RPC and rewrite
-- any org's telemetry budget, bypassing the deny-all RLS on
-- tlm_budgets.
--
-- This migration revokes EXECUTE from PUBLIC and from the anon and
-- authenticated roles, and grants it to service_role only. The
-- backend reaches the function through the service-role client
-- (db.rpc in app/telemetry/service.py), so the legitimate call
-- path is unchanged.
--
-- Idempotent: REVOKE and GRANT are safe to re-run. This file is
-- the fix; migration_telemetry_v1.sql is already applied and is
-- deliberately not edited.
-- =============================================================

REVOKE EXECUTE ON FUNCTION tlm_bump_budget(UUID, BIGINT, BIGINT, DATE, BOOLEAN)
    FROM PUBLIC, anon, authenticated;

GRANT EXECUTE ON FUNCTION tlm_bump_budget(UUID, BIGINT, BIGINT, DATE, BOOLEAN)
    TO service_role;
