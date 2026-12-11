"""Compliance router data model (TW-1851).

Encoded from Angela's verified Denver rule table, Dec 11, 2026.
Classify by permit trigger and trade, never price. Three outputs:
handyman lane, licensed lane naming the exact credential, blocked.
Ambiguity defaults licensed or blocked, never handyman.

Prepared by Twistor Holdings LLC
"""

from __future__ import annotations

from datetime import date
from enum import Enum

from pydantic import BaseModel, Field


class Lane(str, Enum):
    HANDYMAN = "handyman"
    LICENSED = "licensed"
    BLOCKED = "blocked"


class Decision(str, Enum):
    """Per-provider outcomes. No value forms, offers, or implies a
    contract; eligibility is the ceiling of what the platform says."""

    ELIGIBLE = "eligible"
    BLOCKED = "blocked"
    NEEDS_VERIFICATION = "needs_verification"
    SUSPENDED = "suspended"


class VerificationStatus(str, Enum):
    VERIFIED = "verified"
    UNVERIFIED = "unverified"
    EXPIRED = "expired"
    REVOKED = "revoked"


class TaskRule(BaseModel):
    task: str
    lane: Lane
    credential: str | None = None
    alternates: list[str] = Field(default_factory=list)
    specialty: str | None = None
    note: str = ""
    source: str = ""


class LicensedClass(BaseModel):
    credential: str
    scope: str
    source: str = ""


class InsuranceFloor(BaseModel):
    general_liability_per_occurrence_cents: int
    general_liability_aggregate_cents: int
    workers_comp_per_occurrence_cents: int
    workers_comp_aggregate_cents: int
    source: str = ""


class VerificationPolicy(BaseModel):
    recheck_interval_days: int = 30
    suspend_on: list[str] = Field(default_factory=list)
    source: str = ""


class RuleTable(BaseModel):
    table_id: str
    version: str
    jurisdiction: str
    status: str = "verified-research"
    note: str = ""
    insurance_floor: InsuranceFloor
    verification: VerificationPolicy
    licensed_classes: list[LicensedClass]
    task_rules: list[TaskRule]
    overlays: dict = Field(default_factory=dict)

    def rule_for(self, task: str) -> TaskRule | None:
        for rule in self.task_rules:
            if rule.task == task:
                return rule
        return None

    def known_credential(self, credential: str) -> bool:
        return any(c.credential == credential for c in self.licensed_classes)


class JobTask(BaseModel):
    task: str
    # Scope flags the classifier reads. Unknown task names and missing
    # load-bearing flags are ambiguity: licensed or blocked, never
    # handyman.
    drywall_sqft: float | None = None
    fire_rated_assembly: bool | None = None
    paint_disturbance_interior_sqft: float = 0
    paint_disturbance_exterior_sqft: float = 0
    window_replacement: bool = False
    demolition_painted_surfaces: bool = False
    suspect_asbestos: bool = False
    landmark_or_hazardous_glass: bool = False
    disconnects_gas_or_flue_or_refrigerant: bool = False


class JobIntake(BaseModel):
    job_id: str
    jurisdiction: str = "denver-co"
    property_type: str  # one-two-family | townhouse | multifamily | commercial
    year_built: int | None = None
    tasks: list[JobTask]
    # Free text scanned for hard-blocked language (deductible waiver).
    description: str = ""


class Credential(BaseModel):
    credential: str
    specialty: str | None = None  # for specialty-class-d, approved separately
    license_number: str | None = None
    status: VerificationStatus = VerificationStatus.UNVERIFIED
    expires_on: date | None = None
    supervisor_of_record: str | None = None
    supervisor_departed: bool = False
    last_verified_on: date | None = None


class Insurance(BaseModel):
    status: VerificationStatus = VerificationStatus.UNVERIFIED
    general_liability_per_occurrence_cents: int = 0
    general_liability_aggregate_cents: int = 0
    workers_comp_per_occurrence_cents: int = 0
    workers_comp_aggregate_cents: int = 0
    workers_comp_rejection_valid: bool = False  # only if no employees
    has_employees: bool = True
    expires_on: date | None = None
    last_verified_on: date | None = None


class Provider(BaseModel):
    provider_id: str
    identity_verified: bool = False
    credentials: list[Credential] = Field(default_factory=list)
    insurance: Insurance | None = None
    discipline_event_open: bool = False
    # Handyman lane scope attestation: will decline permit/trade work.
    scope_attestation: bool = False


class TaskClassification(BaseModel):
    task: str
    lane: Lane
    credential_required: str | None = None
    credential_alternates: list[str] = Field(default_factory=list)
    specialty_required: str | None = None
    reasons: list[str] = Field(default_factory=list)


class Classification(BaseModel):
    job_id: str
    jurisdiction: str
    lane: Lane
    tasks: list[TaskClassification]
    credentials_required: list[str] = Field(default_factory=list)
    overlay_flags: list[str] = Field(default_factory=list)
    roofing_contract_checklist: list[str] = Field(default_factory=list)
    rule_table_version: str
    reasons: list[str] = Field(default_factory=list)


class ProviderDecision(BaseModel):
    provider_id: str
    decision: Decision
    # What was actually checked, with dates, for honest display.
    # A handyman is never described as licensed.
    verification_summary: list[str] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)


class RoutingResult(BaseModel):
    audit_id: str
    classification: Classification
    decisions: list[ProviderDecision]
    eligible_provider_ids: list[str]


class AuditRecord(BaseModel):
    audit_id: str
    recorded_at: str  # ISO 8601 UTC
    org_id: str | None
    job: JobIntake
    classification: Classification
    decisions: list[ProviderDecision]
    credential_evidence: list[dict] = Field(default_factory=list)
    rule_table_id: str
    rule_table_version: str
