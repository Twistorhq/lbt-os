-- =============================================================
-- Twistor Social — migration_social_v9.sql (TW-1828)
--
-- FILE ONLY. Do not apply without the founder's explicit word.
-- Deploy order: v4 -> v5 -> v6 -> v7 -> v8 -> v9 -> code. This
-- migration lands after migration_social_v8 (TW-1829, profile
-- pictures; it was numbered v8 on main first, so this file is v9).
--
-- What this changes, and why:
-- The 'social-media' storage bucket (created by v7 for images
-- only, 10 MB) widens to admit short video, so the composer's
-- Video format can post a clip end to end. The upload endpoint
-- enforces the same limits in code: images stay at 10 MB, video
-- is capped at 50 MB, each checked by extension, declared type,
-- and container signature before anything is stored. The bucket
-- limit is the larger of the two because a Supabase bucket has a
-- single file_size_limit; the per-kind cap lives in the service.
--
-- No tables, no columns, no RLS changes. The bucket stays public
-- read (post media renders by URL), same as v7.
--
-- Prepared by Twistor Holdings LLC
-- =============================================================

UPDATE storage.buckets
SET
    file_size_limit = 52428800,
    allowed_mime_types = ARRAY[
        'image/png',
        'image/jpeg',
        'image/gif',
        'image/webp',
        'video/mp4',
        'video/quicktime',
        'video/webm'
    ]::TEXT[]
WHERE id = 'social-media';
