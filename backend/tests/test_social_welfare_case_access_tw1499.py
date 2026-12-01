"""TW-1499 (Social X4): the Safety Desk role works welfare cases
without holding full voice standing (founder ruling, Dec 1 2026).

The gap this pins: the desk's working view of a welfare case did
not exist. The queue lists cases, but the trusted-contact info a
desk worker needs to work a case was reachable only by the member
themselves (list_trusted_contacts is self-scoped), so a staffer
whose own verification had lapsed, or who simply was not the
member, had no lawful path to the one fact a welfare case turns
on: who to reach for this member.

The ruling's scope, exactly:
- a member holding an active Safety Desk role (rsn_safety_staff:
  staff or safety_lead) may open a welfare case that sits in the
  desk queue (unassigned) or is assigned to them, and read the
  case subject's trusted contacts, WITHOUT voice standing (no T2
  verdict, no live age band) of their own;
- nothing outside case scope: not a non-welfare report, not a
  case another reviewer holds, not another member's contacts,
  never the subject working their own case;
- a non-desk member gets nothing, and neither does an ambassador
  (welfare cases are staff-queue only by design);
- every successful open writes an rsn_audit_log row.

Unchanged by design: _require_desk still refuses a banned or
suspended desk actor, the contact channel is never exposed (hash
only at rest, name + relationship on the wire), and the safety
core stays unpaywalled.
"""

from __future__ import annotations

from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from test_social_checkin_loop import START, _attendee, _checkin
from test_social_core_loop import FakeDb, add_member, make_event, make_group

from app.social import models, service

NOW = START + timedelta(minutes=61)


@pytest.fixture()
def db():
    return FakeDb()


@pytest.fixture()
def host(db):
    return add_member(db, standing="regular")


@pytest.fixture()
def group(db, host):
    return make_group(db, host)


@pytest.fixture()
def event(db, host, group):
    return make_event(db, host, group, starts_at=START)


def _add_staff_row(db, user_id, *, role="staff", status="active"):
    db.seed(
        "rsn_safety_staff",
        {"user_id": user_id, "role": role, "status": status},
    )
    return user_id


def _lapsed_staffer(db, *, role="staff", status="active"):
    """A Safety Desk role holder with NO voice standing: no
    verification state row at all (tier=None), so can_write is
    False and there is no live age band. This is the member the
    X4 finding locked out."""
    user_id = add_member(db, tier=None)
    ctx = service.get_member_context(db, user_id)
    assert ctx.can_write is False
    assert ctx.band_rank == 0
    return _add_staff_row(db, user_id, role=role, status=status)


def _welfare_case(db, group, event, *, contact_name="Aunt May"):
    """Drive the real TW-1496 flow: a checked-in attendee with a
    trusted contact answers need_help; the server opens the case.
    Returns (member_id, case_row)."""
    uid = _attendee(db, group, event)
    _checkin(db, uid, event)
    if contact_name is not None:
        service.add_trusted_contact(
            db,
            uid,
            models.TrustedContactCreate(
                contact_name=contact_name,
                contact_channel="+1 (303) 555-0100",
                relationship="aunt",
            ),
            now=NOW,
        )
    service.respond_welfare_check(
        db,
        uid,
        models.WelfareResponseIn(event_id=event["id"], response="need_help"),
        now=NOW,
    )
    cases = [
        r
        for r in db.rows("rsn_reports")
        if str(r.get("description") or "").startswith("WELFARE ESCALATION")
    ]
    assert len(cases) == 1
    return uid, cases[0]


def _open(db, actor_id, case_id):
    return service.get_welfare_case(db, UUID(actor_id), UUID(case_id), now=NOW)


def _audit_rows(db, action="welfare_case.opened"):
    return [r for r in db.rows("rsn_audit_log") if r.get("action") == action]


# ---------------------------------------------------------------------------
# (1) The ruling: desk role, no voice standing, case opens.
# ---------------------------------------------------------------------------


