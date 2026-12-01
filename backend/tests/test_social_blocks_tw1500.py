"""TW-1500 (Phase 1 finding X5): members can block, and the block
they write is honored by the enforcement paths that already existed.

Before this fix, six code paths enforced blocks through
_blocked_between, but no route or service function ever wrote
rsn_blocks, so the enforcement was dead code and members could not
block anyone.

Covered here: the writer (row shape, idempotency, self-block
refusal, voice gate), the unblock, and three enforcement paths
proving a written block bites: group visibility (service.py group
gate), join refusal, and event view. Blocking is mutual invisibility
(Section 4), so the blocked member loses sight of the blocker's
group too.

NOT covered, by design: attendee-versus-attendee effects (founder's
open Q3).
"""

from __future__ import annotations

from uuid import UUID

import pytest
from test_social_core_loop import FakeDb, add_member, join, make_event, make_group

from app.social import models, service


@pytest.fixture()
def db():
    return FakeDb()


def _block(db, blocker, blocked):
    return service.block_member(
        db, UUID(blocker), models.BlockCreate(user_id=UUID(blocked))
    )


class TestBlockWriter:
    def test_block_writes_row_and_returns_it(self, db):
        blocker = add_member(db)
        blocked = add_member(db)
        out = _block(db, blocker, blocked)
        assert out["blocker_id"] == blocker
        assert out["blocked_id"] == blocked
        rows = db.rows("rsn_blocks")
        assert len(rows) == 1
        assert rows[0]["blocker_id"] == blocker
        assert rows[0]["blocked_id"] == blocked
        assert service._blocked_between(db, blocker, blocked) is True

    def test_block_is_idempotent(self, db):
        blocker = add_member(db)
        blocked = add_member(db)
        first = _block(db, blocker, blocked)
        second = _block(db, blocker, blocked)
        assert second["id"] == first["id"]
        assert len(db.rows("rsn_blocks")) == 1

    def test_cannot_block_self(self, db):
        member = add_member(db)
        with pytest.raises(service.ConflictError):
            _block(db, member, member)
        assert db.rows("rsn_blocks") == []

    def test_block_requires_voice(self, db):
        ghost = add_member(db, tier=None)
        other = add_member(db)
        with pytest.raises(service.ForbiddenError):
            _block(db, ghost, other)
        assert db.rows("rsn_blocks") == []

    def test_unblock_removes_row_and_is_idempotent(self, db):
        blocker = add_member(db)
        blocked = add_member(db)
        _block(db, blocker, blocked)
        out = service.unblock_member(db, UUID(blocker), UUID(blocked))
        assert out == {"blocked_id": blocked, "blocked": False}
        assert db.rows("rsn_blocks") == []
        # A retry is a no-op success, not an error.
        again = service.unblock_member(db, UUID(blocker), UUID(blocked))
        assert again["blocked"] is False


class TestBlockEnforcement:
    def test_block_hides_their_group_from_blocker(self, db):
        host = add_member(db, standing="regular")
        group = make_group(db, host)
        member = add_member(db)
        # Visible before the block.
        assert service.get_group(db, member, group["id"])["id"] == group["id"]
        _block(db, member, host)
        with pytest.raises(service.NotFoundError):
            service.get_group(db, member, group["id"])

    def test_block_is_mutual_blocked_loses_blockers_group(self, db):
        owner = add_member(db, standing="regular")
        group = make_group(db, owner)
        member = add_member(db)
        join(db, group, member)
        _block(db, owner, member)
        # The member blocked the owner in effect too: the owner's
        # group answers the member exactly like a nonexistent one.
        with pytest.raises(service.NotFoundError):
            service.get_group(db, member, group["id"])

    def test_block_refuses_join(self, db):
        host = add_member(db, standing="regular")
        group = make_group(db, host)
        member = add_member(db)
        _block(db, member, host)
        with pytest.raises(service.NotFoundError):
            service.join_group(db, member, group["id"])

    def test_block_hides_event_from_blocker(self, db):
        host = add_member(db, standing="regular")
        group = make_group(db, host)
        event = make_event(db, host, group)
        member = add_member(db)
        join(db, group, member)
        assert service.get_event(db, member, event["id"])["id"] == event["id"]
        _block(db, member, host)
        with pytest.raises(service.NotFoundError):
            service.get_event(db, member, event["id"])

    def test_unblock_restores_visibility(self, db):
        host = add_member(db, standing="regular")
        group = make_group(db, host)
        member = add_member(db)
        _block(db, member, host)
        with pytest.raises(service.NotFoundError):
            service.get_group(db, member, group["id"])
        service.unblock_member(db, UUID(member), UUID(host))
        assert service.get_group(db, member, group["id"])["id"] == group["id"]
