-- Prepared by Twistor Holdings LLC
-- TW-1950 (Rex TW-1937 finding 2): bind science API keys to an organization.
--
-- Before this, the carbon / subseasonal / crop_climate paywall resolved the
-- subscription-gated, toll-metered org from the unauthenticated X-Org-Id
-- header: anyone who learned an active org UUID could read/download
-- paywalled data with tolls metered to that org. The code now resolves the
-- org from the credential (sci_api_keys.org_id) and fails closed (403) for
-- keys with no binding on paywalled reads.
--
-- DO NOT APPLY without founder word + Rosa review. Rollout order matters:
--   1. Apply this migration.
--   2. Backfill org_id for every key that must keep paywalled-read access
--      (example below; lab-only ingest keys may stay NULL — mutations meter
--      to "unscoped"/"public", never to a header-supplied org).
--   3. Only then deploy the code, or unbound read keys start failing 403.
--
-- Rollback: ALTER TABLE sci_api_keys DROP COLUMN IF EXISTS org_id;
-- (only safe together with reverting the code; the code fails closed
-- without the column populated.)

ALTER TABLE sci_api_keys
  ADD COLUMN IF NOT EXISTS org_id uuid
    REFERENCES organizations(id) ON DELETE RESTRICT;

CREATE INDEX IF NOT EXISTS idx_sci_api_keys_org_id
  ON sci_api_keys (org_id);

COMMENT ON COLUMN sci_api_keys.org_id IS
  'TW-1950: organization this key acts for on paywalled science reads. '
  'NULL = lab/mutation-only key; paywalled reads fail closed.';

-- Backfill example (run per key, reviewed; never bulk-guess bindings):
-- UPDATE sci_api_keys
--    SET org_id = '<organizations.id uuid>'
--  WHERE key_prefix = '<first 8 chars of the raw key>'
--    AND org_id IS NULL;
