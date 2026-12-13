"""docs/trades-env.md names every backend setting (names only, no values).

Prepared by Twistor Holdings LLC
"""

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _settings_names() -> set[str]:
    tree = ast.parse((ROOT / "backend/app/config.py").read_text(encoding="utf-8"))
    cls = next(
        n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Settings"
    )
    return {
        n.target.id.upper()
        for n in cls.body
        if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name)
    }


def test_every_setting_is_documented():
    doc = (ROOT / "docs/trades-env.md").read_text(encoding="utf-8")
    listed = set(re.findall(r"`([A-Z][A-Z0-9_]+)`", doc))
    assert sorted(_settings_names() - listed) == []


def test_doc_carries_no_secret_values():
    doc = (ROOT / "docs/trades-env.md").read_text(encoding="utf-8")
    assert not re.search(r"\b(sk|rk|whsec|pk)_(live|test)_[A-Za-z0-9]{8,}", doc)
    assert "—" not in doc
