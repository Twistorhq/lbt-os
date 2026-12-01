-- =============================================================
-- TW-1496 Twistor Social v4: the Notify outbox for the welfare
-- flow (Phase 1 finding X1).
--
-- STATUS: SHIPPED AS A FILE ONLY. NOT APPLIED. Do not apply
-- without Justynn's explicit word (standing rule: no migration
-- applied by an agent). The welfare escalation in
-- backend/app/social writes rsn_notifications rows; it must not
-- be deployed as live until this migration has been applied and
-- verified, because the table does not exist before this file
-- runs.
--
-- What this adds, and why:
-- 1. rsn_notifications: the enqueue seam between the Social
--    service and the Notify delivery layer. Social had no outbox
--    at all: the welfare flow promised a trusted-contact
--    notification and recorded nothing. A row here is a queued
--    intent, written by the server at escalation time with the
--    recipient's channel HASH (the raw channel is never stored
--    anywhere in this schema; rsn_trusted_contacts carries the
--    same hash, and the delivery layer resolves hash to channel
--    on its own side). Status moves queued -> sent ONLY through
--    the delivery layer's completion hook
--    (service.mark_notification_sent); no other writer may set
--    'sent', so no surface can claim a notification happened
--    before one did. RLS deny-all, service role only, same
--    posture as v1 / v2 / v3.
-- =============================================================

CREATE TABLE IF NOT EXISTS rsn_notifications (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES idn_users(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    trusted_contact_id UUID REFERENCES rsn_trusted_contacts(id),
    contact_channel_hash TEXT,
    event_id UUID,
    case_ref UUID,
    status TEXT NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'sent', 'failed')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    sent_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_rsn_notifications_user
    ON rsn_notifications(user_id);
CREATE INDEX IF NOT EXISTS idx_rsn_notifications_case
    ON rsn_notifications(case_ref) WHERE case_ref IS NOT NULL;

ALTER TABLE rsn_notifications ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE policyname = 'rsn_notifications_deny_all') THEN
        CREATE POLICY rsn_notifications_deny_all ON rsn_notifications FOR ALL USING (false);
    END IF;
END $$;

-- DOWN section (manual rollback, reverse order)
-- DROP TABLE IF EXISTS rsn_notifications;
