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


def test_asbestos_flag_routes_licensed_abatement_not_handyman():
    c = service.classify(
        job([JobTask(task="non-structural-repair", suspect_asbestos=True)]), TABLE
    )
    assert c.lane == Lane.LICENSED
    assert "co-asbestos-abatement" in c.credentials_required
    # Handyman without the abatement credential is not eligible.
    d = service.evaluate(provider(), c, TABLE, today=TODAY)
    assert d.decision != Decision.ELIGIBLE
    p = provider(credentials=[credential("co-asbestos-abatement")])
    assert service.evaluate(p, c, TABLE, today=TODAY).decision == Decision.ELIGIBLE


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


# --- Angela HOLD fix round: probe cases ---


def test_structural_class_follows_building_type_and_height():
    # Probe: commercial defaulted to Class C. Now blocks without facts.
    c = service.classify(job(["structural-work"], property_type="commercial"), TABLE)
    assert c.lane == Lane.BLOCKED
    c = service.classify(job(["structural-work"]), TABLE)
    assert c.tasks[0].credential_required == "building-contractor-class-c"
    c = service.classify(
        job(
            ["structural-work"],
            property_type="commercial",
            high_rise=False,
            highest_floor_ft=20,
        ),
        TABLE,
    )
    assert c.tasks[0].credential_required == "building-contractor-class-b2"
    c = service.classify(
        job(
            ["structural-work"],
            property_type="multifamily",
            high_rise=False,
            highest_floor_ft=60,
        ),
        TABLE,
    )
    assert c.tasks[0].credential_required == "building-contractor-class-b"
    c = service.classify(
        job(["structural-work"], property_type="commercial", high_rise=True), TABLE
    )
    assert c.tasks[0].credential_required == "general-contractor-class-a"


def test_demolition_unknown_height_requires_class_a():
    c = service.classify(job(["demolition"]), TABLE)
    assert c.tasks[0].credential_required == "denver-demolition-class-a"
    c = service.classify(job(["demolition"], building_height_ft=20), TABLE)
    assert c.tasks[0].credential_required == "denver-demolition-class-b"
    assert "denver-demolition-class-a" in c.tasks[0].credential_alternates
    c = service.classify(job(["demolition"], building_height_ft=45), TABLE)
    assert c.tasks[0].credential_required == "denver-demolition-class-a"


def test_refrigerant_requires_mechanical_license_as_additional_credential():
    c = service.classify(
        job(
            [JobTask(task="refrigerant-circuit", refrigerant_equipment_class="type-ii")]
        ),
        TABLE,
    )
    assert c.lane == Lane.LICENSED
    assert "epa-section-608" in c.credentials_required
    assert c.tasks[0].additional_credentials_required
    mechanical = c.tasks[0].additional_credentials_required[0]
    assert "denver-refrigeration-class-b" in mechanical
    assert "denver-hv-class-a" not in mechanical  # residential property
    # EPA 608 alone is not eligible; mechanical license also required.
    only_608 = provider(
        credentials=[credential("epa-section-608", epa_608_type="type-ii")]
    )
    assert (
        service.evaluate(only_608, c, TABLE, today=TODAY).decision != Decision.ELIGIBLE
    )
    both = provider(
        credentials=[
            credential("epa-section-608", epa_608_type="universal"),
            credential("denver-hvac-residential"),
        ]
    )
    assert service.evaluate(both, c, TABLE, today=TODAY).decision == Decision.ELIGIBLE
    # Commercial property: residential mechanical credentials do not satisfy.
    cc = service.classify(
        job(["refrigerant-circuit"], property_type="commercial"), TABLE
    )
    mech = cc.tasks[0].additional_credentials_required[0]
    assert "denver-hvac-residential" not in mech
    assert "denver-refrigeration-class-b" not in mech
    assert "denver-refrigeration-class-a" in mech


def test_anti_splitting_drywall_aggregates_per_project():
    # Probe: 20 + 20 sq ft routed handyman.
    c = service.classify(
        job(
            [
                JobTask(
                    task="drywall-repair-small",
                    drywall_sqft=20,
                    fire_rated_assembly=False,
                ),
                JobTask(
                    task="drywall-repair-small",
                    drywall_sqft=20,
                    fire_rated_assembly=False,
                ),
            ]
        ),
        TABLE,
    )
    assert c.lane == Lane.LICENSED
    assert all(t.specialty_required == "drywall" for t in c.tasks)
    c = service.classify(
        job(
            [
                JobTask(
                    task="drywall-repair-small",
                    drywall_sqft=10,
                    fire_rated_assembly=False,
                ),
                JobTask(
                    task="drywall-repair-small",
                    drywall_sqft=10,
                    fire_rated_assembly=False,
                ),
            ]
        ),
        TABLE,
    )
    assert c.lane == Lane.HANDYMAN


