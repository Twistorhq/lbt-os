-- =============================================================
-- TW-1502 Twistor Social events v2: a new event source starts
-- prohibited and inactive (Phase 1 finding X7).
--
-- Builds on migration_events_v1 (TW-651). One delta:
--
-- * evt_sources.terms_posture defaulted to 'index_facts', the
--   CLEARED posture, and active defaulted to TRUE. A source row
--   inserted without an explicit posture was therefore fetched,
--   and its listings could publish, before anyone cleared its
--   terms. That inverts the standing terms-clearance doctrine: a
--   source publishes only after its terms are cleared (the
--   TW-1416 / TW-1418 source-verdict line). The defaults are now
--   fail-closed: a new source is 'prohibited' and inactive until
--   an operator who has cleared its terms sets the posture and
--   activates the source deliberately.
--
-- Existing rows are untouched: postures and active flags already
-- recorded stay exactly as they are; only the column defaults
-- for future inserts change. Idempotent: safe to re-run (SET
-- DEFAULT is a pure metadata change, no data is rewritten).
-- =============================================================

ALTER TABLE evt_sources ALTER COLUMN terms_posture SET DEFAULT 'prohibited';
ALTER TABLE evt_sources ALTER COLUMN active SET DEFAULT FALSE;
