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
    # Each inner list is one additional credential that must ALSO be
    # held; entries inside a group are alternates for that slot. This
    # is how e.g. refrigerant work encodes EPA 608 plus the mechanical
    # license, as data, never as a note.
    additional_credentials: list[list[str]] = Field(default_factory=list)
    # Dynamic rules resolve their exact credential from job facts
    # (building type/height, property type); missing facts block or
    # escalate to the broadest class, never default downward.
    dynamic: bool = False
    specialty: str | None = None
    # Exempt-lane tasks that become licensed over a size limit name
    # the over-limit credential/specialty here, as data.
    over_limit_credential: str | None = None
    over_limit_specialty: str | None = None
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


class DynamicRules(BaseModel):
    """Thresholds and credential names the dynamic branches resolve
    from job facts. These live in the rule data so counsel revisions
    to a threshold or class name need no code change; a new task
    shape or new logic still does."""

    residential_property_types: list[str] = Field(
        default_factory=lambda: ["one-two-family", "townhouse"]
    )
    known_property_types: list[str] = Field(
        default_factory=lambda: [
            "one-two-family",
            "townhouse",
            "multifamily",
            "commercial",
        ]
    )
    # Scope-gated credentials: residential-only never satisfies a
    # multifamily/commercial slot, commercial-only never residential.
    residential_only_credentials: list[str] = Field(
        default_factory=lambda: [
            "denver-hvac-residential",
            "denver-refrigeration-class-b",
        ]
    )
    commercial_only_credentials: list[str] = Field(
        default_factory=lambda: ["denver-hv-class-a"]
    )
    drywall_exempt_max_sqft: float = 32
    drywall_over_task: str = "drywall-over-32sqft"
    landmark_glass_credential: str = "specialty-class-d"
    landmark_glass_specialty: str = "windows-landmark"
    mechanical_disconnect_credential: str = "denver-hvac-residential"
    structural_residential_credential: str = "building-contractor-class-c"
    structural_residential_alternates: list[str] = Field(
        default_factory=lambda: [
            "building-contractor-class-b",
            "general-contractor-class-a",
        ]
    )
    structural_b2_max_highest_floor_ft: float = 30
    structural_b2_credential: str = "building-contractor-class-b2"
    structural_b2_alternates: list[str] = Field(
        default_factory=lambda: [
            "building-contractor-class-b",
            "general-contractor-class-a",
        ]
    )
    structural_b_credential: str = "building-contractor-class-b"
    structural_b_alternates: list[str] = Field(
        default_factory=lambda: ["general-contractor-class-a"]
    )
    structural_high_rise_credential: str = "general-contractor-class-a"
    demolition_class_b_max_height_ft: float = 30
    demolition_class_b_credential: str = "denver-demolition-class-b"
    demolition_class_a_credential: str = "denver-demolition-class-a"
    refrigeration_class_b_max_tons: float = 5
    refrigeration_class_b_credential: str = "denver-refrigeration-class-b"
    refrigeration_class_a_credential: str = "denver-refrigeration-class-a"
    epa_608_credential: str = "epa-section-608"
    rrp_credential: str = "epa-rrp-firm"
    asbestos_credential: str = "co-asbestos-abatement"
    lead_pre_1978_year: int = 1978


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
    dynamic_rules: DynamicRules = Field(default_factory=DynamicRules)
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
    # Refrigeration/HVAC scope: tons decides Class B eligibility.
    system_tons: float | None = None
    # EPA 608 equipment class: type-i | type-ii | type-iii. Missing
    # means only a universal certification satisfies the slot.
    refrigerant_equipment_class: str | None = None
    # Small accessory structure / fence / deck exempt lane: True only
    # when within DCBC 130.3 size limits; unknown blocks.
    within_exempt_size_limits: bool | None = None


class JobIntake(BaseModel):
    job_id: str
    jurisdiction: str = "denver-co"
    property_type: str  # one-two-family | townhouse | multifamily | commercial
    year_built: int | None = None
    # Anti-splitting scope: one intake is one property/project, and
    # thresholds aggregate across its tasks. IDs pin that scope in
    # the audit record.
    property_id: str | None = None
    project_id: str | None = None
    # Building facts the structural/demolition class follows.
    building_height_ft: float | None = None
    highest_floor_ft: float | None = None
    high_rise: bool | None = None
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
    # EPA Section 608 only: type-i | type-ii | type-iii | universal.
    epa_608_type: str | None = None
    # EPA RRP firm only: name of the certified renovator of record.
    certified_renovator: str | None = None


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
    # Additional credential slots that must also be held; each inner
    # list is alternates for one slot.
    additional_credentials_required: list[list[str]] = Field(default_factory=list)
    specialty_required: str | None = None
    # EPA 608 type the equipment demands, when refrigerant work.
    epa_608_type_required: str | None = None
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
