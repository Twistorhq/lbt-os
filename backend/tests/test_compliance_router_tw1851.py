"""TW-1851 Denver compliance router tests.

Encoded from Angela's verified rule table, Dec 11, 2026.
Prepared by Twistor Holdings LLC
"""

from datetime import date, timedelta

import pytest

from app.compliance_router import service
from app.compliance_router.models import (
    Credential,
    Decision,
    Insurance,
    JobIntake,
    JobTask,
    Lane,
    Provider,
    VerificationStatus,
)
from app.compliance_router.rules import RuleTableError, load_table, load_table_from_dict

TODAY = date(2026, 12, 11)
TABLE = load_table()


def job(tasks, **kw):
    return JobIntake(
        job_id="job-1",
        property_type=kw.pop("property_type", "one-two-family"),
        year_built=kw.pop("year_built", 1990),
        tasks=[t if isinstance(t, JobTask) else JobTask(task=t) for t in tasks],
        **kw,
    )


def insurance(**kw):
    base = dict(
        status=VerificationStatus.VERIFIED,
        general_liability_per_occurrence_cents=100_000_000,
        general_liability_aggregate_cents=200_000_000,
        workers_comp_per_occurrence_cents=10_000_000,
        workers_comp_aggregate_cents=25_000_000,
        expires_on=TODAY + timedelta(days=180),
        last_verified_on=TODAY,
    )
    base.update(kw)
    return Insurance(**base)


def credential(name, **kw):
    base = dict(
        credential=name,
        license_number="LIC-1",
        status=VerificationStatus.VERIFIED,
        expires_on=TODAY + timedelta(days=365),
        supervisor_of_record="Sam Supervisor",
        last_verified_on=TODAY,
    )
    base.update(kw)
    return Credential(**base)


def provider(**kw):
    base = dict(
        provider_id="pro-1",
        identity_verified=True,
        credentials=[],
        insurance=insurance(),
        scope_attestation=True,
    )
    base.update(kw)
    return Provider(**base)


# --- classification ---


def test_electrical_always_licensed_no_handyman_exemption():
    c = service.classify(job(["electrical-line-voltage"]), TABLE)
    assert c.lane == Lane.LICENSED
    assert c.credentials_required == ["co-electrical-license"]


def test_permit_exempt_painting_is_handyman_lane():
    c = service.classify(job(["painting-decoration"]), TABLE)
    assert c.lane == Lane.HANDYMAN
    assert c.credentials_required == []


def test_mixed_job_takes_licensed_lane():
    c = service.classify(
        job(["painting-decoration", "water-heater-replacement"]), TABLE
    )
    assert c.lane == Lane.LICENSED
    assert "co-plumbing-license" in c.credentials_required


def test_unknown_task_blocked_never_handyman():
    c = service.classify(job(["mystery-work"]), TABLE)
    assert c.lane == Lane.BLOCKED


def test_outside_denver_not_covered():
    c = service.classify(job(["painting-decoration"], jurisdiction="aurora-co"), TABLE)
    assert c.lane == Lane.BLOCKED
    assert "not covered" in c.reasons[0]


def test_drywall_over_32_upgrades_to_licensed():
    c = service.classify(
        job(
            [
                JobTask(
                    task="drywall-repair-small",
                    drywall_sqft=40,
                    fire_rated_assembly=False,
                )
            ]
        ),
        TABLE,
    )
    assert c.lane == Lane.LICENSED
    assert c.tasks[0].specialty_required == "drywall"


def test_drywall_unknown_facts_blocked():
    c = service.classify(job(["drywall-repair-small"]), TABLE)
    assert c.lane == Lane.BLOCKED


def test_fixture_exemption_does_not_apply_to_commercial():
    c = service.classify(
        job(["plumbing-fixture-like-for-like"], property_type="commercial"), TABLE
    )
    assert c.lane == Lane.BLOCKED


def test_lead_overlay_requires_rrp():
    c = service.classify(
        job(
            [JobTask(task="painting-decoration", paint_disturbance_interior_sqft=10)],
            year_built=1960,
        ),
        TABLE,
    )
    assert c.lane == Lane.LICENSED
    assert "epa-rrp-firm" in c.credentials_required


def test_lead_unknown_year_blocked():
    c = service.classify(
        job(
            [JobTask(task="painting-decoration", paint_disturbance_interior_sqft=2)],
            year_built=None,
        ),
        TABLE,
    )
    assert c.lane == Lane.BLOCKED


def test_asbestos_flag_blocks():
    c = service.classify(
        job([JobTask(task="non-structural-repair", suspect_asbestos=True)]), TABLE
    )
    assert c.lane == Lane.BLOCKED


def test_roofing_checklist_and_deductible_waiver_block():
    c = service.classify(job(["roofing"]), TABLE)
    assert c.lane == Lane.LICENSED
    assert any("72-hour" in item for item in c.roofing_contract_checklist)
    blocked = service.classify(
        job(["roofing"], description="We waive your deductible, free roof!"), TABLE
    )
    assert blocked.lane == Lane.BLOCKED


def test_classification_never_reads_price():
    # No price field exists on intake; classification is permit/trade only.
    assert "price" not in JobIntake.model_fields
    assert "value" not in " ".join(JobIntake.model_fields)


# --- eligibility ---


