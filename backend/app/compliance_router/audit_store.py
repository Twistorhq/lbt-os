"""Supabase-backed compliance audit store (TW-1861).

The audit log is the product's legal spine, so in production it
persists to the compliance_routing_audit table
(supabase/migration_compliance_router_audit.sql) instead of process
memory. Append failures raise: history is never silently dropped.
Prepared by Twistor Holdings LLC
"""

from .models import AuditRecord

TABLE = "compliance_routing_audit"


class SupabaseAuditStore:
    """Append-only store over Supabase (service role, server-side)."""

    def __init__(self, client=None):
        if client is None:
            from ..database import get_db

            client = get_db()
        self._client = client

    def append(self, record: AuditRecord) -> AuditRecord:
        row = {
            "id": record.audit_id,
            "org_id": record.org_id,
            "job": record.job.model_dump(mode="json"),
            "classification": record.classification.model_dump(mode="json"),
            "decisions": [d.model_dump(mode="json") for d in record.decisions],
            "credential_evidence": record.credential_evidence,
            "rule_table_id": record.rule_table_id,
            "rule_table_version": record.rule_table_version,
            "recorded_at": record.recorded_at,
        }
        self._client.table(TABLE).insert(row).execute()
        return record.model_copy(deep=True)

    def list(self, *, org_id: str | None = None, limit: int = 100) -> list[AuditRecord]:
        if limit <= 0:
            return []
        if org_id is None:
            raise ValueError("org_id is required: audit list is tenant-scoped")
        query = self._client.table(TABLE).select("*").eq("org_id", org_id)
        result = query.order("recorded_at", desc=True).limit(limit).execute()
        rows = list(reversed(result.data or []))
        return [
            AuditRecord(
                audit_id=row["id"],
                recorded_at=str(row["recorded_at"]),
                org_id=row.get("org_id"),
                job=row["job"],
                classification=row["classification"],
                decisions=row["decisions"],
                credential_evidence=row.get("credential_evidence") or [],
                rule_table_id=row["rule_table_id"],
                rule_table_version=row["rule_table_version"],
            )
            for row in rows
        ]
