"""Compliance router service (TW-1851).

Classify by permit trigger and trade, never price. Three outputs:
handyman lane, licensed lane naming the exact credential, blocked.
Ambiguity defaults licensed or blocked, never handyman. Electrical
has no handyman exemption. Verification recurs monthly; lapse,
expiration, discipline, or supervisor departure suspends routing
immediately.

Structural boundary, not a config flag: this module has no bid,
quote, contract, supervise, guarantee, permit-pulling, or
money-holding function, and no checkout. Revenue shape is lead or
SaaS fees charged to shops; homeowner money never touches the
platform (marketplace-facilitator and money-transmission duties
avoided by design, per Angela's table).

Prepared by Twistor Holdings LLC
"""

from __future__ import annotations

import os
import re
import threading
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timezone

from .models import (
    AuditRecord,
    Classification,
    Credential,
    Decision,
    JobIntake,
    JobTask,
    Lane,
    Provider,
    ProviderDecision,
    RoutingResult,
    RuleTable,
    TaskClassification,
    VerificationStatus,
)
from .rules import load_table

_DEDUCTIBLE_WAIVER = re.compile(
    r"(waiv\w*|rebat\w*|cover\w*|pay\w*|eat\w*|free)\b[^.]{0,40}\bdeductible"
    r"|deductible\b[^.]{0,40}\b(waiv\w*|rebat\w*|covered|free|on us)\b",
    re.IGNORECASE,
)


def _property_gate_credentials(
    job: JobIntake, credentials: list[str], table: RuleTable
) -> list[str]:
    dyn = table.dynamic_rules
    if job.property_type in dyn.residential_property_types:
        return [c for c in credentials if c not in dyn.commercial_only_credentials]
    return [c for c in credentials if c not in dyn.residential_only_credentials]


def _blocked(task: JobTask, reason: str) -> TaskClassification:
    return TaskClassification(task=task.task, lane=Lane.BLOCKED, reasons=[reason])


