"""Rule table loading (TW-1851).

Rules are data, not hard-coded law. Angela's verified Denver table
is encoded in data/denver_rules.json; counsel-confirmed revisions
replace that file with no code change. Loading validates the table
and refuses malformed rules rather than routing on them.

Prepared by Twistor Holdings LLC
"""

from __future__ import annotations

import json
from pathlib import Path

from .models import Lane, RuleTable

_DATA = Path(__file__).parent / "data" / "denver_rules.json"


class RuleTableError(ValueError):
    pass


def validate_table(table: RuleTable) -> RuleTable:
    credentials = [c.credential for c in table.licensed_classes]
    if len(credentials) != len(set(credentials)):
        raise RuleTableError("duplicate credential in licensed_classes")
    seen: set[str] = set()
    for rule in table.task_rules:
        if rule.task in seen:
            raise RuleTableError(f"duplicate task rule: {rule.task}")
        seen.add(rule.task)
        if rule.lane == Lane.LICENSED:
            if not rule.credential and not rule.dynamic:
                raise RuleTableError(f"{rule.task}: licensed lane must name credential")
            named = ([rule.credential] if rule.credential else []) + rule.alternates
            for group in rule.additional_credentials:
                if not group:
                    raise RuleTableError(
                        f"{rule.task}: empty additional credential group"
                    )
                named.extend(group)
            for cred in named:
                if not table.known_credential(cred):
                    raise RuleTableError(f"{rule.task}: unknown credential {cred}")
        if rule.lane == Lane.HANDYMAN and (
            rule.credential or rule.additional_credentials
        ):
            raise RuleTableError(f"{rule.task}: handyman lane must not name credential")
    if table.verification.recheck_interval_days <= 0:
        raise RuleTableError("recheck interval must be positive")
    return table


def load_table(path: Path | None = None) -> RuleTable:
    raw = json.loads((path or _DATA).read_text(encoding="utf-8"))
    return validate_table(RuleTable.model_validate(raw))


def load_table_from_dict(raw: dict) -> RuleTable:
    return validate_table(RuleTable.model_validate(raw))
