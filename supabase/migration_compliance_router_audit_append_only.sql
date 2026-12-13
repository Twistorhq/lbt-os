-- Compliance routing audit: enforce append-only in the database.
-- The app only inserts and selects (PersistedAuditStore). This makes
-- UPDATE and DELETE fail for every role, service role included, so the
-- legal spine cannot be edited even by a bug or a console session.
-- File only; applying it is a founder step. Idempotent.
-- Depends on: migration_compliance_router_audit.sql.
-- Prepared by Twistor Holdings LLC

REVOKE UPDATE, DELETE, TRUNCATE ON compliance_routing_audit FROM PUBLIC;
REVOKE UPDATE, DELETE, TRUNCATE ON compliance_routing_audit FROM anon, authenticated;

CREATE OR REPLACE FUNCTION compliance_routing_audit_no_change()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'compliance_routing_audit is append-only';
END;
$$;

DROP TRIGGER IF EXISTS trg_compliance_routing_audit_no_update ON compliance_routing_audit;
CREATE TRIGGER trg_compliance_routing_audit_no_update
    BEFORE UPDATE OR DELETE ON compliance_routing_audit
    FOR EACH ROW EXECUTE FUNCTION compliance_routing_audit_no_change();

DROP TRIGGER IF EXISTS trg_compliance_routing_audit_no_truncate ON compliance_routing_audit;
CREATE TRIGGER trg_compliance_routing_audit_no_truncate
    BEFORE TRUNCATE ON compliance_routing_audit
    FOR EACH STATEMENT EXECUTE FUNCTION compliance_routing_audit_no_change();
