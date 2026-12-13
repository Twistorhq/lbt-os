"""TW-1861: compliance audit persistence wiring.

The audit log is the legal spine; in production it must survive a
restart. These tests prove the Supabase-backed store round-trips a
record through a fake client (no network) and that append failures
raise instead of silently dropping history.
Prepared by Twistor Holdings LLC
"""

import pytest

from app.compliance_router import service
from app.compliance_router.audit_store import SupabaseAuditStore


class _FakeQuery:
    def __init__(self, table):
        self._table = table
        self._filters = {}
        self._limit = None
        self._insert_row = None
        self._desc = False

    def insert(self, row):
        self._insert_row = row
        return self

    def select(self, *_args):
        return self

    def eq(self, key, value):
        self._filters[key] = value
        return self

    def order(self, *_args, **kwargs):
        self._desc = kwargs.get("desc", False)
        return self

    def limit(self, value):
        self._limit = value
        return self

    def execute(self):
        if self._insert_row is not None:
            if self._table.fail_insert:
                raise RuntimeError("insert refused")
            self._table.rows.append(dict(self._insert_row))
            return type("R", (), {"data": [self._insert_row]})()
        rows = [
            r
            for r in self._table.rows
            if all(r.get(k) == v for k, v in self._filters.items())
        ]
        rows = sorted(rows, key=lambda r: r["recorded_at"], reverse=self._desc)
        if self._limit is not None:
            rows = rows[: self._limit]
        return type("R", (), {"data": rows})()


class _FakeTable:
    def __init__(self):
        self.rows = []
        self.fail_insert = False

    def insert(self, row):
        return _FakeQuery(self).insert(row)

    def select(self, *args):
        return _FakeQuery(self).select(*args)


class _FakeClient:
    def __init__(self):
        self.tables = {}

    def table(self, name):
        return self.tables.setdefault(name, _FakeTable())


def _record(org_id="org-1"):
    from app.compliance_router.models import JobIntake, JobTask

    memory = service.AuditStore()
    service.route(
        JobIntake(
            job_id="job-1",
            property_type="one-two-family",
            year_built=1990,
            tasks=[JobTask(task="painting-decoration")],
        ),
        [],
        org_id=org_id,
        store=memory,
    )
    return memory.list(org_id=org_id)[0]


def test_supabase_store_round_trips_record():
    client = _FakeClient()
    store = SupabaseAuditStore(client=client)
    store.append(_record())
    listed = store.list(org_id="org-1")
    assert len(listed) == 1
    assert listed[0].audit_id
    assert listed[0].org_id == "org-1"
    assert store.list(org_id="other-org") == []


def test_supabase_store_append_failure_raises():
    client = _FakeClient()
    store = SupabaseAuditStore(client=client)
    client.table("compliance_routing_audit").fail_insert = True
    with pytest.raises(RuntimeError):
        store.append(_record())


def test_default_store_is_memory_outside_production(monkeypatch):
    monkeypatch.setattr(service, "_default_store", None)
    monkeypatch.setenv("APP_ENV", "development")
    store = service.get_default_store()
    assert isinstance(store, service.AuditStore)
    monkeypatch.setattr(service, "_default_store", None)


def test_supabase_store_list_returns_newest_n_like_memory():
    client = _FakeClient()
    store = SupabaseAuditStore(client=client)
    for i in range(5):
        rec = _record()
        rec.audit_id = f"id-{i}"
        rec.recorded_at = f"2026-12-13T15:0{i}:00+00:00"
        store.append(rec)
    listed = store.list(org_id="org-1", limit=2)
    assert [r.audit_id for r in listed] == ["id-3", "id-4"]
