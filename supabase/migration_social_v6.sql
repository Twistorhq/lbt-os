-- =============================================================
-- Twistor Social — migration_social_v6.sql (TW-1515)
--
-- FILE ONLY. Do not apply without the founder's explicit word.
-- Deploy order: v4 -> v5 -> v6 -> code. This migration lands
-- after migration_social_v5 (TW-1498's rsn_rsvps 'released'
-- CHECK), which itself lands after migration_social_v4; v4
-- must be applied and verified first regardless, because this
-- table references the rsn_notifications outbox v4 creates.
-- (Renumbered v5 -> v6 at Rosa's TW-1515 review: TW-1498's
-- migration keeps the v5 filename/version.) Until this
-- migration lands, the Notify delivery worker's outcome
-- records have nowhere to live and the worker must not run
-- live.
--
-- What this adds, and why:
-- rsn_notification_deliveries: the delivery layer's per-notice,
-- per-contact outcome trail. rsn_notifications carries the
-- notice's own status (queued / sent / failed); this table is
-- the receipt for HOW it got there — one row per outcome the
-- TW-1515 worker reaches: sent (with provider + provider
-- message id), undelivered (retryable, reason recorded:
-- channel_unresolved / no_sender_configured), provider_failed
-- (attempt made, provider said no, error scrubbed), or skipped
-- (terminal: member_banned / contact_removed). No raw channel
-- is stored here either — only the same channel hash the
-- outbox already carries. RLS deny-all, service role only,
-- same posture as v1 / v2 / v3 / v4 / v5.
-- =============================================================

CREATE TABLE IF NOT EXISTS rsn_notification_deliveries (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    notification_id UUID NOT NULL REFERENCES rsn_notifications(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES idn_users(id) ON DELETE CASCADE,
    trusted_contact_id UUID REFERENCES rsn_trusted_contacts(id),
    contact_channel_hash TEXT,
    outcome TEXT NOT NULL
        CHECK (outcome IN ('sent', 'undelivered', 'provider_failed', 'skipped')),
    reason TEXT,
    provider TEXT,
    provider_message_id TEXT,
    attempted_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_rsn_notification_deliveries_notice
    ON rsn_notification_deliveries(notification_id);
CREATE INDEX IF NOT EXISTS idx_rsn_notification_deliveries_user
    ON rsn_notification_deliveries(user_id);

ALTER TABLE rsn_notification_deliveries ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE policyname = 'rsn_notification_deliveries_deny_all') THEN
        CREATE POLICY rsn_notification_deliveries_deny_all ON rsn_notification_deliveries FOR ALL USING (false);
    END IF;
END $$;

-- DOWN section (manual rollback, reverse order)
-- DROP TABLE IF EXISTS rsn_notification_deliveries;
