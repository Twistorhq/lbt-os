"""TW-945 item 2: a decided appeal must not be re-filed indefinitely.

Policy (safety.py): at most 2 appeals per target (the original plus
one re-file), and a re-file only after a 30-day cooldown from the
decision. Both bounds are read from the existing rsn_appeals rows;
no migration.
"""
from __future__ import annotations

from datetime import timedelta
from uuid import UUID

import pytest
from test_social_core_loop import NOW, FakeDb
from test_social_safety_desk import add_lead, appeal, sanction, staff_case

from app.social import models, service

AFTER_COOLDOWN = NOW + timedelta(days=31)


def _decide(db, appeal_id, *, when, decision="upheld"):
    reviewer = add_lead(db)
    return service.decide_appeal(
        db, UUID(reviewer), UUID(appeal_id),
        models.AppealDecision(decision=decision, outcome_note="reviewed"),
        now=when,
    )


def _file(db, subject, target_id, *, when):
    return service.create_appeal(
        db, UUID(subject),
        models.AppealCreate(target_type="sanction", target_id=UUID(target_id),
                            statement="please review again"),
        now=when,
    )


class TestAppealRefileLimit:
    def test_refile_inside_cooldown_conflicts(self):
        db = FakeDb()
        staff, _, subject, report = staff_case(db)
        row = sanction(db, staff, report)
        first = appeal(db, subject, "sanction", row["id"])
        _decide(db, first["id"], when=NOW + timedelta(hours=2))
        with pytest.raises(service.ConflictError):
            _file(db, subject, row["id"], when=NOW + timedelta(days=1))

    def test_one_refile_after_cooldown_then_limit_reached(self):
        db = FakeDb()
        staff, _, subject, report = staff_case(db)
        row = sanction(db, staff, report)
        first = appeal(db, subject, "sanction", row["id"])
        _decide(db, first["id"], when=NOW + timedelta(hours=2))
        second = _file(db, subject, row["id"], when=AFTER_COOLDOWN)
        assert second["status"] == "submitted"
        _decide(db, second["id"], when=AFTER_COOLDOWN + timedelta(hours=2))
        with pytest.raises(service.ConflictError):
            _file(db, subject, row["id"], when=AFTER_COOLDOWN + timedelta(days=60))

    def test_pending_appeal_still_conflicts(self):
        db = FakeDb()
        staff, _, subject, report = staff_case(db)
        row = sanction(db, staff, report)
        appeal(db, subject, "sanction", row["id"])
        with pytest.raises(service.ConflictError):
            _file(db, subject, row["id"], when=NOW)
