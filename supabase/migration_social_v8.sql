-- =============================================================
-- Twistor Social — migration_social_v8.sql (TW-1829)
--
-- FILE ONLY. Do not apply without the founder's explicit word.
-- Deploy order: v4 -> v5 -> v6 -> v7 -> v8 -> code. This
-- migration lands after migration_social_v7 (TW-1823/1824's
-- member surfaces). Until this migration lands, the TW-1829
-- profile-picture flow must not be exercised live: its
-- announcement posts carry a post_type the v7 CHECK refuses,
-- and its upload records write a hash column that does not
-- exist yet. (Sequencing note: if another migration_social_v8
-- lands first, renumber this file; its two changes are
-- independent of any other in-flight work.)
--
-- What this adds, and why:
-- rsn_posts post_type 'profile_picture' (TW-1829): setting a
-- new profile picture writes an announcement post, Twitter's
-- shape — a post row of post_type 'profile_picture' in the
-- member's own name, metro visibility, carrying the new
-- picture as its media. The CHECK widens to admit it; member
-- routes still cannot mint the type (the service refuses it
-- as system-generated, like celebrations and recaps).
-- rsn_media_uploads.content_sha256 (TW-1829): the sha256 of
-- the uploaded bytes, recorded by the upload pipeline from
-- this migration forward, so the avatar flow can tell "the
-- same picture again" (no new object, no second post) from
-- an actual change without re-reading stored bytes. Nullable:
-- rows minted before this migration carry no hash, and an
-- avatar set from one of those refs counts as a change, the
-- honest answer when sameness cannot be proven.
-- No new tables, so no new RLS posture: rsn_posts and
-- rsn_media_uploads already sit under v1/v7's deny-all.
-- =============================================================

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
            CHECK (post_type IN ('update', 'celebration', 'event_recap', 'repost', 'profile_picture'));
    END IF;
END $$;

ALTER TABLE rsn_media_uploads
    ADD COLUMN IF NOT EXISTS content_sha256 TEXT;

-- DOWN section (manual rollback, reverse order)
-- ALTER TABLE rsn_media_uploads DROP COLUMN IF EXISTS content_sha256;
-- ALTER TABLE rsn_posts DROP CONSTRAINT rsn_posts_post_type_check;
-- ALTER TABLE rsn_posts ADD CONSTRAINT rsn_posts_post_type_check
--     CHECK (post_type IN ('update', 'celebration', 'event_recap', 'repost'));