def _classify_task(
    job: JobIntake,
    task: JobTask,
    table: RuleTable,
    *,
    drywall_total_sqft: float = 0,
) -> TaskClassification:
    dyn = table.dynamic_rules
    residential = job.property_type in dyn.residential_property_types
    rule = table.rule_for(task.task)
    if rule is None:
        return TaskClassification(
            task=task.task,
            lane=Lane.BLOCKED,
            reasons=[f"unknown task '{task.task}': scope unclear, human review"],
        )

    # Scope-flag upgrades: facts that move an exempt-looking task into
    # permit work. Missing load-bearing facts are ambiguity.
    if task.task == "drywall-repair-small":
        if task.drywall_sqft is None or task.fire_rated_assembly is None:
            return TaskClassification(
                task=task.task,
                lane=Lane.BLOCKED,
                reasons=["drywall area / fire-rated assembly unknown: human review"],
            )
        # Anti-splitting: scope aggregates per property/project, so
        # two 20 sq ft pieces are 40 sq ft of permit work, not two
        # exempt repairs.
        if (
            drywall_total_sqft > dyn.drywall_exempt_max_sqft
            or task.drywall_sqft > dyn.drywall_exempt_max_sqft
            or task.fire_rated_assembly
        ):
            over = table.rule_for(dyn.drywall_over_task)
            return TaskClassification(
                task=task.task,
                lane=Lane.LICENSED,
                credential_required=over.credential if over else None,
                specialty_required=over.specialty if over else None,
                reasons=[
                    f"drywall over {dyn.drywall_exempt_max_sqft:g} sq ft "
                    "aggregated per property/project "
                    f"({drywall_total_sqft:g} sq ft total) or fire-rated "
                    "assembly: permit work"
                ],
            )
    if task.task == "window-door-same-size" and task.landmark_or_hazardous_glass:
        return TaskClassification(
            task=task.task,
            lane=Lane.LICENSED,
            credential_required=dyn.landmark_glass_credential,
            specialty_required=dyn.landmark_glass_specialty,
            reasons=["landmark or hazardous glass: permit required"],
        )
    if task.task == "mechanical-like-for-like-repair" and (
        task.disconnects_gas_or_flue_or_refrigerant
    ):
        if not residential:
            return _blocked(
                task,
                "disconnecting gas/flue/refrigerant line on "
                f"{job.property_type} property: residential credential "
                "does not cover it, human review for exact mechanical class",
            )
        return TaskClassification(
            task=task.task,
            lane=Lane.LICENSED,
            credential_required=dyn.mechanical_disconnect_credential,
            reasons=["disconnecting gas/flue/refrigerant line: permit work"],
        )
    if task.task in ("plumbing-fixture-like-for-like", "window-door-same-size") and (
        not residential
    ):
        return TaskClassification(
            task=task.task,
            lane=Lane.BLOCKED,
            reasons=[
                f"exemption is one/two-family and townhouse only; "
                f"property is {job.property_type}: human review"
            ],
        )

    # Dynamic classes follow building facts; missing facts block or
    # escalate to the broadest class, never default downward.
    if task.task == "structural-work":
        if residential:
            return TaskClassification(
                task=task.task,
                lane=Lane.LICENSED,
                credential_required=dyn.structural_residential_credential,
                credential_alternates=list(dyn.structural_residential_alternates),
                reasons=["structural work, one/two-family or townhouse: Class C scope"],
            )
        if job.high_rise is True:
            credential, alternates = dyn.structural_high_rise_credential, []
        elif job.high_rise is False and job.highest_floor_ft is not None:
            if job.highest_floor_ft <= dyn.structural_b2_max_highest_floor_ft:
                credential = dyn.structural_b2_credential
                alternates = list(dyn.structural_b2_alternates)
            else:
                credential = dyn.structural_b_credential
                alternates = list(dyn.structural_b_alternates)
        else:
            return _blocked(
                task,
                "structural work on multifamily/commercial property with "
                "high-rise status or highest-floor height unknown: class "
                "cannot be named, human review",
            )
        return TaskClassification(
            task=task.task,
            lane=Lane.LICENSED,
            credential_required=credential,
            credential_alternates=alternates,
            reasons=[
                f"structural work class follows building type/height: {credential}"
            ],
        )
    if task.task == "demolition":
        max_b = dyn.demolition_class_b_max_height_ft
        if job.building_height_ft is not None and job.building_height_ft <= max_b:
            credential = dyn.demolition_class_b_credential
            alternates = [dyn.demolition_class_a_credential]
            reason = f"demolition {max_b:g} ft or less: Class B scope"
        elif job.building_height_ft is not None:
            credential, alternates = dyn.demolition_class_a_credential, []
            reason = f"demolition over {max_b:g} ft: Class A required"
        else:
            credential, alternates = dyn.demolition_class_a_credential, []
            reason = "demolition height unknown: Class A required, never default to B"
        return TaskClassification(
            task=task.task,
            lane=Lane.LICENSED,
            credential_required=credential,
            credential_alternates=alternates,
            reasons=[reason],
        )
    if task.task == "hvac-residential-system" and not residential:
        return _blocked(
            task,
            f"HVAC residential credential does not cover {job.property_type} "
            "property: human review for exact commercial mechanical class",
        )
    if task.task == "refrigeration-system":
        if (
            residential
            and task.system_tons is not None
            and task.system_tons <= dyn.refrigeration_class_b_max_tons
        ):
            credential = dyn.refrigeration_class_b_credential
            alternates = [dyn.refrigeration_class_a_credential]
            reason = (
                f"residential refrigeration {dyn.refrigeration_class_b_max_tons:g} "
                "tons or less: Class B scope"
            )
        else:
            credential, alternates = dyn.refrigeration_class_a_credential, []
            reason = (
                "refrigeration beyond residential "
                f"{dyn.refrigeration_class_b_max_tons:g}-ton scope or tons "
                "unknown: Class A required"
            )
        return TaskClassification(
            task=task.task,
            lane=Lane.LICENSED,
            credential_required=credential,
            credential_alternates=alternates,
            reasons=[reason],
        )
    if task.task in (
        "small-accessory-structure",
        "small-fence",
        "small-deck",
    ):
        if task.within_exempt_size_limits is True:
            return TaskClassification(
                task=task.task,
                lane=Lane.HANDYMAN,
                reasons=["within DCBC 130.3 size limits: permit-exempt"],
            )
        if task.within_exempt_size_limits is False:
            if not residential:
                return _blocked(
                    task,
                    "over exempt size limits on non-residential property: "
                    "human review for exact building class",
                )
            return TaskClassification(
                task=task.task,
                lane=Lane.LICENSED,
                credential_required=rule.over_limit_credential,
                specialty_required=rule.over_limit_specialty,
                reasons=["over DCBC 130.3 exempt size limits: permit work"],
            )
        return _blocked(
            task,
            "exempt size-limit fact unknown: human review, never handyman by default",
        )

    additional = [
        _property_gate_credentials(job, list(group), table)
        for group in rule.additional_credentials
    ]
    if any(not group for group in additional):
        return _blocked(
            task,
            "additional credential scope does not cover this property "
            "type: human review",
        )
    return TaskClassification(
        task=task.task,
        lane=rule.lane,
        credential_required=rule.credential,
        credential_alternates=_property_gate_credentials(
            job, list(rule.alternates), table
        ),
        additional_credentials_required=additional,
        specialty_required=rule.specialty,
        epa_608_type_required=(
            (task.refrigerant_equipment_class or "universal")
            if rule.credential == dyn.epa_608_credential
            else None
        ),
        reasons=[rule.note] if rule.note else [],
    )