def test_licensed_provider_eligible():
    c = service.classify(job(["electrical-line-voltage"]), TABLE)
    p = provider(credentials=[credential("co-electrical-license")])
    d = service.evaluate(p, c, TABLE, today=TODAY)
    assert d.decision == Decision.ELIGIBLE


def test_unlicensed_provider_blocked_from_licensed_lane():
    c = service.classify(job(["electrical-line-voltage"]), TABLE)
    d = service.evaluate(provider(), c, TABLE, today=TODAY)
    assert d.decision == Decision.NEEDS_VERIFICATION
    assert any("co-electrical-license" in r for r in d.reasons)


def test_supervisor_departure_suspends_immediately():
    c = service.classify(job(["hvac-residential-system"]), TABLE)
    p = provider(
        credentials=[credential("denver-hvac-residential", supervisor_departed=True)]
    )
    d = service.evaluate(p, c, TABLE, today=TODAY)
    assert d.decision == Decision.SUSPENDED


def test_stale_monthly_verification_suspends():
    c = service.classify(job(["electrical-line-voltage"]), TABLE)
    p = provider(
        credentials=[
            credential(
                "co-electrical-license",
                last_verified_on=TODAY - timedelta(days=31),
            )
        ]
    )
    d = service.evaluate(p, c, TABLE, today=TODAY)
    assert d.decision == Decision.SUSPENDED


def test_insurance_below_denver_floor_blocks():
    c = service.classify(job(["electrical-line-voltage"]), TABLE)
    p = provider(
        credentials=[credential("co-electrical-license")],
        insurance=insurance(general_liability_per_occurrence_cents=50_000_000),
    )
    d = service.evaluate(p, c, TABLE, today=TODAY)
    assert d.decision != Decision.ELIGIBLE
    assert any("floor" in r for r in d.reasons)


def test_expired_insurance_suspends():
    c = service.classify(job(["electrical-line-voltage"]), TABLE)
    p = provider(
        credentials=[credential("co-electrical-license")],
        insurance=insurance(expires_on=TODAY - timedelta(days=1)),
    )
    d = service.evaluate(p, c, TABLE, today=TODAY)
    assert d.decision == Decision.SUSPENDED


def test_specialty_must_match_approved_specialty():
    c = service.classify(job(["roofing"]), TABLE)
    wrong = provider(credentials=[credential("specialty-class-d", specialty="siding")])
    right = provider(credentials=[credential("specialty-class-d", specialty="roofing")])
    assert service.evaluate(wrong, c, TABLE, today=TODAY).decision != Decision.ELIGIBLE
    assert service.evaluate(right, c, TABLE, today=TODAY).decision == Decision.ELIGIBLE


def test_handyman_lane_never_claims_licensed():
    c = service.classify(job(["painting-decoration"]), TABLE)
    d = service.evaluate(provider(), c, TABLE, today=TODAY)
    assert d.decision == Decision.ELIGIBLE
    assert any("no license required or claimed" in s for s in d.verification_summary)


def test_handyman_without_attestation_needs_verification():
    c = service.classify(job(["painting-decoration"]), TABLE)
    d = service.evaluate(provider(scope_attestation=False), c, TABLE, today=TODAY)
    assert d.decision == Decision.NEEDS_VERIFICATION


def test_discipline_event_suspends():
    c = service.classify(job(["painting-decoration"]), TABLE)
    d = service.evaluate(provider(discipline_event_open=True), c, TABLE, today=TODAY)
    assert d.decision == Decision.SUSPENDED


def test_alternate_credential_satisfies_water_heater():
    c = service.classify(job(["water-heater-replacement"]), TABLE)
    p = provider(credentials=[credential("denver-hvac-residential")])
    assert service.evaluate(p, c, TABLE, today=TODAY).decision == Decision.ELIGIBLE


# --- routing + audit ---


def test_route_writes_audit_record():
    store = service.AuditStore()
    p = provider(credentials=[credential("co-electrical-license")])
    result = service.route(
        job(["electrical-line-voltage"]),
        [p],
        TABLE,
        org_id="org-1",
        today=TODAY,
        store=store,
    )
    assert result.eligible_provider_ids == ["pro-1"]
    records = store.list(org_id="org-1")
    assert len(records) == 1
    assert records[0].audit_id == result.audit_id
    assert records[0].rule_table_version == TABLE.version
    assert records[0].credential_evidence[0]["provider_id"] == "pro-1"


def test_blocked_job_no_eligible_providers():
    store = service.AuditStore()
    result = service.route(
        job(["mystery-work"]), [provider()], TABLE, today=TODAY, store=store
    )
    assert result.eligible_provider_ids == []
    assert result.decisions[0].decision == Decision.BLOCKED


# --- structural boundary ---


def test_no_contract_or_money_surface():
    forbidden = (
        "bid",
        "quote",
        "contract",
        "supervise",
        "guarantee",
        "permit_pull",
        "checkout",
        "escrow",
        "charge",
        "payout",
    )
    public = [n for n in dir(service) if not n.startswith("_")]
    for name in public:
        assert not any(f in name.lower() for f in forbidden), name


def test_rule_table_validation_refuses_bad_tables():
    raw = TABLE.model_dump(mode="json")
    raw["task_rules"].append(
        {"task": "bogus", "lane": "licensed", "credential": "not-a-credential"}
    )
    with pytest.raises(RuleTableError):
        load_table_from_dict(raw)
