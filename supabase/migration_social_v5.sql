-- =============================================================
-- TW-1498 Q4 Twistor Social v5: the 'released' RSVP status for
-- restriction-driven RSVP release (founder ruling, 2026-12-01).
--
-- STATUS: SHIPPED AS A FILE ONLY. NOT APPLIED. Do not apply
-- without Justynn's explicit word (standing rule: no migration
-- applied by an agent). The Q4 code path in backend/app/social
-- (service._release_rsvps_on_restriction, called from
-- issue_sanction when a restriction takes effect) writes
-- rsn_rsvps rows with status 'released'; it must not be
-- deployed as live until this migration has been applied and
-- verified, because the v1 CHECK constraint rejects the value
-- before this file runs.
--
-- What this changes, and why:
-- 1. rsn_rsvps.status CHECK gains 'released'. A restriction
--    releases the subject's RSVPs to events that have not yet
--    occurred. The released row needs a status of its own: the
--    v1 vocabulary cannot say it. 'declined' would lie in both
--    directions (it already means a member withdrawal or a host
--    decline, told apart only by host_decided_by), and a
--    restriction release is neither. 'released' is terminal
--    the way 'declined' already is: lifting the restriction
--    does not resurrect the RSVP. No other column changes; the
--    audit trail for a release lives in rsn_audit_log
--    (rsvp.released / host.notify_enqueued), and the host
--    notification rides the v4 rsn_notifications outbox, so
--    this file carries no new table and no RLS change.
-- =============================================================

ALTER TABLE rsn_rsvps DROP CONSTRAINT IF EXISTS rsn_rsvps_status_check;
ALTER TABLE rsn_rsvps ADD CONSTRAINT rsn_rsvps_status_check
    CHECK (status IN ('going', 'waitlist', 'declined', 'no_show',
                      'requested', 'released'));

-- DOWN section (manual rollback, reverse order). Only safe
-- while no row carries status 'released'.
-- ALTER TABLE rsn_rsvps DROP CONSTRAINT IF EXISTS rsn_rsvps_status_check;
-- ALTER TABLE rsn_rsvps ADD CONSTRAINT rsn_rsvps_status_check
--     CHECK (status IN ('going', 'waitlist', 'declined', 'no_show',
--                       'requested'));