def test_anti_splitting_paint_disturbance_aggregates_for_rrp():
    # Probe: 4 + 4 sq ft pre-1978 routed handyman without RRP.
    c = service.classify(
        job(
            [
                JobTask(task="painting-decoration", paint_disturbance_interior_sqft=4),
                JobTask(task="painting-decoration", paint_disturbance_interior_sqft=4),
            ],
            year_built=1960,
        ),
        TABLE,
    )
    assert c.lane == Lane.LICENSED
    assert "epa-rrp-firm" in c.credentials_required


def test_unknown_year_window_or_painted_demolition_blocks():
    # Probe: window replacement / painted demolition, year missing.
    for task in (
        JobTask(task="window-door-same-size", window_replacement=True),
        JobTask(task="painting-decoration", demolition_painted_surfaces=True),
    ):
        c = service.classify(job([task], year_built=None), TABLE)
        assert c.lane == Lane.BLOCKED, task


def test_hvac_residential_property_gated():
    c = service.classify(
        job(["hvac-residential-system"], property_type="commercial"), TABLE
    )
    assert c.lane == Lane.BLOCKED
    c = service.classify(
        job(["hvac-residential-system"], property_type="multifamily"), TABLE
    )
    assert c.lane == Lane.BLOCKED
    c = service.classify(job(["hvac-residential-system"]), TABLE)
    assert c.tasks[0].credential_required == "denver-hvac-residential"
    # Residential alternate does not leak onto commercial water heater.
    c = service.classify(
        job(["water-heater-replacement"], property_type="commercial"), TABLE
    )
    assert "denver-hvac-residential" not in c.tasks[0].credential_alternates


def test_credential_evidence_completeness_required():
    c = service.classify(job(["electrical-line-voltage"]), TABLE)
    for missing in (
        dict(license_number=None),
        dict(license_number="  "),
        dict(expires_on=None),
        dict(supervisor_of_record=None),
    ):
        p = provider(credentials=[credential("co-electrical-license", **missing)])
        d = service.evaluate(p, c, TABLE, today=TODAY)
        assert d.decision != Decision.ELIGIBLE, missing


def test_epa_608_type_and_rrp_renovator_modeled():
    c = service.classify(
        job(
            [
                JobTask(
                    task="refrigerant-circuit", refrigerant_equipment_class="type-iii"
                )
            ]
        ),
        TABLE,
    )
    wrong_type = provider(
        credentials=[
            credential("epa-section-608", epa_608_type="type-i"),
            credential("denver-refrigeration-class-b"),
        ]
    )
    d = service.evaluate(wrong_type, c, TABLE, today=TODAY)
    assert d.decision != Decision.ELIGIBLE
    assert any("608" in r for r in d.reasons)
    no_type = provider(
        credentials=[
            credential("epa-section-608"),
            credential("denver-refrigeration-class-b"),
        ]
    )
    assert (
        service.evaluate(no_type, c, TABLE, today=TODAY).decision != Decision.ELIGIBLE
    )

    c = service.classify(
        job(
            [JobTask(task="painting-decoration", paint_disturbance_interior_sqft=10)],
            year_built=1960,
        ),
        TABLE,
    )
    no_renovator = provider(credentials=[credential("epa-rrp-firm")])
    d = service.evaluate(no_renovator, c, TABLE, today=TODAY)
    assert d.decision != Decision.ELIGIBLE
    assert any("certified renovator" in r for r in d.reasons)
    with_renovator = provider(
        credentials=[credential("epa-rrp-firm", certified_renovator="Rae Renovator")]
    )
    assert (
        service.evaluate(with_renovator, c, TABLE, today=TODAY).decision
        == Decision.ELIGIBLE
    )


