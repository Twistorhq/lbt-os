# TW-1501 TDD Evidence: member profiles implemented; the reveal watermark can no longer ship empty, host path included

Prepared by Twistor Holdings LLC

## 1. Source

Ticket TW-1501, from the Claude Code Phase 1 review of the Twistor
Social app surface in lbt-os (finding X6, Major, launch gate):
get_my_profile and upsert_my_profile in backend/app/social/service.py
returned 501, nothing wrote rsn_profiles, hosts had no display name
(contradicting the public page's named-hosts promise), and the
location reveal's watermark_display_name was always empty.

Rosa's gate on this branch (at 0d07c2f) was PASS WITH NITS. Nit (a)
is this report. Nit (b) is the closing-round code fix in section 2:
her probe found the host path could still ship an empty watermark.
A host with no profile revealing their OWN event skipped the
non-host gate entirely and got watermark_display_name: None back, so
the ticket's "can never silently ship empty" was proven for guests
but overclaimed for hosts. The closing round gates the host path the
same way rather than narrowing the words, and this branch goes back
to Rosa for a re-check of that commit.

## 2. Task report

### Commit 0d07c2f: profiles implemented; non-host reveal gated

- backend/app/social/service.py: get_my_profile returns the caller's
  rsn_profiles row (NotFoundError when none) and upsert_my_profile
  inserts or updates keyed by user_id, the rsn_profiles primary key.
  The member is resolved from the verified token by the router;
  models.ProfileIn carries no user_id field, so a request body
  cannot name another member. The write is voice-gated
  (_require_voice). The 501 stubs are gone.
- backend/app/social/service.py, reveal_event_location: a non-host
  viewer with no rsn_profiles row or a blank display_name is refused
  with the generic reveal refusal, so the Section 8 watermark cannot
  silently disappear on the guest path.
- backend/app/social/router.py: docstring corrected (no longer
  claims a 501 stub).

Tests added in this commit, in
backend/tests/test_social_profiles_tw1501.py (8 tests):

- test_get_without_profile_is_not_found
- test_upsert_creates_row_and_get_reads_it_back
- test_upsert_updates_in_place_no_second_row
- test_profile_is_scoped_to_the_token_member
- test_upsert_requires_voice
- test_viewer_without_profile_is_refused
- test_viewer_with_blank_display_name_is_refused
- test_viewer_with_profile_reveals_and_watermark_is_their_name

Plus contract updates in two existing files:
test_social_core_loop.py (the three success-path reveals and the
HTTP reveal now seed a profile, as the new gate requires) and
test_social_router.py (the 501-until-Phase-4 pin replaced with a 404
mapping test at the service seam).

### Closing commit 6b7c2c3: the watermark gate binds the host path too (Rosa nit b)

- backend/app/social/service.py only (plus tests): the profile gate
  moved out of the non-host block to above the host/non-host split
  in reveal_event_location, immediately after the reveal-window
  check. Every viewer, host included, must now have a profile with a
  non-blank display name before the location is fetched or a reveal
  row is written; the refusal is the same generic ForbiddenError.
  No other behavior changes: the payload still reads the viewer's
  profile for the watermark, which the gate now guarantees exists.

RED first: run against the 0d07c2f service code, the two refusal
tests below fail (the host reveals and ships the empty watermark,
exactly Rosa's probe) and the third passes; after the gate move all
three pass.

Tests added in this commit (3, in the same file, class
TestHostRevealWatermarkGate, mirroring Rosa's probe):

- test_host_without_profile_is_refused (no reveal row written)
- test_host_with_blank_display_name_is_refused (whitespace-only name
  seeded directly, bypassing the model validator; no reveal row)
- test_host_with_profile_reveals_and_watermark_is_their_name
  (reveals, watermark is the host's display name, one reveal row)

## 3. Guarantees

| # | What is guaranteed | Test file or command | Type | Result | Evidence |
|---|---|---|---|---|---|
| 1 | A member can create, read back, and update their own profile; the upsert updates in place on the user_id key, no second row | tests/test_social_profiles_tw1501.py::test_upsert_creates_row_and_get_reads_it_back and ::test_upsert_updates_in_place_no_second_row | unit | PASS | TW-1501 file run: 11 passed |
| 2 | Profiles are scoped to the token member: another member's profile is NotFound, and no request body can name a different member (ProfileIn has no user_id field) | tests/test_social_profiles_tw1501.py::test_profile_is_scoped_to_the_token_member; models read by Rosa; her probe: member B's upsert leaves A's row untouched, 2 rows total | unit + probe | PASS | Same run; Rosa gate comment on TW-1501 |
| 3 | The profile write is voice-gated; a voiceless member writes nothing | tests/test_social_profiles_tw1501.py::test_upsert_requires_voice | unit | PASS | Same run |
| 4 | A non-host viewer with no profile, or a blank display name, is refused the reveal and no reveal row is written | tests/test_social_profiles_tw1501.py::test_viewer_without_profile_is_refused and ::test_viewer_with_blank_display_name_is_refused | unit | PASS | Same run; Rosa's whitespace-seeded probe agreed |
| 5 | A non-host viewer with a real display name reveals, and watermark_display_name is that name | tests/test_social_profiles_tw1501.py::test_viewer_with_profile_reveals_and_watermark_is_their_name | unit | PASS | Same run |
| 6 | A host revealing their OWN event with no profile, or a blank display name, is refused and no reveal row is written (Rosa's nit b probe, closed) | tests/test_social_profiles_tw1501.py::test_host_without_profile_is_refused and ::test_host_with_blank_display_name_is_refused | unit | PASS | Same run, closing round |
| 7 | A host with a real display name reveals their own event, and watermark_display_name is the host's name, never None | tests/test_social_profiles_tw1501.py::test_host_with_profile_reveals_and_watermark_is_their_name | unit | PASS | Same run, closing round |
| 8 | No new suite failures from either commit | Selection runs, section 4 | suite | PASS | 635 passed / 8 skipped at 0d07c2f (Rosa); 638 passed / 8 skipped after 6b7c2c3, the delta exactly the 3 new tests |

## 4. Suite commands and counts

Environment for every run quoted here: `~/lbt-venv/bin/python`
(Python 3.12.3, populated from backend/requirements.txt +
requirements-speedstd.txt + pytest), working directory backend/ in
the worktree ~/workspace/worktrees/dre-tw1501-profiles.

Commands behind the quoted counts:

- TW-1501 file at 0d07c2f:
  `~/lbt-venv/bin/python -m pytest tests/test_social_profiles_tw1501.py -q`
  -> 8 passed.
- The Social + events selection at 0d07c2f:
  `~/lbt-venv/bin/python -m pytest tests -q -k "social or events"`
  -> 635 passed / 8 skipped (2,856 deselected). Baseline on pristine
  e31a923 under the same selection: 627 passed / 8 skipped; the delta
  is exactly the 8 new tests. Rosa's gate run returned the identical
  counts independently.
- TW-1501 file after the closing commit (reproduced for this
  report, 2026-11-30):
  `~/lbt-venv/bin/python -m pytest tests/test_social_profiles_tw1501.py -q`
  -> 11 passed (8 + the 3 host-path tests).
- Selection after the closing commit (same invocation):
  -> 638 passed / 8 skipped. The passed delta against Rosa's 635 is
  exactly +3, the new host tests; zero new failures, and no
  pre-existing host-reveal test elsewhere in the selection needed a
  fixture change.

Style gate: `ruff check` clean and `ruff format --check` clean on
every touched file in both commits (service.py, router.py, the new
test file, and the two contract-update files at 0d07c2f; service.py
and the test file at 6b7c2c3), verified by the builder and re-run by
Rosa for the first commit.

## 5. Coverage and known gaps

- Merge sequencing: TW-1498 also touches reveal_event_location (its
  sanction check sits early in the non-host block). Rosa read both
  diffs and confirmed no shared hunk context; after this closing
  round the profile gate sits above the split, still clear of
  TW-1498's hunk, and either merge order lands. A member failing
  both gates gets the same generic refusal.
- The watermark is attribution, not prevention: the Section 8 design
  accepts that screenshots cannot be stopped, so the name deters.
  What this branch guarantees is that the name is always present.
- Nothing here is deployed; lbt-os merges do not deploy.

## 6. Plan-safety notes

None. The brief contained no embedded instructions from untrusted
sources; the Phase 1 finding and Rosa's gate notes were treated as
data and verified against the code (the host path through
reveal_event_location read firsthand, and Rosa's None-watermark
probe reproduced as a failing test before the gate was moved).