def classify(job: JobIntake, table: RuleTable | None = None) -> Classification:
    table = table or load_table()
    reasons: list[str] = []
    overlay_flags: list[str] = []
    checklist: list[str] = []

    if job.jurisdiction != table.jurisdiction:
        return Classification(
            job_id=job.job_id,
            jurisdiction=job.jurisdiction,
            lane=Lane.BLOCKED,
            tasks=[],
            rule_table_version=table.version,
            reasons=[
                f"jurisdiction '{job.jurisdiction}' not covered; "
                "Denver table never travels, no routing"
            ],
        )
    if not job.tasks:
        return Classification(
            job_id=job.job_id,
            jurisdiction=job.jurisdiction,
            lane=Lane.BLOCKED,
            tasks=[],
            rule_table_version=table.version,
            reasons=["no tasks supplied: scope unclear, human review"],
        )
    if _DEDUCTIBLE_WAIVER.search(job.description or ""):
        return Classification(
            job_id=job.job_id,
            jurisdiction=job.jurisdiction,
            lane=Lane.BLOCKED,
            tasks=[],
            rule_table_version=table.version,
            reasons=[
                "deductible-waiver language hard-blocked (C.R.S. 6-22-103 to -105)"
            ],
        )

    if job.property_type not in table.dynamic_rules.known_property_types:
        return Classification(
            job_id=job.job_id,
            jurisdiction=job.jurisdiction,
            lane=Lane.BLOCKED,
            tasks=[],
            rule_table_version=table.version,
            reasons=[
                f"property type '{job.property_type}' unknown: scope "
                "ambiguous, human review"
            ],
        )

    # Anti-splitting: thresholds aggregate scope per property/project
    # across the intake's tasks.
    drywall_total = sum(
        t.drywall_sqft or 0 for t in job.tasks if t.task == "drywall-repair-small"
    )
    tasks = [
        _classify_task(job, task, table, drywall_total_sqft=drywall_total)
        for task in job.tasks
    ]

    # Overlays, applied even inside the exempt lane.
    lead = table.overlays.get("lead_rrp", {})
    paint_interior_total = sum(t.paint_disturbance_interior_sqft for t in job.tasks)
    paint_exterior_total = sum(t.paint_disturbance_exterior_sqft for t in job.tasks)
    window_or_painted_demo = any(
        t.window_replacement or t.demolition_painted_surfaces for t in job.tasks
    )
    if any(t.suspect_asbestos for t in job.tasks):
        overlay_flags.append(
            "asbestos-suspect: licensed abatement route, handyman routing blocked"
        )
        tasks.append(
            TaskClassification(
                task="asbestos-abatement-assessment",
                lane=Lane.LICENSED,
                credential_required=table.dynamic_rules.asbestos_credential,
                reasons=[
                    "suspect asbestos material: Colorado Regulation No. 8 "
                    "certified inspection/abatement lane"
                ],
            )
        )
    if (
        job.year_built is not None
        and job.year_built < table.dynamic_rules.lead_pre_1978_year
    ):
        if (
            paint_interior_total > lead.get("pre_1978_interior_sqft_over", 6)
            or paint_exterior_total > lead.get("pre_1978_exterior_sqft_over", 20)
            or window_or_painted_demo
        ):
            overlay_flags.append(
                "lead-rrp: EPA RRP-certified firm and certified renovator "
                "required (paint disturbance aggregated per property/project)"
            )
    elif job.year_built is None and (
        paint_interior_total > 0 or paint_exterior_total > 0 or window_or_painted_demo
    ):
        overlay_flags.append(
            "lead-unknown: year built missing with paint disturbance, "
            "window replacement, or painted-surface demolition"
        )
    if any(t.task == "roofing" for t in job.tasks):
        checklist = list(table.overlays.get("roofing_contract_checklist", []))
        overlay_flags.append("roofing-contract: Colorado checklist applies")

    credentials: list[str] = []
    for tc in tasks:
        named = ([tc.credential_required] if tc.credential_required else []) + [
            group[0] for group in tc.additional_credentials_required if group
        ]
        for cred in named:
            if cred not in credentials:
                credentials.append(cred)
    if any(f.startswith("lead-rrp") for f in overlay_flags):
        credentials.append(table.dynamic_rules.rrp_credential)

    if any(tc.lane == Lane.BLOCKED for tc in tasks):
        lane = Lane.BLOCKED
        reasons.append("blocked task: human review")
    elif any(f.startswith("lead-unknown") for f in overlay_flags):
        lane = Lane.BLOCKED
        reasons.append("lead status ambiguous: blocked, never handyman by default")
    elif any(tc.lane == Lane.LICENSED for tc in tasks) or credentials:
        lane = Lane.LICENSED
    else:
        lane = Lane.HANDYMAN

    return Classification(
        job_id=job.job_id,
        jurisdiction=job.jurisdiction,
        lane=lane,
        tasks=tasks,
        credentials_required=credentials,
        overlay_flags=overlay_flags,
        roofing_contract_checklist=checklist,
        rule_table_version=table.version,
        reasons=reasons,
    )


