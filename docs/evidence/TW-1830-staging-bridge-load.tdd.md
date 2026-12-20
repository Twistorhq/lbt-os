# TW-1830 TDD Evidence: the TW-1401 staging event set loads into the TW-651 gold store

Prepared by Twistor Holdings LLC

## 1. Source

Ticket TW-1830, founder direction of 2026-12-09: the events
integrations should be starting, and the endpoints need to be
validated and verified. The TW-1401 lane had already ingested free
publicly-listed Denver Metro events into a staging SQLite store
(per-source terms verdicts, attribution, daily refresh); the
launch plan's gate 4 is the load of that verified set into the
store the launch build reads, plus verification. This branch is
that load. Nothing merges or deploys without the founder's word.

## 2. Task report

Branch dre/tw-1830-events-load, off origin/main ba79e07, worktree
~/workspace/repos/lbt-os-dre-tw1830.

- backend/app/social/events_index/staging_bridge.py (NEW): a
  pipeline connector ("staging_bridge") that reads the staging
  store read-only. sync_sources registers only terms-accepted
  staging sources (deterministic UUIDv5 ids; active mirrors the
  staging enabled flag, so the dark Ticketmaster source registers
  INACTIVE and a staging-side activation carries its rows on a
  later re-run with no code change; a source that leaves the
  accepted set is deactivated). convert_item enforces eligibility:
  quality-flagged rows never load in any state, unflagged
  cancellations convert to cancelled tombstones, unknown statuses
  fail closed, naive timestamps fail instead of assuming a zone.
  The bronze payload is facts-only (title, times, venue, city,
  neighborhood, category, source URL, status); staging
  descriptions, images, and cost never cross (spec 10.6). Rows
  load unrated: staging carries no minimum-age data and the load
  does not invent ratings. run_load syncs, runs each active
  source through the standing IngestPipeline, publishes through
  the standing gate, then withdraws gold carried only by
  inactive bridge sources.
- backend/app/social/events_index/pipeline.py: registers
  "staging_bridge" in the JSON connector map.
- backend/app/social/events_index/store.py: SupabaseStore
  .save_source also writes the active flag (the pipeline writes
  back the row it loaded, so native pipes round-trip unchanged;
  only the bridge sync deliberately moves it).
- supabase/migration_events_v3.sql (FILE ONLY, NOT APPLIED):
  widens the evt_sources.connector CHECK to admit
  'staging_bridge', transaction-wrapped, idempotent. Applies in
  the founder's migration sitting after migration_events_v2.
- backend/scripts/load_staging_events.py (NEW): the repeatable
  load CLI (--store memory for local proof, --store supabase for
  the production run once the migrations are applied) plus an
  exact launch-window completeness verification through silver
  provenance.
- backend/tests/test_events_staging_load_tw1830.py (NEW): 12
  tests (see section 3).

## 3. Proof

- New tests, 12 passed: sync eligibility with the dark source
  inactive and held sources unregistered; publish set with
  attribution (including the cross-source merge: one listing,
  "Listed from Library A and Library B"); flagged rows excluded
  (active, and flagged+cancelled); unknown status excluded;
  ended rows withheld by the gate; idempotent re-run over both
  MemoryStore and a Supabase-shaped stateful fake;
  change and cancellation propagation; Ticketmaster-shape
  activation carrying rows after a staging-side enable; terms
  revocation and disable-after-load both deactivating the source
  and withdrawing its solely-carried gold while a merged listing
  survives on its remaining active source; the loaded set served
  over real HTTP through GET /social/listings and
  /social/listings/{id}, visible to an age_21_plus member and
  withheld from an age_16_17 member (the unrated posture).
- Full backend suite: 3,728 passed, 78 skipped, 1 deselected
  (test_map_overlay_router_tw1778.py::
  test_layers_endpoint_shape_and_ttl, the known pre-existing red:
  hardcoded 2026-12-08 clock; fails identically on clean main).
  Ruff check and format clean on all touched Python files.
- Real staging proof (CLI, --store memory, read-only staging,
  now pinned 2026-12-10T00:30Z): denver-public-library created
  1,124 (35 cancelled), arapahoe-libraries 292 (2),
  jefferson-county-public-library 1,197 (263), balldontlie-nba
  13, ticketmaster-discovery inactive. Publish: 1,913 published,
  713 withheld, 0 withdrawn. Gold total 1,913. Launch window
  2026-12-26..2027-01-04: expected 252, represented 252,
  missing 0.
- Spot verification against live sources: 12 gold rows sampled
  (3 per source). Six LibCal pages (Denver Public Library,
  Arapahoe) verified field-for-field: title, date, time, branch.
  Three Jefferson County BiblioCommons pages: title and live page
  confirmed (date/time are script-rendered; values tie to the
  staging RSS record). Three BALLDONTLIE rows carry API URLs
  (key-gated; verified against the staging record from the
  lane's authenticated pull). Removals: 0.

## 4. Gate history

Rosa Delgado, first gate on cebe417: HOLD, one major (M1: the
staging mirror worked only in the activation direction; terms
revocation did not propagate and disable-after-load did not
withdraw gold), nits N1-N6. Fix round one (25b72d6): sync
deactivates bridge sources absent from the accepted set;
run_load withdraws solely-inactive-carried gold after publish
(M1); unknown statuses fail closed (N1); naive timestamps fail
in the bridge and are zone-guarded in the CLI verifier (N2, N3);
this evidence file (N4); migration wrapped in BEGIN/COMMIT
(N5); flagged+cancelled fixture row (N6).

Scoped re-review of 25b72d6: M1 closed in both directions for
solely-carried gold (revocation, disable, and full registry
removal all probed), N1-N6 each verified closed; one major
remained (M1-R): on a merged listing that survives on an active
source, the revoked source's attribution label, primary link,
and freshness vote survived, because gate_decision and
_gold_row built their indexable set without checking
source.active. Fix round two (this commit): both indexable
sets now require src.active (gate.py, pipeline.py _gold_row),
so publish itself rebuilds surviving merged gold from active
sources only and removes gold no active source carries; the
bridge withdrawal step remains as a backstop with its rule
stated exactly (N8). New test:
test_revoked_source_leaves_no_residue_on_merged_listing
asserts the survivor reads "Listed from Library B" with
lib-b's URL after lib-a's revocation. New-file tests: 12
passed. Full suite: 3,728 passed plus one flake
(test_map_overlay_router_tw1778 threaded test, passes in
isolation, code untouched by this branch; the file's other
failure is the known hardcoded-clock red). Real staging proof
unchanged: 1,913 gold, window 252/252.
