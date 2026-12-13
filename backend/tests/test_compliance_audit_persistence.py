"""Persisted compliance audit: write before decide, fail closed.

Pure tests with a fake table client; no network.
Prepared by Twistor Holdings LLC
"""

from datetime import date

import pytest

from app.compliance_router import service
from app.compliance_router.models import JobIntake, JobTask
from app.compliance_router.persistence import AuditWriteError, PersistedAuditStore


class _Q:
    def __init__(self, db):
        self.db, self.filters, self.row = db, [], None

    def insert(self, row):
        self.row = row
        return self

    def select(self, *_a):
        return self

    def eq(self, c, v):
        self.filters.append((c, v))
        return self

    def order(self, *_a, **_k):
        return self

    def limit(self, n):
        self.n = n
        return self

    def execute(self):
        if self.db.fail:
            raise RuntimeError("connection refused")

        class R:
            pass

        r = R()
        if self.row is not None:
            self.db.rows.append(self.row)
            r.data = [self.row]
        else:
            rows = [
                x for x in self.db.rows if all(x.get(c) == v for c, v in self.filters)
            ]
            r.data = list(reversed(rows))[: self.n]
        return r


class _DB:
    def __init__(self, fail=False):
        self.rows, self.fail = [], fail

    def table(self, name):
        assert name == "compliance_routing_audit"
        return _Q(self)


def _job(job_id="j1"):
    return JobIntake(
        job_id=job_id,
        property_type="one-two-family",
        tasks=[JobTask(task="painting-decoration")],
    )


def test_route_writes_audit_row_before_returning_decision():
    db = _DB()
    store = PersistedAuditStore(lambda: db)
    result = service.route(
        _job(), [], org_id="org-1", today=date(2026, 12, 13), store=store
    )
    assert len(db.rows) == 1
    assert db.rows[0]["id"] == result.audit_id
    assert db.rows[0]["org_id"] == "org-1"
    assert db.rows[0]["rule_table_version"] == result.classification.rule_table_version


def test_failed_write_raises_and_returns_no_decision():
    store = PersistedAuditStore(lambda: _DB(fail=True))
    with pytest.raises(AuditWriteError):
        service.route(_job(), [], org_id="org-1", store=store)


def test_list_is_org_scoped_and_oldest_first():
    db = _DB()
    store = PersistedAuditStore(lambda: db)
    for i, org in enumerate(["org-1", "org-2", "org-1"]):
        service.route(_job(f"j{i}"), [], org_id=org, store=store)
    records = store.list(org_id="org-1", limit=10)
    assert [r.job.job_id for r in records] == ["j0", "j2"]
    assert store.list(org_id="org-1", limit=0) == []


def test_memory_override_selects_in_memory_store(monkeypatch):
    monkeypatch.setenv("COMPLIANCE_AUDIT_BACKEND", "memory")
    assert isinstance(service.get_default_store(), service.AuditStore)


def test_default_store_is_memory_outside_production(monkeypatch):
    pytest.importorskip("pydantic_settings")
    monkeypatch.delenv("COMPLIANCE_AUDIT_BACKEND", raising=False)
    assert isinstance(service.get_default_store(), service.AuditStore)


def test_store_has_no_update_or_delete_path():
    assert not any(
        hasattr(PersistedAuditStore, n) for n in ("update", "delete", "remove", "clear")
    )
