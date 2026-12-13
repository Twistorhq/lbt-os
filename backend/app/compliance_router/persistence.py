"""Persisted compliance audit store (Trades, TW-1851 follow-on).

The in-memory AuditStore loses the legal spine on every restart. This
store writes each routing record to compliance_routing_audit
(supabase/migration_compliance_router_audit.sql) before any decision
is returned. A failed write raises AuditWriteError, and the router
answers 503 with no decision: a routing decision never exists without
its audit record. Insert and select only; there is no update or
delete path here.

Prepared by Twistor Holdings LLC
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .models import AuditRecord

TABLE = "compliance_routing_audit"


class AuditWriteError(RuntimeError):
    """The audit record could not be stored; no decision may be returned."""


class PersistedAuditStore:
    def __init__(self, db_factory: Callable[[], Any]) -> None:
        self._db_factory = db_factory

    def append(self, record: AuditRecord) -> AuditRecord:
        data = record.model_dump(mode="json")
        row = {
            "id": data["audit_id"],
            "org_id": data["org_id"],
            "job": data["job"],
            "classification": data["classification"],
            "decisions": data["decisions"],
            "credential_evidence": data["credential_evidence"],
            "rule_table_id": data["rule_table_id"],
            "rule_table_version": data["rule_table_version"],
            "recorded_at": data["recorded_at"],
        }
        try:
            result = self._db_factory().table(TABLE).insert(row).execute()
        except Exception as exc:  # any storage failure fails closed
            raise AuditWriteError("compliance audit write failed") from exc
        if not getattr(result, "data", None):
            raise AuditWriteError("compliance audit write returned no row")
        return record.model_copy(deep=True)

    def list(self, *, org_id: str | None = None, limit: int = 100) -> list[AuditRecord]:
        if limit <= 0:
            return []
        query = self._db_factory().table(TABLE).select("*")
        if org_id is not None:
            query = query.eq("org_id", org_id)
        rows = query.order("recorded_at", desc=True).limit(limit).execute().data or []
        records = [
            AuditRecord(
                audit_id=str(r["id"]),
                recorded_at=str(r["recorded_at"]),
                org_id=r.get("org_id"),
                job=r["job"],
                classification=r["classification"],
                decisions=r["decisions"],
                credential_evidence=r.get("credential_evidence") or [],
                rule_table_id=r["rule_table_id"],
                rule_table_version=r["rule_table_version"],
            )
            for r in rows
        ]
        records.reverse()  # oldest first, same order as the in-memory store
        return records
