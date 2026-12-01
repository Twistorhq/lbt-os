# TW-1499 TDD Evidence: the Safety Desk role works welfare cases without voice standing

Prepared by Twistor Holdings LLC

## 1. Source

Ticket TW-1499, finding X4 of the Claude Code review wave.
Founder ruling of 2026-12-01 09:41 MST, recorded on TW-1499:
the Safety Desk role gets safety-tool access without full voice
standing. Scope, exactly: a desk staffer may open welfare cases
and see the case subject's trusted contacts, audit-logged,
nothing broader.

Rosa's gate on the build (2026-12-01): PASS WITH NITS, with one
MAJOR required before merge: the branch carried no
docs/evidence file; the record lived only in the ticket comment
and the commit message. This document is that fix. The same
round adds Rosa's optional minor: a test pinning that a BANNED
desk actor is refused the welfare-case open (section 2).

## 2. Task report

Branch zeke/tw-1499-safety-role-access, off origin/main 86371ea,
worktree ~/workspace/repos/lbt-os-zeke-tw1499. Build commit
f01a641; this evidence file and the banned-actor pin land in the
fix-round commit on top of it.

- backend/app/social/service.py: new get_welfare_case(db,
  actor_id, report_id). The gate is _require_desk alone (active
  rsn_safety_staff row, staff or safety_lead, not banned, not
  suspended) with NO voice-standing requirement, so a staffer
  whose own verification lapsed keeps role access. Returns the
  case plus the subject's trusted contacts in the member
  projection (name + relationship only; the channel stays
  hash-only at rest and is never exposed). Every successful open
  writes an rsn_audit_log row (action welfare_case.opened)
  through the existing _audit path; refused opens write none.
- backend/app/social/router.py: GET
  /safety/reports/{report_id}/welfare-case, house shape,
  300/minute.
- backend/tests/test_social_welfare_case_access_tw1499.py:
  16 tests at build, RED first (section 4); 17 after this fix
  round.

Behavior decisions, stated plainly for the gate:
- Desk-queue-or-mine: welfare cases are created unassigned, so
  "assigned to the Safety Desk" is read as a case in the desk
  queue (unassigned) or assigned to the opener. A case claimed
  by another reviewer is refused. Rosa endorsed this reading at
  the gate.
