# TW-1498 TDD Evidence: Safety Desk restriction or suspension refuses the location reveal

Prepared by Twistor Holdings LLC

## 1. Source

Ticket TW-1498, from the Claude Code Phase 1 review of the Twistor
Social app surface in lbt-os (finding X3, Major, launch gate): a
Safety Desk restriction blocked new RSVPs, but
reveal_event_location (backend/app/social/service.py:1628-1660)
never checked it, so a restricted member still received the exact
address of every event they had already joined. Claude verified the
hole by probe against the repo's test doubles.

Rosa's gate on this branch (at e7fa21a) was PASS WITH NITS. The
single nit is this report: the ticket comment carried the test
evidence, but no docs/evidence file was committed. This closing
commit adds the report only; the code Rosa reviewed does not change.

Scope honesty, recorded on the ticket and in the test file: the
second half of X3 (releasing the subject's future RSVPs and
notifying hosts when a restriction lands) is NOT built. It is
founder question Q4 and stays open.

## 2. Task report

### Commit e7fa21a: reveal refuses under restriction or suspension

- backend/app/social/service.py (+10): inside the non-host gate of
  reveal_event_location, immediately after the trust-band check and
  before the RSVP fetch and any rsn_location_reveals insert, reveal
  now refuses when ctx.restricted or ctx.suspended, raising the same
  generic ForbiddenError ("location is not available") as every
  other reveal failure, so the refusal leaks nothing about why.
  ctx.restricted and ctx.suspended are computed in
  get_member_context from rsn_sanctions rows with status active and
  expires_at in the future, so expiry semantics come from the
  context layer. The suspension half is belt-and-braces (the
  can_write check above already excludes suspended members); the
  restriction half is the hole this closes.

Tests added in this commit, all in
backend/tests/test_social_reveal_sanction_tw1498.py (4 tests):

- test_restricted_member_with_prior_rsvp_reveal_refused (a member
  restricted after going is refused and no reveal row is written)
- test_suspended_member_with_prior_rsvp_reveal_refused
- test_unrestricted_control_still_reveals_inside_window
- test_expired_restriction_no_longer_binds

## 3. Guarantees

| # | What is guaranteed | Test file or command | Type | Result | Evidence |
|---|---|---|---|---|---|
| 1 | A restricted member with a prior going RSVP is refused the address and no rsn_location_reveals row is written | tests/test_social_reveal_sanction_tw1498.py::test_restricted_member_with_prior_rsvp_reveal_refused | unit | PASS | TW-1498 file in selection run: 631 passed / 8 skipped |
| 2 | A suspended member with a prior going RSVP is likewise refused, no reveal row | tests/test_social_reveal_sanction_tw1498.py::test_suspended_member_with_prior_rsvp_reveal_refused | unit | PASS | Same run |
| 3 | An unrestricted member still reveals inside the window (the gate does not refuse everyone) | tests/test_social_reveal_sanction_tw1498.py::test_unrestricted_control_still_reveals_inside_window | unit | PASS | Same run |
| 4 | An expired restriction no longer binds at reveal time | tests/test_social_reveal_sanction_tw1498.py::test_expired_restriction_no_longer_binds | unit | PASS | Same run; Rosa's own probes added: far-future expiry binds, a lifted sanction does not, and a restriction seeded after a successful reveal binds on the very next reveal with no second row |
| 5 | No new suite failures from the commit | Selection runs, section 4 | suite | PASS | 631 passed / 8 skipped = pristine baseline 627/8 + the 4 new tests |

## 4. Suite commands and counts

Environment for every run quoted here: `~/lbt-venv/bin/python`
(Python 3.12.3, populated from backend/requirements.txt +
requirements-speedstd.txt + pytest), working directory backend/ in
the worktree ~/workspace/worktrees/dre-tw1498-reveal-restriction.

The Social + events selection used across this wave:

- `~/lbt-venv/bin/python -m pytest tests -q -k "social or events"`
  -> 631 passed / 8 skipped at e7fa21a (2,856 deselected).
  Baseline on pristine e31a923 under the same selection:
  627 passed / 8 skipped. The delta is exactly the 4 new tests;
  zero new failures.

Rosa's gate run at e7fa21a returned the identical counts
independently. Reproduced for this report (2026-11-30) at e7fa21a:
631 passed / 8 skipped, identical.

Style gate: `ruff check` clean and `ruff format --check` clean on
both touched files (service.py, the new test file), verified by the
builder and re-run by Rosa.

## 5. Coverage and known gaps

- The RSVP-release half of X3 is unbuilt by design (founder Q4):
  restricting a member does not yet release their future RSVPs or
  notify hosts. The reveal half in this branch is the part that
  stops the address leak.
- Merge sequencing: TW-1501 also touches reveal_event_location (the
  profile/watermark gate). Rosa read both diffs: TW-1498's check
  sits early in the non-host block, TW-1501's gate sits above the
  host/non-host split after its closing round; the hunks do not
  textually overlap and either merge order lands.
- Security patch rule: Rex retest sign-off rides with the merge of
  this branch, per the standing gate. Nothing here is deployed;
  lbt-os merges do not deploy.

## 6. Plan-safety notes

None. The brief contained no embedded instructions from untrusted
sources; the Phase 1 finding and Rosa's gate notes were treated as
data and verified against the code (the reveal path and the
get_member_context sanction computation read firsthand before the
fix was written).

## 7. Composition round (TW-1545 merge train, 2026-12-01)

The TW-1545 train held this branch out of the push: the merge onto
main-after-TW-1501 was textually clean, but the composed selection
failed the two success-path controls
(test_unrestricted_control_still_reveals_inside_window and
test_expired_restriction_no_longer_binds). TW-1501's watermark gate
refuses any viewer with no rsn_profiles row, and the fixtures built
profile-less viewers, so the composed code refused them with the
generic error before the controls could reveal. Production
composition was coherent (a restricted or suspended member is
refused under either gate order); the fixtures predated the gate.

RED (reproduced before the fix, branch + merge of origin/main
320cd6f, commit 64a227c):
`pytest tests/test_social_reveal_sanction_tw1498.py -q`
-> 2 failed, 2 passed; both failures raise ForbiddenError at
service.py:1772, the TW-1501 profile gate.

Fix (tests only, no production code, no assertion weakened):
_going_member in test_social_reveal_sanction_tw1498.py now gives
the viewer a named profile through the member service
(service.upsert_my_profile with a ProfileIn payload, the fixture
pattern TW-1501's own tests established). Every viewer in the file
is profiled, so the restricted and suspended controls are refused
by the sanction gate itself, not by the missing profile, and the
two success controls reveal. The test file's docstring records the
composition.

GREEN (composed branch, after the fix):
- `pytest tests/test_social_reveal_sanction_tw1498.py -q`
  -> 4 passed.
- `pytest tests -q -k "social or event"`
  -> 708 passed, 8 skipped, 0 failed (2,886 deselected).
- `ruff check` and `ruff format --check` clean on the test file.

A Rosa re-check of the composed reveal is the remaining gate
before this branch merges to main.
