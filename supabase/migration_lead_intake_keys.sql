-- Trades lead intake keys: one shop's website form posts leads with
-- its key. Only the SHA-256 hash is stored; the raw key is shown once.
-- File only; applying it is a founder step. Additive and idempotent.
-- Depends on: schema.sql (organizations).
-- Prepared by Twistor Holdings LLC

CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS lead_intake_keys (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id      UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    key_hash    TEXT NOT NULL UNIQUE,
    label       TEXT NOT NULL DEFAULT 'Website form',
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    revoked_at  TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_lead_intake_keys_org ON lead_intake_keys (org_id);

-- Deny-all for client roles; the backend uses the service role.
ALTER TABLE lead_intake_keys ENABLE ROW LEVEL SECURITY;
