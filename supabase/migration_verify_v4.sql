-- =============================================================
-- TW-1508 Twistor Verification Engine: session working state.
-- Prepared by Twistor Holdings LLC
--
-- Run AFTER migration_verify_v3.sql.
--
-- Finding V5 of the Phase 1 review: the production router builds
-- a new pipeline per request, but the session's working state
-- lived in that pipeline instance's memory. The issued liveness
-- challenges were lost between the liveness request and the
-- selfie request, so the selfie step scored a fresh random set
-- the member never saw; the device and network velocity
-- references were lost the same way, so velocity limits never
-- applied. Working state that only one process instance can
-- reconstruct is the same trap Rosa named on TW-658 M3; this
-- migration gives the state durable, schema-true carriers on
-- vfy_sessions, written and read by both store implementations:
--
-- - device_ref / network_ref: the velocity references, recorded
--   at session creation. Both are opaque, already-hashed values
--   (the network reference is derived server-side from the
--   connection and keyed-hashed by the service); no raw device
--   or network identifier is ever stored.
-- - liveness_challenges: the challenge set issued for the
--   session, as a JSON array of challenge names, written when
--   the set is issued and read back at the selfie step. The set
--   itself is not secret (the member is shown it to perform it);
--   its protection is that it is unpredictable before issue.
--
-- The columns are nullable: sessions created before this
-- migration carry none of this state, and nothing fabricates it
-- for them. A session row without an issued set simply has no
-- challenges to answer, and the selfie step fails closed.
--
-- Idempotent like v1 to v3: ADD COLUMN IF NOT EXISTS throughout.
-- No constraints are added: the values are engine-written opaque
-- state, constrained by their writers. RLS is untouched (v1
-- deny-all stands).
-- =============================================================

ALTER TABLE vfy_sessions ADD COLUMN IF NOT EXISTS device_ref TEXT;
ALTER TABLE vfy_sessions ADD COLUMN IF NOT EXISTS network_ref TEXT;
ALTER TABLE vfy_sessions ADD COLUMN IF NOT EXISTS liveness_challenges JSONB;

-- =============================================================
-- DOWN section (manual rollback)
-- =============================================================
-- ALTER TABLE vfy_sessions DROP COLUMN IF EXISTS liveness_challenges;
-- ALTER TABLE vfy_sessions DROP COLUMN IF EXISTS network_ref;
-- ALTER TABLE vfy_sessions DROP COLUMN IF EXISTS device_ref;
