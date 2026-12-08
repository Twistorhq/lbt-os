# TW-1750 — Social Notify provisioning: channel directory writer + Resend sender slot

Prepared by Twistor Holdings LLC
Engineer: Dre Coleman · Branch: `dre/tw-1750-notify-provisioning` (off origin/main 24bdc59)
Commits: 215e315 (RED) · GREEN + this evidence (see ticket)

## The gap (from TW-1515's build record, surfaced by the Twistor Engine hunt)

TW-1515's delivery worker fans out welfare alerts and drains the
rsn_notifications outbox, but two provisioning halves were missing:

1. The Notify-side channel directory (SOCIAL_NOTIFY_CHANNEL_DIRECTORY,
   a JSON hash -> channel file held outside the Social schema) had no
   writer anywhere. Every notice resolved nothing and stayed
   queued/channel_unresolved.
2. configured_senders() was empty in every real deployment: no
   deployment config carried a sender credential, so even a resolved
   channel had no sender.

A default run therefore recorded undelivered/channel_unresolved per
notice and sent NOTHING. This ticket builds both halves.

## What was built

### 1. The directory store — `backend/app/social/channel_directory.py` (new)

One implementation of the directory, shared by the writer and the
reader:

- `record_channel(channel_hash, channel)` — read-modify-write under a
  lock; the file is replaced atomically (temp file in the same
  directory + os.replace) and created owner-only (0600). Never
  raises: unconfigured or unwritable returns False.
- `load_directory()` — the read the worker's resolver uses. Unset,
  missing, or unparsable all read as empty: fail closed to honest
  'queued', never guess a channel.
- `forget_channel(channel_hash)` — drops an entry; the worker's
  contact_removed terminal state stays the authority, this keeps the
  directory from outliving the contact it serves.
- A corrupt directory is never clobbered: a provision write against
  an unparsable file refuses and leaves the bytes untouched (pinned
  by test).

Privacy bar (the safety core's): channel values are never logged
(warnings carry the failure reason only); the store is read only
inside the delivery path — no read API, list, or detail payload
exposes an entry; the Social schema still stores only the sha256
(PB-TW-1496 unchanged).

### 2. The provisioning hook — `service.add_trusted_contact`

The plaintext channel exists at exactly one moment: when a member
adds a trusted contact. `add_trusted_contact` now calls
`channel_directory.record_channel(hash, normalized_channel)` after
the insert, and also on the already-exists path, so a contact added
before provisioning existed is backfilled when the member re-adds
the same channel. `_normalize_channel` was extracted from
`_channel_hash` so the hashed string and the directory string are
the same value by construction.

Design call: provisioning is best-effort and never breaks the add.
The member's action (adding a contact) must not fail because the
Notify side is unprovisioned; the delivery consequence of a failed
provision is the honest channel_unresolved state TW-1515 already
records.

### 3. The worker reads the same store — `notify_worker.directory_resolver`

Refactored to delegate to `channel_directory.load_directory()`
(snapshot per run, same semantics as TW-1515). `DIRECTORY_ENV` now
lives in channel_directory and is re-exported from notify_worker
for TW-1515-era references. TW-1515's resolver tests pass unchanged.

### 4. The sender slot — Resend email, Twilio-shaped registry

`configured_senders()` (TW-1515) already declares the contract:
the Resend email sender builds from `settings.resend_api_key`; the
Twilio SMS sender builds only when account SID + auth token + from
number are ALL present. TW-1750 pins that contract with tests
(none / email-only / sms-only / partial-Twilio-builds-nothing) and
documents the slots in `backend/.env.example` (RESEND_API_KEY,
SOCIAL_NOTIFY_CHANNEL_DIRECTORY — placeholder values only; no
credential value exists in this branch).

No code change was needed in configured_senders itself: the wiring
was correct, the deployment config slot was undocumented and
unpopulated. Welfare email sends from the Resend provider's
Twistor address (noreply@twistor.co, the TW-620 provider default).

SMS and voice stay unwired in this ticket: Twilio credentials for
Social are a separate founder step (the standing Twilio exception
covers Trades SMS only). The registry shape takes Twilio later
with no rework — the day its three settings land, SMS notices
deliver through the same drain.

## Proof

### Tests (RED first: 215e315, collection error on the missing module)

New file `backend/tests/test_social_notify_provisioning_tw1750.py` —
15/15:

- provisioning on insert and on re-add (backfill), email + phone
  normalization, 0600 file mode;
- unset env leaves add unchanged; unwritable directory never breaks
  the add; corrupt directory fails closed and is never clobbered;
- channel values never appear in any log record (caplog, DEBUG+);
- sender registry contract (4 tests);
- end to end through the REAL seams: contact added via
  service.add_trusted_contact (directory provisioned on disk),
  welfare alert fired, run_delivery with the DEFAULT resolver and
  DEFAULT configured_senders — only the vendor SDK leaf
  (ResendEmailProvider.send) stubbed. Result: notice 'sent' via
  service.mark_notification_sent (still the only writer of 'sent'),
  outcome row sent/provider=resend/provider_message_id recorded,
  leaf received the normalized email as `to`;
- the same flow with no key: channel now RESOLVES, outcome is
  undelivered/no_sender_configured — the credential is the only
  remaining gap, stated as a test.

Regressions: TW-1515 + TW-1496 + checkin + core neighbors 178/178;
social+notify selection 633/633; full backend suite 3,614 passed /
0 failed / 78 skipped. Ruff check clean on all touched files; ruff
format clean on all touched files.

### Standalone run (real code path, real file, no credential)

```
directory on disk: True
directory contents: {'d6961f...': 'proof@example.com'}
file mode: 0o600
configured_senders (no key): {}
drain summary (no key): {'fanned_out': 0, 'examined': 1, 'sent': 0,
  'undelivered': 1, 'provider_failed': 0, 'skipped': 0}
outcomes: [('undelivered', 'no_sender_configured')]
configured_senders (key present): ['email']
```

### What is NOT proven, plainly

No live email was delivered. No Resend credential for the Social
app exists in this environment, and none was invented or borrowed:
the final network send waits on the founder step below. Everything
up to the provider's send() call runs on the real code path.

## The founder step that remains (complete list)

In the Social deployment's backend environment (the same .env the
lbt-os backend runs with):

