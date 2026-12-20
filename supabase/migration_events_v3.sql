-- =============================================================
-- TW-1830 Twistor Social: events layer, v3.
-- Run AFTER migration_events_v2.sql.
--
-- One change: the evt_sources.connector CHECK widens to admit
-- 'staging_bridge', the connector the TW-1830 launch load runs
-- under (the TW-1401 staging store bridged into this layer by
-- app/social/events_index/staging_bridge.py). No table, column,
-- default, or policy changes; the v2 fail-closed defaults and
-- v1's RLS posture stand exactly as they are. The bridge
-- registers its sources with an explicit index_facts posture
-- and an explicit active flag, so the widened CHECK admits the
-- connector without weakening the v2 doctrine.
--
-- Idempotent: safe to re-run (the constraint is dropped if
-- present and re-added with the widened value list). Wrapped in a
-- transaction so a failure between the DROP and the ADD cannot
-- leave evt_sources with no connector CHECK at all.
-- =============================================================

BEGIN;

ALTER TABLE evt_sources DROP CONSTRAINT IF EXISTS evt_sources_connector_check;

ALTER TABLE evt_sources ADD CONSTRAINT evt_sources_connector_check
    CHECK (connector IN (
        'ics_generic', 'localist', 'tribe_events', 'eventbrite_api',
        'organizer_oauth', 'staging_bridge'
    ));

COMMIT;
