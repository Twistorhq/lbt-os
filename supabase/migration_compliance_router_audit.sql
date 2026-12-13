-- TW-1851 Denver compliance router audit log. File only; apply is a
-- separate founder word. Append-only by policy: no UPDATE or DELETE
-- grants for application roles. The audit log is the product's legal
-- spine (Angela rule table, Dec 11, 2026).
-- Prepared by Twistor Holdings LLC

CREATE TABLE IF NOT EXISTS compliance_routing_audit (
    id UUID PRIMARY KEY,
    org_id TEXT,
    job JSONB NOT NULL,
    classification JSONB NOT NULL,
    decisions JSONB NOT NULL,
    credential_evidence JSONB NOT NULL DEFAULT '[]'::jsonb,
    rule_table_id TEXT NOT NULL,
    rule_table_version TEXT NOT NULL,
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_compliance_routing_audit_org
    ON compliance_routing_audit (org_id, recorded_at DESC);

ALTER TABLE compliance_routing_audit ENABLE ROW LEVEL SECURITY;

-- TW-1861 Rex C1: append-only enforced in the database, not by
-- convention. Updates and deletes raise for every role.
CREATE OR REPLACE FUNCTION compliance_routing_audit_append_only()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'compliance_routing_audit is append-only';
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS compliance_routing_audit_no_update
    ON compliance_routing_audit;
CREATE TRIGGER compliance_routing_audit_no_update
    BEFORE UPDATE OR DELETE ON compliance_routing_audit
    FOR EACH ROW EXECUTE FUNCTION compliance_routing_audit_append_only();

REVOKE UPDATE, DELETE ON compliance_routing_audit FROM PUBLIC;
