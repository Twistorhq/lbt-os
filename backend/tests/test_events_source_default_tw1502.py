"""TW-1502 (Phase 1 finding X7): a new event source starts
prohibited and inactive, restoring the terms-clearance doctrine.

migration_events_v1.sql defaulted evt_sources.terms_posture to
'index_facts', the cleared posture, and active to TRUE, so a source
inserted without an explicit posture was fetched and could publish
before anyone cleared its terms. migration_events_v2.sql flips both
defaults; the applied v1 file is never edited.

The behavior tests do not hard-code the expected defaults: they
parse them out of the v2 migration, materialize the source row the
database would produce for an insert that names neither column,
and prove that such a source is never ingested and never publishes.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.social.events_index import gate
from app.social.events_index.models import (
    ListingRecord,
    ListingSourceRecord,
    SourceConfig,
)
from app.social.events_index.pipeline import IngestPipeline
from app.social.events_index.store import MemoryStore

REPO_ROOT = Path(__file__).resolve().parents[2]
EVENTS_V2_SQL_PATH = REPO_ROOT / "supabase" / "migration_events_v2.sql"

NOW = datetime(2026, 10, 20, 12, 0, tzinfo=timezone.utc)


@pytest.fixture(scope="module")
def v2_sql() -> str:
    assert EVENTS_V2_SQL_PATH.exists(), "supabase/migration_events_v2.sql missing"
    return EVENTS_V2_SQL_PATH.read_text()


def _default_posture(v2_sql: str) -> str:
    match = re.search(r"ALTER COLUMN terms_posture SET DEFAULT '(\w+)'", v2_sql)
    assert match, "v2 migration does not set a terms_posture default"
    return match.group(1)


def _default_active(v2_sql: str) -> bool:
    match = re.search(r"ALTER COLUMN active SET DEFAULT (TRUE|FALSE)", v2_sql)
    assert match, "v2 migration does not set an active default"
    return match.group(1) == "TRUE"


def _source_as_inserted(v2_sql: str) -> SourceConfig:
    """The evt_sources row the database materializes when an insert
    names neither terms_posture nor active: the column defaults."""
    return SourceConfig(
        id="src-new",
        name="Unvetted Source",
        kind="ics",
        connector="ics_generic",
        terms_posture=_default_posture(v2_sql),
        attribution_label="Unvetted Source",
        feed_url="https://example.org/feed.ics",
        active=_default_active(v2_sql),
    )


class TestMigrationContract:
    def test_defaults_are_fail_closed(self, v2_sql):
        assert _default_posture(v2_sql) == "prohibited"
        assert _default_active(v2_sql) is False

    def test_v2_changes_defaults_only(self, v2_sql):
        # No new tables, and no statement rewrites existing rows:
        # sources already recorded keep the posture they were
        # given; only future inserts see the new defaults.
        assert "CREATE TABLE" not in v2_sql
        assert not re.search(r"^\s*(UPDATE|DELETE|INSERT)\b", v2_sql, re.MULTILINE)


class TestDefaultSourceNeverPublishes:
    def test_gate_refuses_a_default_source(self, v2_sql):
        source = _source_as_inserted(v2_sql)
        listing = ListingRecord(
            id="lst-1",
            fingerprint="f" * 64,
            title="Storytime",
            starts_at=NOW + timedelta(days=2),
            ends_at=NOW + timedelta(days=2, hours=1),
            venue_id="ven-1",
            category=None,
            status="active",
        )
        row = ListingSourceRecord(
            source_id=source.id,
            source_item_key="item-1",
            source_url="https://example.org/event/1",
            source_organizer_ref=None,
            authority=3,
            fetched_at=NOW - timedelta(hours=1),
            last_seen_at=NOW - timedelta(hours=1),
        )
        decision = gate.gate_decision(listing, [row], {source.id: source}, NOW)
        assert decision.publish is False
        assert decision.reason == "no_indexable_source"

    def test_default_source_is_never_ingested(self, v2_sql):
        store = MemoryStore()
        store.add_source(_source_as_inserted(v2_sql))
        calls = []

        def fetch(_source):
            calls.append(1)
            return ""

        pipe = IngestPipeline(store, {"ics_generic": fetch})
        report = pipe.run_source("src-new", NOW)
        assert report.status == "skipped_prohibited"
        assert calls == []
        assert store.all_listings() == []
