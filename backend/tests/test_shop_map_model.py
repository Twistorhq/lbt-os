"""Shop God's-eye map model: honest layers, money at risk, saved-job math.

Pure model tests; no app, network, or database.
Prepared by Twistor Holdings LLC
"""

from datetime import datetime, timedelta, timezone

from app.shop_map.model import build_shop_map, coords, lead_risk, saved_job_math

NOW = datetime(2026, 12, 13, 16, 0, tzinfo=timezone.utc)


def _iso(dt):
    return dt.isoformat()


def _sample():
    customers = [
        {"id": "c1", "name": "Alvarez", "lat": 39.74, "lon": -104.99},
        {"id": "c2", "name": "Baker", "lat": 39.70, "lon": -105.05},
        {"id": "c3", "name": "No Point"},
    ]
    technicians = [{"id": "t1", "name": "Sam", "active": True}]
    jobs = [
        {
            "id": "j1",
            "customer_id": "c1",
            "technician_id": "t1",
            "status": "scheduled",
            "job_type": "repair",
            "scheduled_at": _iso(NOW + timedelta(hours=1)),
            "total": 0,
        },
        {
            "id": "j2",
            "customer_id": "c2",
            "technician_id": "t1",
            "status": "in_progress",
            "job_type": "install",
            "scheduled_at": _iso(NOW - timedelta(hours=2)),
            "total": 0,
        },
        {
            "id": "j3",
            "customer_id": "c3",
            "technician_id": "t1",
            "status": "scheduled",
            "scheduled_at": _iso(NOW + timedelta(hours=3)),
        },
        {
            "id": "j4",
            "customer_id": "c1",
            "status": "completed",
            "completed_at": _iso(NOW - timedelta(days=10)),
            "total": 600,
        },
        {
            "id": "j5",
            "customer_id": "c2",
            "status": "completed",
            "completed_at": _iso(NOW - timedelta(days=20)),
            "total": 400,
        },
        {
            "id": "j6",
            "customer_id": "c2",
            "status": "completed",
            "completed_at": _iso(NOW - timedelta(days=400)),
            "total": 99999,
        },
    ]
    leads = [
        {
            "id": "l1",
            "name": "Overdue valued",
            "status": "contacted",
            "estimated_value": 8000,
            "follow_up_at": _iso(NOW - timedelta(days=3)),
            "lat": 39.75,
            "lon": -104.98,
        },
        {
            "id": "l2",
            "name": "Overdue unvalued",
            "status": "new",
            "follow_up_at": _iso(NOW - timedelta(days=1)),
            "lat": 39.76,
            "lon": -104.97,
        },
        {
            "id": "l3",
            "name": "Quiet proposal, no point",
            "status": "proposal",
            "estimated_value": 5000,
            "updated_at": _iso(NOW - timedelta(days=30)),
        },
        {
            "id": "l4",
            "name": "Followed up after due",
            "status": "qualified",
            "estimated_value": 2000,
            "follow_up_at": _iso(NOW - timedelta(days=5)),
            "contacted_at": _iso(NOW - timedelta(days=1)),
            "lat": 39.7,
            "lon": -105.0,
        },
        {
            "id": "l5",
            "name": "Won",
            "status": "won",
            "estimated_value": 9000,
            "follow_up_at": _iso(NOW - timedelta(days=5)),
        },
    ]
    return dict(leads=leads, customers=customers, jobs=jobs, technicians=technicians)


def test_coords_rejects_missing_and_out_of_range():
    assert coords({"lat": 39.7, "lon": -105}) == (39.7, -105.0)
    assert coords({"lat": 39.7}) is None
    assert coords({"lat": 91, "lon": 0}) is None
    assert coords({"lat": "nan", "lon": 0}) is None
    assert coords(None) is None


def test_money_at_risk_sums_only_shop_values_and_counts_unvalued():
    out = build_shop_map(**_sample(), plan="trades_starter", now=NOW)
    k = out["kpis"]
    assert k["money_at_risk"] == 13000.0  # l1 8000 + l3 5000; l2 unvalued
    assert k["at_risk_leads"] == 3
    assert k["at_risk_leads_unvalued"] == 1
    assert k["overdue_follow_ups"] == 2
    assert k["open_pipeline_value"] == 15000.0  # won lead excluded
    risk = out["layers"]["money_at_risk"]
    assert {f["id"] for f in risk["features"]} == {"l1", "l2"}
    assert risk["unlocated_value"] == 5000.0


def test_unlocated_records_are_counted_never_placed():
    out = build_shop_map(**_sample(), plan="trades_starter", now=NOW)
    assert out["layers"]["jobs"]["unlocated"] == 1
    assert out["layers"]["leads"]["unlocated"] == 1
    ids = {f["id"] for f in out["layers"]["jobs"]["features"]}
    assert "j3" not in ids
    for layer in ("jobs", "leads"):
        for f in out["layers"][layer]["features"]:
            assert f["lat"] is not None and f["lon"] is not None


def test_routes_are_scheduled_order_straight_line_and_labeled():
    out = build_shop_map(**_sample(), plan="trades_starter", now=NOW)
    routes = out["layers"]["routes"]
    assert "Not road routing" in routes["basis"]
    (route,) = routes["features"]
    assert [s["job_id"] for s in route["stops"]] == ["j2", "j1"]
    assert 5 < route["straight_line_km"] < 10
    (tech,) = out["layers"]["techs"]["features"]
    assert tech["at_job_id"] == "j2"  # in progress wins
    assert "Not GPS" in out["layers"]["techs"]["basis"]


def test_saved_job_math_uses_recent_completed_jobs_only():
    out = saved_job_math(_sample()["jobs"], "trades_starter", NOW)
    assert out["completed_jobs_counted"] == 2
    assert out["average_completed_job"] == 500.0
    assert out["jobs_to_cover_plan"] == 1
    assert out["pays_for_itself_with_one_job"] is True
    pro = saved_job_math(_sample()["jobs"], "trades_pro", NOW)
    assert pro["plan_monthly_price"] == 499
    assert pro["jobs_to_cover_plan"] == 1


def test_saved_job_math_is_honest_with_no_data():
    out = saved_job_math([], "trades_pro", NOW)
    assert out["status"] == "no_completed_jobs"
    assert out["average_completed_job"] is None
    assert out["jobs_to_cover_plan"] is None
    legacy = saved_job_math(_sample()["jobs"], "basic", NOW)
    assert legacy["status"] == "no_trades_plan"
    assert legacy["plan_monthly_price"] is None


def test_empty_shop_reads_empty_not_zeroed_fiction():
    out = build_shop_map(
        leads=[], customers=[], jobs=[], technicians=[], plan="trades_starter", now=NOW
    )
    assert out["empty"] is True
    assert out["kpis"]["located_share"] is None
    assert out["saved_job"]["status"] == "no_completed_jobs"


def test_lead_risk_ignores_closed_and_followed_up_leads():
    assert (
        lead_risk(
            {"status": "lost", "follow_up_at": _iso(NOW - timedelta(days=9))}, NOW
        )
        is None
    )
    assert (
        lead_risk({"status": "new", "follow_up_at": _iso(NOW + timedelta(days=1))}, NOW)
        is None
    )
    r = lead_risk(
        {"status": "new", "follow_up_at": _iso(NOW - timedelta(days=2, hours=1))}, NOW
    )
    assert r == {"reason": "follow_up_overdue", "days_overdue": 2}
