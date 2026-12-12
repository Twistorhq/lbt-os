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
