# TW-1500 TDD Evidence: rsn_blocks gets its writer; members can block and unblock

Prepared by Twistor Holdings LLC

## 1. Source

Ticket TW-1500, from the Claude Code Phase 1 review of the Twistor
Social app surface in lbt-os (finding X5, Major, launch gate): six
code paths in backend/app/social/service.py enforce blocks
(enforcement reads at lines 518, 674, 857, 1136, 2006, 2693 of the
base), but nothing anywhere wrote rsn_blocks and no block route
existed in router.py, so the enforcement could never have data.
Members could not block anyone.

Rosa's gate on this branch (at c1714c5) was PASS WITH NITS. The
single nit is this report: the ticket comment carried the test
evidence, but no docs/evidence file was committed. This closing
commit adds the report only; the code Rosa reviewed does not change.

Scope honesty, recorded on the ticket and in the service section
comment: attendee-versus-attendee effects of a block (what happens
to RSVPs, check-in confirms, and reveals between two attendees) are
NOT built. They are founder question Q3 and stay open. This branch
builds the writer half only, so the six existing enforcement paths
now have data.

## 2. Task report

### Commit c1714c5: block and unblock routes over a service writer

- backend/app/social/router.py: POST /social/blocks (201) and
  DELETE /social/blocks/{blocked_id}, both rate-limited at
  60/minute, both taking the blocker from the verified token subject
  (claims sub); plus a docstring line recording the routes.
- backend/app/social/service.py: new Blocks section with
  block_member and unblock_member. The write is voice-gated
  (_require_voice); blocking yourself is a ConflictError; both
  directions are idempotent (a repeat block returns the existing
  row, which the UNIQUE (blocker, blocked) pair constraint requires;
  a repeat unblock is a no-op success). Unblock deletes only the row
  where blocker = token subject, so nobody can remove someone else's
  block.
- backend/app/social/models.py: models.BlockCreate carries only the
  target's user_id; the payload cannot name the blocker.

Tests added in this commit, all in
backend/tests/test_social_blocks_tw1500.py (10 tests):

- test_block_writes_row_and_returns_it
- test_block_is_idempotent
- test_cannot_block_self
- test_block_requires_voice
- test_unblock_removes_row_and_is_idempotent
- test_block_hides_their_group_from_blocker
- test_block_is_mutual_blocked_loses_blockers_group
- test_block_refuses_join
- test_block_hides_event_from_blocker
- test_unblock_restores_visibility

The last five are enforcement proofs: they write through the new
writer and read through the pre-existing enforcement paths, which is
the point of the ticket.

## 3. Guarantees

| # | What is guaranteed | Test file or command | Type | Result | Evidence |
|---|---|---|---|---|---|
| 1 | Blocking writes an rsn_blocks row for (token subject, payload target) and returns it; the payload cannot name the blocker | tests/test_social_blocks_tw1500.py::test_block_writes_row_and_returns_it; models.BlockCreate read | unit | PASS | TW-1500 file in selection run: 637 passed / 8 skipped |
| 2 | Repeat block returns the existing row (idempotent, UNIQUE pair respected); repeat unblock is a no-op success | tests/test_social_blocks_tw1500.py::test_block_is_idempotent and ::test_unblock_removes_row_and_is_idempotent | unit | PASS | Same run |
| 3 | Self-block is refused (ConflictError) and the write is voice-gated | tests/test_social_blocks_tw1500.py::test_cannot_block_self and ::test_block_requires_voice | unit | PASS | Same run |
| 4 | A block written by the new writer bites on the existing enforcement paths: group hidden, join refused, event hidden, mutual on the group path, unblock restores visibility | tests/test_social_blocks_tw1500.py (five enforcement tests) | unit | PASS | Same run; Rosa's own probes added mutuality on the event and join paths in both directions |
| 5 | Nobody can remove another member's block: unblock deletes only blocker = token subject rows | service.py unblock filter, read by Rosa; her probes: a third party's unblock removes nothing, and the blocked member cannot remove the blocker's block | inspection + probe | PASS | Rosa gate comment on TW-1500 |
| 6 | No new suite failures from the commit | Selection runs, section 4 | suite | PASS | 637 passed / 8 skipped = pristine baseline 627/8 + the 10 new tests |

## 4. Suite commands and counts

Environment for every run quoted here: `~/lbt-venv/bin/python`
(Python 3.12.3, populated from backend/requirements.txt +
requirements-speedstd.txt + pytest), working directory backend/ in
the worktree ~/workspace/worktrees/dre-tw1500-blocks.

The Social + events selection used across this wave:

- `~/lbt-venv/bin/python -m pytest tests -q -k "social or events"`
  -> 637 passed / 8 skipped at c1714c5 (2,856 deselected).
  Baseline on pristine e31a923 under the same selection:
  627 passed / 8 skipped. The delta is exactly the 10 new tests;
  zero new failures.

Rosa's gate run at c1714c5 returned the identical counts
independently. Reproduced for this report (2026-11-30) at c1714c5:
637 passed / 8 skipped, identical.

Style gate: `ruff check` clean and `ruff format --check` clean on
all four touched files, verified by the builder and re-run by Rosa.

## 5. Coverage and known gaps

- Attendee-versus-attendee block semantics (founder Q3) are
  undecided and unbuilt: whether a block between two attendees hides
  an RSVP, refuses the second RSVP, or alerts the host is the
  founder's call. The enforcement paths that already exist (group
  view, join, event view, series view, profile-adjacent read, feed;
  _blocked_between consulted at 6 read sites) are the ones proven
  here.
- Nothing here is deployed; lbt-os merges do not deploy.

## 6. Plan-safety notes

None. The brief contained no embedded instructions from untrusted
sources; the Phase 1 finding and Rosa's gate notes were treated as
data and verified against the code (the six enforcement read sites
and the absent writer confirmed by grep before the fix was written).
