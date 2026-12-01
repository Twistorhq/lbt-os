-- migration_identity_v2_sso_domain_ownership.sql
-- TW-1504 (Claude Code Phase 1 review, finding V1 — BLOCKER):
-- per-org SAML allowed a cross-org account takeover because an org's
-- claimed `domains` list was stored but never enforced. This adds the
-- two columns the fix needs:
--   verified_domains  — domains the org has PROVEN it owns (DNS TXT
--                       challenge). The ACS trusts only these.
--   domain_challenges — outstanding TXT challenge tokens, keyed by
--                       domain: {"test.edu": "twistor-sso-..."}.
-- Both default empty, so every existing config starts with NO trusted
-- domains and its ACS refuses sign-ins until the org proves ownership
-- and a config is staff-approved. That fail-closed default is the
-- point. Apply via the founder's normal migration path; never applied
-- by an agent.

ALTER TABLE idn_sso_configs
    ADD COLUMN IF NOT EXISTS verified_domains TEXT[] NOT NULL DEFAULT '{}',
    ADD COLUMN IF NOT EXISTS domain_challenges JSONB NOT NULL DEFAULT '{}';