def test_completeness_tasks_name_exact_credential():
    cases = {
        "new-dishwasher-install": "co-plumbing-license",
        "water-softener-new": "co-plumbing-license",
        "backflow-preventer": "co-plumbing-license",
        "new-fixture-location": "co-plumbing-license",
        "boiler": "denver-boilermaker",
        "low-voltage-access-control": "denver-access-control",
        "low-voltage-signal": "denver-electrical-signal",
        "hvac-commercial-system": "denver-hv-class-a",
    }
    for task, cred in cases.items():
        c = service.classify(job([task]), TABLE)
        assert c.lane == Lane.LICENSED, task
        assert c.tasks[0].credential_required == cred, task
    for task, specialty in {
        "siding": "siding",
        "masonry": "masonry",
        "concrete-foundations": "concrete-foundations",
        "fence": "fence",
        "deck": "open-deck",
        "insulation": "insulation",
    }.items():
        c = service.classify(job([task]), TABLE)
        assert c.tasks[0].credential_required == "specialty-class-d", task
        assert c.tasks[0].specialty_required == specialty, task
    # Refrigeration system: Class B only residential <= 5 tons.
    c = service.classify(
        job([JobTask(task="refrigeration-system", system_tons=3)]), TABLE
    )
    assert c.tasks[0].credential_required == "denver-refrigeration-class-b"
    c = service.classify(job(["refrigeration-system"]), TABLE)
    assert c.tasks[0].credential_required == "denver-refrigeration-class-a"


def test_small_exempt_lane_requires_size_limit_fact():
    for task in ("small-accessory-structure", "small-fence", "small-deck"):
        c = service.classify(job([task]), TABLE)
        assert c.lane == Lane.BLOCKED, task
        c = service.classify(
            job([JobTask(task=task, within_exempt_size_limits=True)]), TABLE
        )
        assert c.lane == Lane.HANDYMAN, task
        c = service.classify(
            job([JobTask(task=task, within_exempt_size_limits=False)]), TABLE
        )
        assert c.lane == Lane.LICENSED, task


# --- Rosa HOLD fix round: probe cases ---


def test_future_dated_credential_verification_not_eligible():
    # Probe: last_verified_on +10y passed freshness, ELIGIBLE.
    c = service.classify(job(["electrical-line-voltage"]), TABLE)
    for days in (1, 3650):
        p = provider(
            credentials=[
                credential(
                    "co-electrical-license",
                    last_verified_on=TODAY + timedelta(days=days),
                )
            ]
        )
        d = service.evaluate(p, c, TABLE, today=TODAY)
        assert d.decision == Decision.SUSPENDED, days
        assert any("future" in r for r in d.reasons), days


def test_future_dated_insurance_verification_not_eligible():
    c = service.classify(job(["electrical-line-voltage"]), TABLE)
    p = provider(
        credentials=[credential("co-electrical-license")],
        insurance=insurance(last_verified_on=TODAY + timedelta(days=30)),
    )
    d = service.evaluate(p, c, TABLE, today=TODAY)
    assert d.decision != Decision.ELIGIBLE
    assert any("future" in r for r in d.reasons)
    # Handyman lane too.
    c = service.classify(job(["painting-decoration"]), TABLE)
    d = service.evaluate(p, c, TABLE, today=TODAY)
    assert d.decision == Decision.NEEDS_VERIFICATION


def test_insurance_without_expiration_fails_licensed_floor():
    # Probe: no expires_on passed the licensed floor.
    c = service.classify(job(["electrical-line-voltage"]), TABLE)
    p = provider(
        credentials=[credential("co-electrical-license")],
        insurance=insurance(expires_on=None),
    )
    d = service.evaluate(p, c, TABLE, today=TODAY)
    assert d.decision != Decision.ELIGIBLE
    assert any("insurance" in r and "expiration" in r for r in d.reasons)
    # Expiry evidence is required in the handyman lane as well.
    c = service.classify(job(["painting-decoration"]), TABLE)
    d = service.evaluate(p, c, TABLE, today=TODAY)
    assert d.decision == Decision.NEEDS_VERIFICATION


def test_audit_records_immutable_through_references():
    # Probe: decision flipped and evidence cleared in place via list().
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
    leaked = store.list(org_id="org-1")[0]
    leaked.decisions[0].decision = Decision.BLOCKED
    leaked.credential_evidence.clear()
    leaked.job.tasks.clear()
    leaked.classification.lane = Lane.BLOCKED
    # Mutating the routing result must not reach the stored record.
    result.decisions[0].decision = Decision.BLOCKED
    result.classification.lane = Lane.BLOCKED
    fresh = store.list(org_id="org-1")[0]
    assert fresh.decisions[0].decision == Decision.ELIGIBLE
    assert fresh.credential_evidence
    assert fresh.job.tasks
    assert fresh.classification.lane == Lane.LICENSED
    # Mutating a record after append, and the append return value,
    # must not reach stored history either.
    record = fresh.model_copy(deep=True)
    returned = store.append(record)
    record.decisions[0].decision = Decision.BLOCKED
    returned.decisions[0].decision = Decision.BLOCKED
    assert store.list(org_id="org-1")[-1].decisions[0].decision == Decision.ELIGIBLE