@dataclass(frozen=True)
class _Problem:
    """One eligibility problem. Suspension is decided by the
    structured `suspends` flag, never by matching message text."""

    code: str
    message: str
    suspends: bool = False


def _fresh(last_verified_on: date | None, today: date, interval_days: int) -> bool:
    # Lower bound matters: a future-dated verification is invalid
    # evidence, not fresh evidence.
    return (
        last_verified_on is not None
        and 0 <= (today - last_verified_on).days <= interval_days
    )


def _freshness_problem(
    label: str,
    last_verified_on: date | None,
    today: date,
    interval_days: int,
    *,
    suspends: bool,
) -> _Problem | None:
    if last_verified_on is not None and last_verified_on > today:
        return _Problem(
            "future_dated_verification",
            f"{label}: verification dated in the future "
            f"({last_verified_on.isoformat()}), suspended until rechecked",
            suspends=suspends,
        )
    if not _fresh(last_verified_on, today, interval_days):
        return _Problem(
            "stale_verification",
            f"{label}: verification stale "
            f"(monthly recheck due), suspended until rechecked",
            suspends=suspends,
        )
    return None


def _credential_state(
    cred: Credential, today: date, interval_days: int
) -> tuple[bool, list[_Problem]]:
    """(usable, problems). Suspension causes are immediate."""
    problems: list[_Problem] = []
    # Evidence completeness: a credential without license number,
    # expiration, or supervisor of record is not verified evidence,
    # whatever its status field claims.
    if not (cred.license_number and cred.license_number.strip()):
        problems.append(
            _Problem(
                "missing_license_number",
                f"{cred.credential}: no license number on file",
            )
        )
    if cred.expires_on is None:
        problems.append(
            _Problem(
                "missing_expiration",
                f"{cred.credential}: no expiration date on file",
            )
        )
    if not (cred.supervisor_of_record and cred.supervisor_of_record.strip()):
        problems.append(
            _Problem(
                "missing_supervisor",
                f"{cred.credential}: no supervisor of record on file",
            )
        )
    if cred.supervisor_departed:
        problems.append(
            _Problem(
                "supervisor_departed",
                f"{cred.credential}: supervisor departed, suspended",
                suspends=True,
            )
        )
    if cred.status == VerificationStatus.REVOKED:
        problems.append(
            _Problem("revoked", f"{cred.credential}: revoked", suspends=True)
        )
    elif cred.status == VerificationStatus.EXPIRED or (
        cred.expires_on is not None and cred.expires_on < today
    ):
        problems.append(
            _Problem("expired", f"{cred.credential}: expired, suspended", suspends=True)
        )
    elif cred.status != VerificationStatus.VERIFIED:
        problems.append(_Problem("not_verified", f"{cred.credential}: not verified"))
    else:
        freshness = _freshness_problem(
            cred.credential,
            cred.last_verified_on,
            today,
            interval_days,
            suspends=True,
        )
        if freshness:
            problems.append(freshness)
    return (not problems, problems)