1. `RESEND_API_KEY=<a Resend API key>` — enables the email sender.
   (Resend is already Twistor's mail service; the key must be able
   to send from twistor.co, the provider's from domain.)
2. `SOCIAL_NOTIFY_CHANNEL_DIRECTORY=<persistent private file path>`
   — enables the channel directory (e.g. a path on the deployment's
   persistent volume). The app creates the file owner-only at the
   first trusted-contact add after this is set; contacts added
   earlier backfill when the member re-adds them.

Plus the already-gated deploy sequence from TW-1515: migrations
apply in order v4 -> v5 -> v6, then code. Nothing in this branch
deploys or applies anything.

## Rosa gate (Dec 8, 2026): PASS WITH NITS — both nits fixed same day

Rosa verified first-hand (her comment on TW-1750): all test counts
exact, RED commit test-only, credential scan clean, 'sent' single
writer holds, privacy bar holds, e2e seam honest. Two non-blocking
nits, both fixed in the follow-up commit:

1. `_read_mapping` coerced values with str(v) — a hand-edited JSON
   null would have resolved to the literal string "None". Now a
   non-string key or value raises, so the directory fails closed
   structurally; pinned by
   test_non_string_directory_value_fails_closed (suite now 16/16;
   neighbors re-run 194/194 combined).
2. The lazy in-function import in `_provision_channel_directory`
   is now a top-level import (channel_directory is stdlib-only,
   no cycle), making the never-breaks-the-add contract structural.

Nothing merged: the merge waits on the founder's word.

## Standing limits (named, not silent)

- Backfill is by re-add only: a contact added before the directory
  path is set, whose member never re-adds it, has no directory
  entry until they do. A one-time ops backfill is impossible by
  design — the plaintext channels exist nowhere to backfill FROM
  (that is PB-TW-1496 working as intended).
- Directory writes are single-process safe (threading lock +
  atomic replace). The TW-1515 multi-instance note stands for the
  worker generally; the directory adds one more reason the drain
  should stay single-instance until claim-before-send lands.
- forget_channel has no caller yet: no trusted-contact removal
  path exists in the service layer today. It is built and tested
  so the removal path, when ticketed, has its directory half
  ready.