class TestDeskRoleWithoutVoice:
    def test_lapsed_staffer_opens_unassigned_welfare_case(self, db, group, event):
        member, case = _welfare_case(db, group, event)
        staffer = _lapsed_staffer(db)
        out = _open(db, staffer, case["id"])
        assert out["case"]["id"] == case["id"]
        assert out["case"]["subject_user_id"] == member

    def test_lapsed_staffer_opens_case_assigned_to_them(self, db, group, event):
        member, case = _welfare_case(db, group, event)
        staffer = _lapsed_staffer(db)
        service.claim_report(db, UUID(staffer), UUID(case["id"]), now=NOW)
        out = _open(db, staffer, case["id"])
        assert out["case"]["id"] == case["id"]
        assert out["case"]["assigned_to"] == staffer

    def test_lapsed_lead_opens_welfare_case(self, db, group, event):
        member, case = _welfare_case(db, group, event)
        lead = _lapsed_staffer(db, role="safety_lead")
        out = _open(db, lead, case["id"])
        assert out["case"]["id"] == case["id"]


# ---------------------------------------------------------------------------
# (2) Trusted contacts for the case are readable through the case.
# ---------------------------------------------------------------------------


class TestCaseTrustedContacts:
    def test_open_returns_subject_trusted_contacts(self, db, group, event):
        member, case = _welfare_case(db, group, event)
        staffer = _lapsed_staffer(db)
        out = _open(db, staffer, case["id"])
        contacts = out["trusted_contacts"]
        assert len(contacts) == 1
        assert contacts[0]["contact_name"] == "Aunt May"
        assert contacts[0]["relationship"] == "aunt"
        # The channel is hash-only at rest and never on the wire.
        assert "contact_channel_hash" not in contacts[0]
        assert "contact_channel" not in contacts[0]

    def test_open_case_without_contact_on_file_returns_empty(self, db, group, event):
        member, case = _welfare_case(db, group, event, contact_name=None)
        staffer = _lapsed_staffer(db)
        out = _open(db, staffer, case["id"])
        assert out["trusted_contacts"] == []


# ---------------------------------------------------------------------------
# (3) Nothing outside case scope.
# ---------------------------------------------------------------------------


class TestCaseScope:
    def test_case_assigned_to_another_reviewer_is_refused(self, db, group, event):
        member, case = _welfare_case(db, group, event)
        holder = _lapsed_staffer(db)
        other = _lapsed_staffer(db)
        service.claim_report(db, UUID(holder), UUID(case["id"]), now=NOW)
        with pytest.raises(service.ForbiddenError):
            _open(db, other, case["id"])

    def test_non_welfare_report_is_refused(self, db, group, event):
        reporter = add_member(db)
        subject = add_member(db, standing="regular")
        report = service.create_report(
            db,
            UUID(reporter),
            models.ReportCreate(
                target_type="user",
                target_id=UUID(subject),
                subject_user_id=UUID(subject),
                category="harassment",
                description="something happened at the meetup",
            ),
            now=NOW,
        )
        staffer = _lapsed_staffer(db)
        with pytest.raises(service.ForbiddenError):
            _open(db, staffer, report["id"])

    def test_other_members_contacts_never_ride_along(self, db, group, event):
        member, case = _welfare_case(db, group, event)
        bystander = add_member(db)
        service.add_trusted_contact(
            db,
            bystander,
            models.TrustedContactCreate(
                contact_name="Uncle Bystander",
                contact_channel="+1 (303) 555-0199",
                relationship="uncle",
            ),
            now=NOW,
        )
        staffer = _lapsed_staffer(db)
        out = _open(db, staffer, case["id"])
        names = [c["contact_name"] for c in out["trusted_contacts"]]
        assert names == ["Aunt May"]

    def test_subject_cannot_open_their_own_case(self, db, group, event):
        member, case = _welfare_case(db, group, event)
        # Even if the subject somehow holds a desk row, a welfare
        # case is never worked by its own subject (the TW-940
        # fix-round-1 rule, applied to the new surface).
        _add_staff_row(db, member)
        with pytest.raises(service.ForbiddenError):
            _open(db, member, case["id"])

    def test_unknown_case_is_not_found(self, db, group, event):
        staffer = _lapsed_staffer(db)
        with pytest.raises(service.NotFoundError):
            _open(db, staffer, str(uuid4()))


