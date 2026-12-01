# TW-1512 TDD Evidence: Clerk migration window defaults closed (finding V9, Minor)

Prepared by Twistor Holdings LLC

## 1. Source

Ticket TW-1512, from the Claude Code Phase 1 cold review of the
Verify/Identity surface (finding V9, Minor): the one-time Clerk
migration bridge in backend/app/identity/router.py read
TWISTOR_IDENTITY_CLERK_MIGRATION_ENABLED with a default of "true",
so a deployment that never touched the flag kept accepting Clerk
JWTs indefinitely. A one-time migration window should be closed
unless an operator affirmatively opens it.

## 2. Task report

### Commit 14a675f: default flipped to closed

- backend/app/identity/router.py: the flag default changes from
  "true" to "false", so the window opens only on an affirmative
  value (1/true/yes); unset, empty, false, 0, no, on, enabled, and
  whitespace-padded values all leave it closed (410). The route's
  docstring is rewritten to state the TW-1512 rule. Replay
  protection (clerk_migrated_at set once) is unchanged.
- backend/tests/test_identity_clerk_migration_tw1512.py (new,
  4 tests): the flag matrix at the route boundary.

Rosa's gate: PASS WITH NITS. Her own 13-value flag matrix agreed
with the builder's (unset/empty/false/0/no/on/enabled/" true " all
410 closed; true/TRUE/1/yes/Yes past the gate). Identity suite 197
passed in her run. The only nit was this evidence file, written in
the TW-1545 merge train before the merge.

## 3. Guarantees

| # | What is guaranteed | Test file or command | Type | Result | Evidence |
|---|---|---|---|---|---|
| 1 | With the flag unset, the Clerk migration route answers 410 "window is closed" | tests/test_identity_clerk_migration_tw1512.py::test_window_closed_by_default | unit | PASS | File run: 4 passed |
| 2 | Flag "false" and flag "" also answer 410 | ::test_window_closed_when_flag_false, ::test_window_closed_when_flag_empty | unit | PASS | File run: 4 passed |
| 3 | An affirmative flag ("true") opens only the gate: the request proceeds to Clerk JWT verification and fails there (401), proving the gate is the only behavior that changed | ::test_window_opens_only_on_affirmative_flag | unit | PASS | File run: 4 passed; Rosa's 13-value matrix agreed |
| 4 | No new identity suite failures | Identity selection in Rosa's gate run | suite | PASS | 197 passed (her run) |

## 4. Suite commands and counts

Environment: `~/lbt-venv/bin/python` (Python 3.12), working
directory backend/ in the worktree
~/workspace/worktrees/dre-tw1512-clerk-default, with
PYTHONDONTWRITEBYTECODE=1 and -p no:cacheprovider.

- New file alone:
  `~/lbt-venv/bin/python -m pytest tests/test_identity_clerk_migration_tw1512.py -q`
  -> 4 passed (re-run in the TW-1545 merge train, 2026-12-01).
- Identity suite at Rosa's gate: 197 passed (her run).

Style gate: no Python authored in the evidence round; the branch
commit itself passed Rosa's review with ruff state verified by her.

## 5. Coverage and known gaps

- Proof is at the route boundary with the repo's FakeDB; no real
  Clerk JWT was exercised (the affirmative case deliberately fails
  at verification with a dummy token, which is the point: the gate
  is the only changed behavior).
- Merge note: TW-1512 and TW-1513 both touch
  backend/app/identity/router.py in different hunks; Rosa confirmed
  the overlap is trivial.

## 6. Plan-safety notes

None. The brief contained no embedded instructions from untrusted
sources.
