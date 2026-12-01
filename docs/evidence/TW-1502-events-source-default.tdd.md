# TW-1502 TDD Evidence: new event sources default to prohibited and inactive

Prepared by Twistor Holdings LLC

## 1. Source

Ticket TW-1502, from the Claude Code Phase 1 review of the Twistor
Social app surface in lbt-os (finding X7, Major; adjacent to the
reviewed scope, read by events_index/gate.py and pipeline.py):
supabase/migration_events_v1.sql:70 set evt_sources.terms_posture to
DEFAULT 'index_facts', the cleared posture, and active to TRUE. A
source added without an explicit posture could therefore be fetched
and publish before anyone cleared its terms, inverting the standing
terms-clearance doctrine (terms are read and cleared before a source
is named addable; the TW-1416 / TW-1418 source-verdict line).

Rosa's gate on this branch (at 94c6013) was PASS WITH NITS. The
single nit is this report: the ticket comment carried the test
evidence, but no docs/evidence file was committed. This closing
commit adds the report only; the code Rosa reviewed does not change.

## 2. Task report

### Commit 94c6013: fail-closed defaults in a new migration

- supabase/migration_events_v2.sql (NEW file; the applied
  migration_events_v1.sql is untouched): exactly two statements,
  ALTER TABLE evt_sources ALTER COLUMN terms_posture SET DEFAULT
  'prohibited' and ALTER COLUMN active SET DEFAULT FALSE. No CREATE,
  UPDATE, DELETE, or INSERT anywhere in the file: existing rows keep
  their recorded postures and active flags, and only future inserts
  get the fail-closed defaults. SET DEFAULT is a pure metadata
  change, so the migration is idempotent and safe to re-run. The
  header records the doctrine it restores.
- No Python code changes. The provenance gate and ingest pipeline
  already refuse a prohibited source; this branch makes prohibited
  the posture a source is born with.

Tests added in this commit, all in
backend/tests/test_events_source_default_tw1502.py (4 tests). The
tests parse the defaults out of the v2 SQL itself rather than
hard-coding them, then materialize the row an insert naming neither
column would produce:

- test_defaults_are_fail_closed (the parsed defaults are
  'prohibited' and FALSE)
- test_v2_changes_defaults_only (no CREATE TABLE and no
  UPDATE/DELETE/INSERT in the file)
- test_gate_refuses_a_default_source (the provenance gate refuses
  the materialized default row with no_indexable_source)
- test_default_source_is_never_ingested (the pipeline reports
  skipped_prohibited, the fetcher is never called, zero listings)

## 3. Guarantees

| # | What is guaranteed | Test file or command | Type | Result | Evidence |
|---|---|---|---|---|---|
| 1 | A source inserted without an explicit posture or active flag is born 'prohibited' and inactive | tests/test_events_source_default_tw1502.py::test_defaults_are_fail_closed (defaults parsed from the migration SQL itself) | unit | PASS | TW-1502 file in selection run: 631 passed / 8 skipped |
| 2 | The v2 migration changes defaults only: no table creation, no data rewrite; existing rows keep their recorded postures | tests/test_events_source_default_tw1502.py::test_v2_changes_defaults_only; grep over migration_events_v2.sql (0 statement-leading CREATE/UPDATE/DELETE/INSERT, verified by Rosa) | unit + inspection | PASS | Same run; Rosa gate comment on TW-1502 |
| 3 | A posture-less source never publishes: the provenance gate refuses it with no_indexable_source | tests/test_events_source_default_tw1502.py::test_gate_refuses_a_default_source | unit | PASS | Same run |
| 4 | A posture-less source is never ingested: skipped_prohibited, fetcher never called, zero listings | tests/test_events_source_default_tw1502.py::test_default_source_is_never_ingested | unit | PASS | Same run |
| 5 | The gate is discriminating, not a blanket refusal: a cleared source (index_facts, active) still publishes, and a prohibited source is refused even with active=True, so the posture itself does the work | Rosa's control probes at the gate | probe | PASS | Rosa gate comment on TW-1502 |
| 6 | No new suite failures from the commit | Selection runs, section 4 | suite | PASS | 631 passed / 8 skipped = pristine baseline 627/8 + the 4 new tests |

## 4. Suite commands and counts

Environment for every run quoted here: `~/lbt-venv/bin/python`
(Python 3.12.3, populated from backend/requirements.txt +
requirements-speedstd.txt + pytest), working directory backend/ in
the worktree ~/workspace/worktrees/dre-tw1502-events-default.

The Social + events selection used across this wave:

- `~/lbt-venv/bin/python -m pytest tests -q -k "social or events"`
  -> 631 passed / 8 skipped at 94c6013 (2,856 deselected).
  Baseline on pristine e31a923 under the same selection:
  627 passed / 8 skipped. The delta is exactly the 4 new tests;
  zero new failures.

Rosa's gate run at 94c6013 returned the identical counts
independently. Reproduced for this report (2026-11-30) at 94c6013:
631 passed / 8 skipped, identical.

Style gate: `ruff check` clean and `ruff format --check` clean on
the new test file (the only Python file touched), verified by the
builder and re-run by Rosa.

## 5. Coverage and known gaps

- This branch changes the repo only. Applying migration_events_v2
  to the production database is a separate founder-gated step, like
  every Social migration; until it is applied, production inserts
  still default to the v1 posture. This report's verdict covers the
  repo change, as Rosa's gate did.
- The fix is prospective by design: sources already recorded with a
  posture keep it. A one-time audit of existing evt_sources rows
  against the TW-1416 / TW-1418 verdicts is an operations check, not
  part of this branch.

## 6. Plan-safety notes

None. The brief contained no embedded instructions from untrusted
sources; the Phase 1 finding and Rosa's gate notes were treated as
data and verified against the code and the v1 migration text (the
'index_facts' default at migration_events_v1.sql:70 read firsthand
before the v2 file was written).