# ---------------------------------------------------------------------------
# (4) No desk role, no access.
# ---------------------------------------------------------------------------


class TestNonDeskActors:
    def test_plain_member_with_full_voice_cannot_open(self, db, group, event):
        member, case = _welfare_case(db, group, event)
        outsider = add_member(db)  # full voice standing, no desk row
        ctx = service.get_member_context(db, outsider)
        assert ctx.can_write is True
        with pytest.raises(service.ForbiddenError):
            _open(db, outsider, case["id"])

    def test_inactive_staff_row_cannot_open(self, db, group, event):
        member, case = _welfare_case(db, group, event)
        former = _lapsed_staffer(db, status="inactive")
        with pytest.raises(service.ForbiddenError):
            _open(db, former, case["id"])

    def test_ambassador_cannot_open_welfare_case(self, db, group, event):
        member, case = _welfare_case(db, group, event)
        ambassador = add_member(db, standing="pillar")
        db.seed(
            "rsn_ambassadors",
            {"user_id": ambassador, "metro": "denver", "status": "active"},
        )
        with pytest.raises(service.ForbiddenError):
            _open(db, ambassador, case["id"])

    def test_suspended_staffer_still_refused(self, db, group, event):
        # The ruling removes the VOICE requirement for the desk
        # role; it does not lift a desk actor's own suspension.
        member, case = _welfare_case(db, group, event)
        staffer = _lapsed_staffer(db)
        db.seed(
            "rsn_sanctions",
            {
                "user_id": staffer,
                "level": "suspension",
                "status": "active",
                # Far-future expiry, the test_social_safety_desk
                # seed pattern: enforcement resolves "now" from the
                # wall clock, so the seed must outlive it to bind.
                "expires_at": NOW + timedelta(days=365),
            },
        )
        with pytest.raises(service.ForbiddenError):
            _open(db, staffer, case["id"])

    def test_banned_staffer_still_refused(self, db, group, event):
        # Rosa's optional minor on the TW-1499 gate: the ban refusal
        # is inherited from _require_desk (_require_not_banned runs
        # before the role check); pin it on this surface too. The
        # banned staffer here holds full voice standing AND an
        # active desk row, so the ban alone does the refusing.
        member, case = _welfare_case(db, group, event)
        staffer = add_member(db, banned=True)
        _add_staff_row(db, staffer)
        ctx = service.get_member_context(db, staffer)
        assert ctx.banned is True
        assert ctx.can_write is False
        before = len(_audit_rows(db))
        with pytest.raises(service.ForbiddenError):
            _open(db, staffer, case["id"])
        assert len(_audit_rows(db)) == before


# ---------------------------------------------------------------------------
# (5) Every open is audit-logged through the desk audit path.
# ---------------------------------------------------------------------------


class TestAuditTrail:
    def test_open_writes_one_audit_row(self, db, group, event):
        member, case = _welfare_case(db, group, event)
        staffer = _lapsed_staffer(db)
        before = len(_audit_rows(db))
        _open(db, staffer, case["id"])
        rows = _audit_rows(db)
        assert len(rows) == before + 1
        row = rows[-1]
        assert row["actor"] == staffer
        assert row["target"] == f"report:{case['id']}"
        # Detail is hashed by the audit path, never raw text.
        assert row["detail_hash"] and len(row["detail_hash"]) == 64

    def test_refused_open_writes_no_audit_row(self, db, group, event):
        member, case = _welfare_case(db, group, event)
        outsider = add_member(db)
        before = len(_audit_rows(db))
        with pytest.raises(service.ForbiddenError):
            _open(db, outsider, case["id"])
        assert len(_audit_rows(db)) == before