def test_audit_negative_and_zero_limit_return_empty():
    store = service.AuditStore()
    service.route(
        job(["painting-decoration"]), [provider()], TABLE, today=TODAY, store=store
    )
    assert store.list(limit=0) == []
    assert store.list(limit=-5) == []
    assert len(store.list(limit=1)) == 1


def test_duplicate_valid_credential_satisfies_despite_expired_copy():
    # Decision: one usable copy satisfies the slot; an expired
    # duplicate beside it does not suspend, either order.
    c = service.classify(job(["electrical-line-voltage"]), TABLE)
    valid = credential("co-electrical-license")
    expired = credential(
        "co-electrical-license",
        license_number="LIC-OLD",
        status=VerificationStatus.EXPIRED,
        expires_on=TODAY - timedelta(days=1),
    )
    for creds in ([valid, expired], [expired, valid]):
        d = service.evaluate(provider(credentials=creds), c, TABLE, today=TODAY)
        assert d.decision == Decision.ELIGIBLE, creds
    # Expired copies only: still suspended.
    d = service.evaluate(provider(credentials=[expired]), c, TABLE, today=TODAY)
    assert d.decision == Decision.SUSPENDED
    # Valid alternate beside expired primary also satisfies.
    c = service.classify(job(["water-heater-replacement"]), TABLE)
    p = provider(
        credentials=[
            credential(
                "co-plumbing-license",
                status=VerificationStatus.EXPIRED,
                expires_on=TODAY - timedelta(days=1),
            ),
            credential("denver-hvac-residential"),
        ]
    )
    assert service.evaluate(p, c, TABLE, today=TODAY).decision == Decision.ELIGIBLE


def test_suspension_by_structured_reason_not_message_text():
    # A non-suspending problem whose message contains "suspended"
    # (via the credential name in the table data) must not suspend.
    raw = TABLE.model_dump(mode="json")
    for cls in raw["licensed_classes"]:
        if cls["credential"] == "co-electrical-license":
            cls["credential"] = "suspended-electrical-license"
    for rule in raw["task_rules"]:
        if rule.get("credential") == "co-electrical-license":
            rule["credential"] = "suspended-electrical-license"
    table = load_table_from_dict(raw)
    c = service.classify(job(["electrical-line-voltage"]), table)
    p = provider(
        credentials=[credential("suspended-electrical-license", license_number=None)]
    )
    d = service.evaluate(p, c, table, today=TODAY)
    assert any("suspended" in r for r in d.reasons)
    assert d.decision == Decision.NEEDS_VERIFICATION


def test_dynamic_thresholds_and_credentials_come_from_rule_data():
    raw = TABLE.model_dump(mode="json")
    raw["dynamic_rules"]["drywall_exempt_max_sqft"] = 10
    raw["dynamic_rules"]["demolition_class_b_max_height_ft"] = 10
    raw["dynamic_rules"]["refrigeration_class_b_max_tons"] = 2
    raw["dynamic_rules"]["structural_residential_credential"] = (
        "building-contractor-class-b"
    )
    table = load_table_from_dict(raw)
    c = service.classify(
        job(
            [
                JobTask(
                    task="drywall-repair-small",
                    drywall_sqft=20,
                    fire_rated_assembly=False,
                )
            ]
        ),
        table,
    )
    assert c.lane == Lane.LICENSED
    c = service.classify(job(["demolition"], building_height_ft=20), table)
    assert c.tasks[0].credential_required == "denver-demolition-class-a"
    c = service.classify(
        job([JobTask(task="refrigeration-system", system_tons=3)]), table
    )
    assert c.tasks[0].credential_required == "denver-refrigeration-class-a"
    c = service.classify(job(["structural-work"]), table)
    assert c.tasks[0].credential_required == "building-contractor-class-b"
    # Unknown dynamic credential names are refused at load.
    raw["dynamic_rules"]["asbestos_credential"] = "not-a-credential"
    with pytest.raises(RuleTableError):
        load_table_from_dict(raw)