def _insurance_problems(
    provider: Provider, table: RuleTable, today: date, *, floor_required: bool
) -> list[_Problem]:
    ins = provider.insurance
    if ins is None:
        return [_Problem("insurance_missing", "no insurance on file")]
    problems: list[_Problem] = []
    # Expiry evidence is required like any credential: a certificate
    # with no expiration date on file cannot pass, floor or not.
    if ins.expires_on is None:
        problems.append(
            _Problem(
                "insurance_missing_expiration",
                "insurance: no expiration date on file",
            )
        )
    if ins.status == VerificationStatus.EXPIRED or (
        ins.expires_on is not None and ins.expires_on < today
    ):
        problems.append(
            _Problem(
                "insurance_expired",
                "insurance certificate expired, suspended",
                suspends=True,
            )
        )
    elif ins.status != VerificationStatus.VERIFIED:
        problems.append(_Problem("insurance_not_verified", "insurance not verified"))
    else:
        freshness = _freshness_problem(
            "insurance",
            ins.last_verified_on,
            today,
            table.verification.recheck_interval_days,
            suspends=False,
        )
        if freshness:
            # Insurance staleness/future-dating needs recheck; only an
            # expired certificate suspends (existing policy).
            if freshness.code == "future_dated_verification":
                message = (
                    "insurance: verification dated in the future "
                    f"({ins.last_verified_on.isoformat() if ins.last_verified_on else 'unknown'}), "
                    "recheck required"
                )
            else:
                message = "insurance verification stale (monthly recheck due)"
            problems.append(_Problem(freshness.code, message))
    if floor_required:
        floor = table.insurance_floor
        if (
            ins.general_liability_per_occurrence_cents
            < floor.general_liability_per_occurrence_cents
            or ins.general_liability_aggregate_cents
            < floor.general_liability_aggregate_cents
        ):
            problems.append(
                _Problem(
                    "insurance_below_floor",
                    "general liability below Denver floor ($1M/$2M)",
                )
            )
        wc_ok = (
            ins.workers_comp_per_occurrence_cents
            >= floor.workers_comp_per_occurrence_cents
            and ins.workers_comp_aggregate_cents >= floor.workers_comp_aggregate_cents
        )
        rejection_ok = ins.workers_comp_rejection_valid and not ins.has_employees
        if not (wc_ok or rejection_ok):
            problems.append(
                _Problem(
                    "workers_comp_below_floor",
                    "workers comp below floor and no valid no-employee rejection",
                )
            )
    return problems


