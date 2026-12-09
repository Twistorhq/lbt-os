-- =============================================================
-- Twistor Social — migration_social_v7.sql (TW-1823 / TW-1824)
--
-- FILE ONLY. Do not apply without the founder's explicit word.
-- Deploy order: v4 -> v5 -> v6 -> v7 -> code. This migration
-- lands after migration_social_v6 (TW-1515's delivery receipts).
-- Until this migration lands, the TW-1823/1824 endpoints have
-- no tables to read and must not be exercised live.
--
-- What this adds, and why:
-- rsn_follows (TW-1824): the member-to-member follow graph the
-- repost fan-out rides. One row per (follower, followee) pair,
-- UNIQUE on the pair. A block severs both directions at the
-- service layer when it lands.
-- rsn_member_notifications (TW-1823): the member's own in-app
-- inbox — activity on their posts, groups, and follow graph.
-- This is NOT rsn_notifications: that table is the TW-1496
-- welfare-alert outbox (case-keyed, channel hashes, delivery
-- machinery). The inbox is member-facing, carries display text
-- generated server-side with no actor name in it, and a read_at
-- the member controls. No channel data of any kind lives here.
-- rsn_media_uploads (TW-1823): the record behind every media
-- ref the upload endpoint mints, so a stored post media_ref
-- always traces to the member who uploaded it.
-- rsn_posts.repost_of_id (TW-1824): a repost is a post row of
-- post_type 'repost' pointing at its ROOT original; the
-- post_type CHECK widens to admit 'repost'. Repost rows carry
-- an empty body by design — reads resolve to the root.
-- The 'social-media' storage bucket: public read (post media
-- renders by URL), 10 MB limit, image types only — the same
-- limits the upload endpoint enforces in code.
-- RLS deny-all on every new table, service role only, same
-- posture as v1 through v6.
-- =============================================================

CREATE TABLE IF NOT EXISTS rsn_follows (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    follower_id UUID NOT NULL REFERENCES idn_users(id) ON DELETE CASCADE,
    followee_id UUID NOT NULL REFERENCES idn_users(id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (follower_id, followee_id),
    CHECK (follower_id <> followee_id)
);
CREATE INDEX IF NOT EXISTS idx_rsn_follows_follower
    ON rsn_follows(follower_id);
CREATE INDEX IF NOT EXISTS idx_rsn_follows_followee
    ON rsn_follows(followee_id);

CREATE TABLE IF NOT EXISTS rsn_member_notifications (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES idn_users(id) ON DELETE CASCADE,
    actor_id UUID REFERENCES idn_users(id) ON DELETE SET NULL,
    kind TEXT NOT NULL
        CHECK (kind IN ('like', 'comment', 'group', 'event', 'safety', 'repost', 'follow')),
    text TEXT NOT NULL,
    post_id UUID REFERENCES rsn_posts(id) ON DELETE CASCADE,
    group_id UUID REFERENCES rsn_groups(id) ON DELETE CASCADE,
    read_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_rsn_member_notifications_user
    ON rsn_member_notifications(user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_rsn_member_notifications_unread
    ON rsn_member_notifications(user_id) WHERE read_at IS NULL;

CREATE TABLE IF NOT EXISTS rsn_media_uploads (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES idn_users(id) ON DELETE CASCADE,
    storage_path TEXT NOT NULL,
    content_type TEXT NOT NULL,
    file_size INTEGER NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_rsn_media_uploads_user
    ON rsn_media_uploads(user_id);

ALTER TABLE rsn_posts
    ADD COLUMN IF NOT EXISTS repost_of_id UUID REFERENCES rsn_posts(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS idx_rsn_posts_repost_of
    ON rsn_posts(repost_of_id) WHERE repost_of_id IS NOT NULL;

DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'rsn_posts_post_type_check'
    ) THEN
        ALTER TABLE rsn_posts DROP CONSTRAINT rsn_posts_post_type_check;
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'rsn_posts_post_type_check'
    ) THEN
        ALTER TABLE rsn_posts ADD CONSTRAINT rsn_posts_post_type_check
            CHECK (post_type IN ('update', 'celebration', 'event_recap', 'repost'));
    END IF;
END $$;

INSERT INTO storage.buckets (
    id,
    name,
    public,
    file_size_limit,
    allowed_mime_types
)
VALUES (
    'social-media',
    'social-media',
    TRUE,
    10485760,
    ARRAY[
        'image/png',
        'image/jpeg',
        'image/gif',
        'image/webp'
    ]::TEXT[]
)
ON CONFLICT (id) DO UPDATE SET
    public = EXCLUDED.public,
    file_size_limit = EXCLUDED.file_size_limit,
    allowed_mime_types = EXCLUDED.allowed_mime_types;

ALTER TABLE rsn_follows ENABLE ROW LEVEL SECURITY;
ALTER TABLE rsn_member_notifications ENABLE ROW LEVEL SECURITY;
ALTER TABLE rsn_media_uploads ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE policyname = 'rsn_follows_deny_all') THEN
        CREATE POLICY rsn_follows_deny_all ON rsn_follows FOR ALL USING (false);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE policyname = 'rsn_member_notifications_deny_all') THEN
        CREATE POLICY rsn_member_notifications_deny_all ON rsn_member_notifications FOR ALL USING (false);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE policyname = 'rsn_media_uploads_deny_all') THEN
        CREATE POLICY rsn_media_uploads_deny_all ON rsn_media_uploads FOR ALL USING (false);
    END IF;
END $$;

-- DOWN section (manual rollback, reverse order)
-- DROP TABLE IF EXISTS rsn_media_uploads;
-- DROP TABLE IF EXISTS rsn_member_notifications;
-- DROP TABLE IF EXISTS rsn_follows;
-- ALTER TABLE rsn_posts DROP CONSTRAINT rsn_posts_post_type_check;
-- ALTER TABLE rsn_posts ADD CONSTRAINT rsn_posts_post_type_check
--     CHECK (post_type IN ('update', 'celebration', 'event_recap'));
-- ALTER TABLE rsn_posts DROP COLUMN IF EXISTS repost_of_id;
-- DELETE FROM storage.buckets WHERE id = 'social-media';
