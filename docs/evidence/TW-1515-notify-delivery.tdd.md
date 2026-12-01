# TW-1515 evidence report: the Notify delivery worker drains the outbox

Prepared by Twistor Holdings LLC.

## Source
Ticket TW-1515 (rides TW-1496). TW-1496 built the rsn_notifications
outbox and stopped at honest 'queued': no delivery worker existed,
so a welfare notice never actually reached a trusted contact.
Founder ruling, Dec 1 2026 (tap, recorded on TW-1496): a welfare
alert notifies EVERY trusted contact on the member's list, not
just the earliest added. TW-1515 is the worker that makes both
halves true.

## The channel truth (stated plainly)
The Social schema stores ONLY the sha256 of a trusted contact's
channel; the raw channel exists in no rsn_ table (PB-TW-1496,
Rosa-verified by exhaustive scan). A sha256 cannot be reversed,
so delivery is possible only if the Notify side holds its own
hash -> channel directory. This build defines that seam:

- `notify_worker.directory_resolver()` reads the directory from
  SOCIAL_NOTIFY_CHANNEL_DIRECTORY (a JSON file mapping channel
  hash -> raw channel, held on the Notify side, never in the
  Social schema). No directory is provisioned anywhere in this
  codebase today, so the default resolver resolves nothing.
- Senders are the TW-620 Notify providers built from app
  settings (Resend for email, Twilio for SMS). In this codebase
  today, no Resend key and no Twilio credentials are configured
  for Social, so `configured_senders()` is empty.

Consequence, by design: a default production run today fans out,
records outcome 'undelivered' / reason 'channel_unresolved' per
notice, and sends NOTHING. Nothing is ever marked sent that was
not sent. Provisioning the directory + credentials is an ops
step (founder-gated, like the migration applies) that turns the
same worker live without a code change.

## What was built
- `backend/app/social/notify_worker.py` — `run_delivery(db,
  now=None, *, resolver=None, senders=None, limit=100)`:
  1. Fan-out: for every welfare case in the outbox, one notice
     per trusted contact of the alerting member (the escalation
     enqueued only the earliest). Idempotent per (case,
     contact); a contact added after the alert joins the next
     run's fan-out.
  2. Drain: each 'queued' notice is resolved in order —
     contact removed -> terminal 'failed' (outcome skipped /
     contact_removed); member banned since the alert ->
     terminal 'failed' (skipped / member_banned); hash
     unresolvable -> stays 'queued' (undelivered /
     channel_unresolved); no sender for the channel -> stays
     'queued' (undelivered / no_sender_configured); provider
     attempt fails -> stays 'queued' for retry (provider_failed,
     error scrubbed per TW-552); provider confirms -> 'sent'
     through service.mark_notification_sent, still the ONLY
     writer of 'sent', with sent_at set.
  3. Outcomes: one row per reached state in
     rsn_notification_deliveries (notification, contact, hash,
     outcome, reason, provider, provider message id, time).
     Repeated runs over an unchanged undelivered gap do not
     duplicate the outcome row; send attempts and terminal
     outcomes are always recorded.
- `supabase/migration_social_v6.sql` — FILE ONLY, not applied.
  rsn_notification_deliveries, CREATE IF NOT EXISTS, RLS
  deny-all, same posture as v4. Renumbered from v5 at Rosa's
  review (TW-1498's migration keeps v5): deploy order is
  v4 -> v5 -> v6 -> code; all applies remain founder-gated.
- `backend/app/services/scheduler.py` — `_job_social_notify_
  delivery` registered every minute as 'social_notify_delivery'
  (the TW-1497/X2 lesson: a worker that is not scheduled does
  not exist). Scheduler log line updated 5 -> 6 jobs. The file's
  pre-existing ruff-format debt is untouched (TW-1513 owns it);
  the added lines are format-clean.

## Sanctions and blocks — the calls made
- Ban (anchor ban or platform rsn_bans row, as resolved by
  get_member_context): binds. Terminal. The platform does not
  deliver for a removed account.
- Suspension / restriction: do NOT block. They gate voice,
  hosting, RSVP, and reveals. A welfare notice is about the
  member's physical safety, carries no location, and withholding
  it would punish the person the alert exists to protect. A
  test pins this.
- rsn_blocks (member-to-member): cannot bind. Trusted contacts
  are channel-addressed third parties, not member accounts;
  there is no member identity on the receiving side to check a
  block against. If contacts ever become member-keyed, this
  call must be revisited.

## Tests (RED first)
New file `backend/tests/test_social_notify_delivery_tw1515.py`,
17 tests, written before the worker existed (collection error =
RED), all passing after:
- fan-out to every contact; fan-out idempotent across runs;
  late-added contact joins;
- all contacts sent + recorded through the hook; escalation
  read then reports notify_status 'sent'; second run never
  double-notifies; provider failure stays queued, error
  scrubbed, later retry delivers;
- no directory -> queued + channel_unresolved, nothing sent,
  no duplicate outcome on re-run; no sender -> queued +
  no_sender_configured;
- banned member terminal + never sent + not reprocessed;
  suspended member still delivered; removed contact terminal;
- v6 migration contract (idempotent create, RLS deny-all);
- scheduler registration, 1-minute interval, job body invokes
  run_delivery with the app db, job swallows worker errors.

Neighboring suites re-run green: TW-1496 welfare escalation,
TW-1497 tick schedule, check-in loop, core loop (166 passed).
Full backend suite on this branch: 3,554 passed / 1 failed /
78 skipped vs the merged-main baseline of 3,538 passed /
0 failed — the arithmetic is 3,538 + 17 new tests = 3,555,
with the single failure being test_agent_runtime's
test_killed_worker_resumes_no_rerun_no_double_toll, a
pre-existing timing flake (0.1s lease vs 0.15s sleep) that
fails intermittently on PRISTINE main too (1 of 4 standalone
runs there; 1 of 3 in this worktree) on this loaded sandbox.
It touches no surface this branch changes. Zero new
deterministic failures.

## Standing limits
- migration_social_v6.sql is a file, not an apply. The v4, v5
  (TW-1498), and v6 applies are founder-gated, in that deploy
  order; the worker cannot run live until v4 and v6 land.
- No channel directory is provisioned and no Social sender
  credentials are configured: until ops provisions them, every
  welfare notice honestly remains 'queued' with the reason on
  record. That provisioning is the launch-path follow-up, not
  a code gap this ticket hides.
- notify_status in the escalation payload still derives from
  the seed (earliest-contact) notice row; per-contact truth
  lives in rsn_notification_deliveries. Folding the aggregate
  into the console read is a follow-up, not built here.