def evaluate(
    provider: Provider,
    classification: Classification,
    table: RuleTable | None = None,
    *,
    today: date | None = None,
) -> ProviderDecision:
    table = table or load_table()
    today = today or date.today()
    interval = table.verification.recheck_interval_days
    summary: list[str] = []
    reasons: list[str] = []

    if classification.lane == Lane.BLOCKED:
        return ProviderDecision(
            provider_id=provider.provider_id,
            decision=Decision.BLOCKED,
            reasons=["job blocked at classification; no provider is eligible"],
        )
    if provider.discipline_event_open:
        return ProviderDecision(
            provider_id=provider.provider_id,
            decision=Decision.SUSPENDED,
            reasons=["open discipline event: suspended pending review"],
        )
    if not provider.identity_verified:
        reasons.append("business identity not verified")

    if classification.lane == Lane.HANDYMAN:
        # No license exists to verify. Platform standard, labeled as
        # ours; a handyman is never displayed as licensed.
        summary.append("permit-exempt lane: no license required or claimed")
        if not provider.scope_attestation:
            reasons.append("no scope attestation to decline permit/trade work")
        reasons.extend(
            problem.message
            for problem in _insurance_problems(
                provider, table, today, floor_required=False
            )
        )
        if provider.insurance and provider.insurance.last_verified_on:
            summary.append(
                "insurance verified "
                f"{provider.insurance.last_verified_on.isoformat()} "
                "(platform standard, not a legal requirement)"
            )
        decision = Decision.ELIGIBLE if not reasons else Decision.NEEDS_VERIFICATION
        return ProviderDecision(
            provider_id=provider.provider_id,
            decision=decision,
            verification_summary=summary,
            reasons=reasons,
        )

    # Licensed lane: every required credential, exact match. Specialty
    # Class D is approved per specialty. Alternates satisfy their task.
    # (credential, alternates, specialty, epa_608_type_required)
    required: list[tuple[str, list[str], str | None, str | None]] = []
    for tc in classification.tasks:
        if tc.credential_required:
            required.append(
                (
                    tc.credential_required,
                    tc.credential_alternates,
                    tc.specialty_required,
                    tc.epa_608_type_required,
                )
            )
        for group in tc.additional_credentials_required:
            if group:
                required.append((group[0], list(group[1:]), None, None))
    rrp_credential = table.dynamic_rules.rrp_credential
    epa_608_credential = table.dynamic_rules.epa_608_credential
    if rrp_credential in classification.credentials_required and not any(
        r[0] == rrp_credential for r in required
    ):
        required.append((rrp_credential, [], None, None))

    problems: list[_Problem] = []
    for credential, alternates, specialty, epa_608_type in required:
        matched = False
        slot_problems: list[_Problem] = []
        for candidate in [credential, *alternates]:
            for cred in provider.credentials:
                if cred.credential != candidate:
                    continue
                if specialty and cred.specialty != specialty:
                    continue
                usable, cred_problems = _credential_state(cred, today, interval)
                if candidate == epa_608_credential and epa_608_type:
                    if cred.epa_608_type not in (epa_608_type, "universal"):
                        cred_problems.append(
                            _Problem(
                                "epa_608_type_mismatch",
                                f"{epa_608_credential}: certification type "
                                f"{cred.epa_608_type or 'not on file'} does not "
                                f"cover {epa_608_type} equipment",
                            )
                        )
                        usable = False
                if candidate == rrp_credential and not (
                    cred.certified_renovator and cred.certified_renovator.strip()
                ):
                    cred_problems.append(
                        _Problem(
                            "missing_certified_renovator",
                            f"{rrp_credential}: no certified renovator of "
                            "record on file",
                        )
                    )
                    usable = False
                if usable:
                    matched = True
                    summary.append(
                        f"{candidate} verified "
                        f"{cred.last_verified_on.isoformat() if cred.last_verified_on else 'date unknown'}"
                        + (
                            f", supervisor {cred.supervisor_of_record}"
                            if cred.supervisor_of_record
                            else ""
                        )
                        + (
                            f", EPA 608 {cred.epa_608_type}"
                            if candidate == epa_608_credential and cred.epa_608_type
                            else ""
                        )
                        + (
                            f", certified renovator {cred.certified_renovator}"
                            if candidate == rrp_credential and cred.certified_renovator
                            else ""
                        )
                    )
                else:
                    slot_problems.extend(cred_problems)
        # Duplicate-credential decision: one usable copy satisfies
        # the slot; an expired or stale duplicate beside it does not
        # suspend. Problems surface only when no copy satisfies.
        if matched:
            continue
        problems.extend(slot_problems)
        label = credential + (f" ({specialty})" if specialty else "")
        if not any(credential in problem.message for problem in slot_problems):
            problems.append(
                _Problem(
                    "missing_credential",
                    f"missing verified credential: {label}",
                )
            )

    problems.extend(_insurance_problems(provider, table, today, floor_required=True))
    # Dedupe identical messages, preserving order.
    seen: set[str] = set()
    for problem in problems:
        if problem.message not in seen:
            seen.add(problem.message)
            reasons.append(problem.message)
    suspended = any(problem.suspends for problem in problems)
    if provider.insurance and provider.insurance.last_verified_on:
        summary.append(
            f"insurance verified {provider.insurance.last_verified_on.isoformat()}"
        )

    if not reasons:
        decision = Decision.ELIGIBLE
    elif suspended:
        decision = Decision.SUSPENDED
    else:
        decision = Decision.NEEDS_VERIFICATION
    return ProviderDecision(
        provider_id=provider.provider_id,
        decision=decision,
        verification_summary=summary,
        reasons=reasons,
    )


