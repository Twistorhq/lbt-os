"""supabase/MIGRATION_ORDER.txt is complete and dependency-safe.

Reads SQL text only; touches no database.
Prepared by Twistor Holdings LLC
"""

from __future__ import annotations

import re
from pathlib import Path

SUPABASE = Path(__file__).resolve().parents[2] / "supabase"
CT = re.compile(
    r"create\s+table\s+(?:if\s+not\s+exists\s+)?(?:public\.)?\"?(\w+)", re.I
)
CF = re.compile(r"create\s+(?:or\s+replace\s+)?function\s+(?:public\.)?(\w+)", re.I)
WORD = re.compile(r"\b(\w+)\b")
LAST = "migration_rls_deny_all_tw710.sql"


def _strip(sql: str) -> str:
    sql = re.sub(r"--[^\n]*", "", sql)
    sql = re.sub(r"/\*.*?\*/", "", sql, flags=re.S)
    return re.sub(r"'(?:[^']|'')*'", "''", sql)


def _order() -> list[str]:
    lines = (SUPABASE / "MIGRATION_ORDER.txt").read_text(encoding="utf-8").splitlines()
    return [ln.strip() for ln in lines if ln.strip() and not ln.startswith("#")]


def _texts() -> dict[str, str]:
    return {
        p.name: _strip(p.read_text(encoding="utf-8")) for p in SUPABASE.glob("*.sql")
    }


def test_every_sql_file_listed_exactly_once():
    order = _order()
    assert len(order) == len(set(order)), "duplicate entry"
    assert set(order) == set(_texts()), {
        "unlisted": sorted(set(_texts()) - set(order)),
        "missing_file": sorted(set(order) - set(_texts())),
    }


def test_schema_first_and_deny_all_rls_last():
    order = _order()
    assert order[0] == "schema.sql"
    assert order[-1] == LAST


def test_documented_ordering_facts():
    order = _order()
    assert order.index("migration_add_clerk_user_id.sql") < order.index(
        "migration_org_clerk_user_unique_tw1323.sql"
    )


def test_every_used_table_or_function_is_created_earlier():
    texts, order = _texts(), _order()
    created: dict[str, str] = {}
    for name in order:
        for obj in CT.findall(texts[name]) + CF.findall(texts[name]):
            created.setdefault(obj.lower(), name)
    position = {name: i for i, name in enumerate(order)}
    problems = []
    for name in order:
        own = {o.lower() for o in CT.findall(texts[name]) + CF.findall(texts[name])}
        for word in {w.lower() for w in WORD.findall(texts[name])} - own:
            maker = created.get(word)
            if maker and position[maker] > position[name]:
                problems.append(f"{name} uses {word} from later {maker}")
    assert problems == []
