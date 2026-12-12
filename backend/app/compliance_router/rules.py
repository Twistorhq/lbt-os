"""Rule table loading (TW-1851).

Rules are data, not hard-coded law. Angela's verified Denver table
is encoded in data/denver_rules.json, including the dynamic-branch
thresholds and credential names (dynamic_rules). Counsel revisions
to those values replace that file with no code change; a new task
shape or new routing logic still needs code. Loading validates the
table and refuses malformed rules rather than routing on them.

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
        if rule.over_limit_credential and not table.known_credential(
            rule.over_limit_credential
        ):
            raise RuleTableError(
                f"{rule.task}: unknown over-limit credential "
                f"{rule.over_limit_credential}"
            )
    if table.verification.recheck_interval_days <= 0:
        raise RuleTableError("recheck interval must be positive")
    dyn = table.dynamic_rules
    dynamic_credentials = [
        dyn.landmark_glass_credential,
        dyn.mechanical_disconnect_credential,
        dyn.structural_residential_credential,
        *dyn.structural_residential_alternates,
        dyn.structural_b2_credential,
        *dyn.structural_b2_alternates,
        dyn.structural_b_credential,
        *dyn.structural_b_alternates,
        dyn.structural_high_rise_credential,
        dyn.demolition_class_b_credential,
        dyn.demolition_class_a_credential,
        dyn.refrigeration_class_b_credential,
        dyn.refrigeration_class_a_credential,
        dyn.epa_608_credential,
        dyn.rrp_credential,
        dyn.asbestos_credential,
        *dyn.residential_only_credentials,
        *dyn.commercial_only_credentials,
    ]
    for cred in dynamic_credentials:
        if not table.known_credential(cred):
            raise RuleTableError(f"dynamic_rules: unknown credential {cred}")
    for name, value in (
        ("drywall_exempt_max_sqft", dyn.drywall_exempt_max_sqft),
        ("structural_b2_max_highest_floor_ft", dyn.structural_b2_max_highest_floor_ft),
        ("demolition_class_b_max_height_ft", dyn.demolition_class_b_max_height_ft),
        ("refrigeration_class_b_max_tons", dyn.refrigeration_class_b_max_tons),
    ):
        if value <= 0:
            raise RuleTableError(f"dynamic_rules: {name} must be positive")
    if table.rule_for(dyn.drywall_over_task) is None:
        raise RuleTableError(f"dynamic_rules: unknown task {dyn.drywall_over_task}")
    return table


def load_table(path: Path | None = None) -> RuleTable:
    raw = json.loads((path or _DATA).read_text(encoding="utf-8"))
    return validate_table(RuleTable.model_validate(raw))


def load_table_from_dict(raw: dict) -> RuleTable:
    return validate_table(RuleTable.model_validate(raw))