class AuditStore:
    """Append-only audit log: the product's legal spine. Records are
    never updated or deleted through this interface, and every
    record crossing it in either direction is a deep copy, so no
    caller-held reference can mutate stored history."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._records: list[AuditRecord] = []

    def append(self, record: AuditRecord) -> AuditRecord:
        stored = record.model_copy(deep=True)
        with self._lock:
            self._records.append(stored)
        return stored.model_copy(deep=True)

    def list(self, *, org_id: str | None = None, limit: int = 100) -> list[AuditRecord]:
        if limit <= 0:
            return []
        with self._lock:
            records = [r.model_copy(deep=True) for r in self._records]
        if org_id is not None:
            records = [r for r in records if r.org_id == org_id]
        return records[-limit:]


_default_store = AuditStore()
_persisted_store = None


def get_default_store():
    """Persisted store in production, in-memory elsewhere.

    COMPLIANCE_AUDIT_BACKEND=memory|persisted overrides the default.
    Production with no override always persists: the audit log is the
    product's legal spine and must survive a restart.
    """
    global _persisted_store
    backend = (os.environ.get("COMPLIANCE_AUDIT_BACKEND") or "").strip().lower()
    if backend == "memory":
        return _default_store
    if not backend:
        from ..config import settings

        if not settings.is_production:
            return _default_store
    if _persisted_store is None:
        from ..database import get_db
        from .persistence import PersistedAuditStore

        _persisted_store = PersistedAuditStore(get_db)
    return _persisted_store


def route(
    job: JobIntake,
    providers: list[Provider],
    table: RuleTable | None = None,
    *,
    org_id: str | None = None,
    today: date | None = None,
    store: AuditStore | None = None,
) -> RoutingResult:
    table = table or load_table()
    classification = classify(job, table)
    decisions = [
        evaluate(provider, classification, table, today=today) for provider in providers
    ]
    record = AuditRecord(
        audit_id=str(uuid.uuid4()),
        recorded_at=datetime.now(timezone.utc).isoformat(),
        org_id=org_id,
        job=job,
        classification=classification,
        decisions=decisions,
        credential_evidence=[
            {
                "provider_id": p.provider_id,
                "credentials": [c.model_dump(mode="json") for c in p.credentials],
                "insurance_status": (p.insurance.status.value if p.insurance else None),
            }
            for p in providers
        ],
        rule_table_id=table.table_id,
        rule_table_version=table.version,
    )
    (store or get_default_store()).append(record)
    return RoutingResult(
        audit_id=record.audit_id,
        classification=classification,
        decisions=decisions,
        eligible_provider_ids=[
            d.provider_id for d in decisions if d.decision == Decision.ELIGIBLE
        ],
    )