- Fix-round pin (Rosa's optional minor):
  test_banned_staffer_still_refused. The staffer holds full
  voice standing AND an active desk row, with the identity
  anchor's is_banned set, so the ban alone does the refusing;
  the test also asserts the refusal writes no audit row. The
  refusal is inherited from _require_desk (_require_not_banned
  runs before the role check); the pin was green on arrival, as
  expected for a pin of inherited behavior exercised end to end
  through get_welfare_case.
- Out of scope, untouched: the member-side half of the original
  X4 finding. A suspended or lapsed MEMBER still cannot file a
  report (create_report keeps _require_voice) or use member-side
  safety surfaces. The ruling scoped the fix to the Safety Desk
  role; the member-side lockout needs its own ruling.
- No migration. No paywall, RLS, or fail-closed changes.

## 3. Guarantees

All tests are in tests/test_social_welfare_case_access_tw1499.py
unless a row says otherwise. File run after the fix round:
17 passed.

| # | What is guaranteed | Test | Type | Result |
|---|---|---|---|---|
| 1 | A desk staffer with no voice standing opens an unassigned (desk-queue) welfare case | ::TestDeskRoleWithoutVoice::test_lapsed_staffer_opens_unassigned_welfare_case | unit | PASS |
| 2 | A desk staffer with no voice standing opens a case assigned to them | ::TestDeskRoleWithoutVoice::test_lapsed_staffer_opens_case_assigned_to_them | unit | PASS |
| 3 | A safety_lead with no voice standing opens a welfare case | ::TestDeskRoleWithoutVoice::test_lapsed_lead_opens_welfare_case | unit | PASS |
| 4 | The open returns the subject's trusted contacts as name + relationship only; no channel and no channel hash on the wire | ::TestCaseTrustedContacts::test_open_returns_subject_trusted_contacts | unit | PASS |
| 5 | A case whose subject has no contact on file returns an empty contact list | ::TestCaseTrustedContacts::test_open_case_without_contact_on_file_returns_empty | unit | PASS |
| 6 | A case claimed by another reviewer is refused | ::TestCaseScope::test_case_assigned_to_another_reviewer_is_refused | unit | PASS |
| 7 | A non-welfare report is refused through this path | ::TestCaseScope::test_non_welfare_report_is_refused | unit | PASS |
| 8 | A bystander member's contacts never ride along on the case | ::TestCaseScope::test_other_members_contacts_never_ride_along | unit | PASS |
| 9 | The subject never opens their own case, even holding a desk row | ::TestCaseScope::test_subject_cannot_open_their_own_case | unit | PASS |
| 10 | An unknown case id is a not-found, not an open | ::TestCaseScope::test_unknown_case_is_not_found | unit | PASS |
| 11 | A plain member with full voice standing but no desk row is refused | ::TestNonDeskActors::test_plain_member_with_full_voice_cannot_open | unit | PASS |
| 12 | An inactive staff row is refused | ::TestNonDeskActors::test_inactive_staff_row_cannot_open | unit | PASS |
| 13 | An ambassador is refused (welfare cases are staff-queue only) | ::TestNonDeskActors::test_ambassador_cannot_open_welfare_case | unit | PASS |
| 14 | A suspended staffer is still refused (the ruling lifts the voice requirement, not a suspension) | ::TestNonDeskActors::test_suspended_staffer_still_refused | unit | PASS |
| 15 | A banned staffer is still refused, and the refusal writes no audit row (fix-round pin, Rosa's minor) | ::TestNonDeskActors::test_banned_staffer_still_refused | unit | PASS |
| 16 | Exactly one rsn_audit_log row per successful open, actor and target named, detail hashed | ::TestAuditTrail::test_open_writes_one_audit_row | unit | PASS |
| 17 | A refused open writes no audit row | ::TestAuditTrail::test_refused_open_writes_no_audit_row | unit | PASS |
| 18 | No new suite failures attributable to this branch | Full backend suite, section 4 | suite | PASS (see the flake note) |

## 4. Suite runs (~/lbt-venv, this worktree)

- RED, at build, before the implementation: pytest
  tests/test_social_welfare_case_access_tw1499.py: all 16
  tests failed on the missing get_welfare_case function.
- New file after the implementation (build): 16 passed.
- Fix round, before writing this document: the file re-ran at
  16 passed; with the banned-actor pin added: 17 passed. Ruff
  clean on the test file.
- Neighboring Social suites (fix round):
  test_social_safety_desk.py,
  test_social_welfare_escalation_tw1496.py,
  test_social_router.py, test_social_reveal_sanction_tw1498.py,
  test_social_safety.py: 114 passed, 0 failed. (The build's
  combined run of the four named neighbor suites was 111/111;
  the fix-round run adds test_social_safety.py to the set.)
- Full backend suite (build, commit f01a641): 3,554 passed /
  0 failed against the merged-main baseline 3,538 passed /
  0 failed; the delta is exactly the 16 new tests.
- Full backend suite (fix round): 3,553 passed, 2 failed,
  78 skipped in 249.18s. Flake note: the 2 failures are
  test_agent_runtime.py::TestTollBudget::
  test_killed_worker_resumes_no_rerun_no_double_toll and
  test_durable_turns.py::
  test_attempts_counter_counts_every_handler_run, both
  timing-sensitive, both in files this branch does not touch,
  and both failing while several unrelated suites ran
  concurrently on the shared sandbox. Re-run standalone
  immediately after: 603 passed, 0 failed across the two files.
  The branch's own delta against baseline is exactly its 17
  tests, all green.

## 5. Plan-safety notes

- Migrations: none. This branch changes no schema.
- The contact channel is never exposed by this surface: hash
  only at rest, name + relationship on the wire (guarantee 4).
- NOT merged. With this evidence file landed, the branch is
  merge-ready pending Rex's retest sign-off and the founder's
  merge word.
