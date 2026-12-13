"""Shop God's-eye map model (pure, no I/O).

Turns a shop's own rows (leads, customers, jobs, technicians) into the
one payload the Trades map renders: a KPI strip, located layers
(jobs, leads, techs, routes, money at risk), and the saved-job math.

Honesty rules, enforced here so every caller inherits them:
- A record without stored coordinates is counted as unlocated. It is
  never geocoded, guessed, or placed at the shop's city center.
- Money at risk is the sum of the shop's own estimated_value on leads
  whose follow-up is overdue or whose proposal has gone quiet. A lead
  with no estimated_value is counted, never priced.
- A tech's map position is the location of their current or next job
  today, labeled as such. There is no GPS tracking.
- Routes are the day's located stops in scheduled order with
  straight-line distance. They are not road routing.
- Saved-job math uses the shop's completed jobs only. With none, it
  says so and shows no number.

Prepared by Twistor Holdings LLC
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import Any

# Locked pricing (founder): Trades Starter $299/mo, Trades Pro $499/mo.
# Same values as frontend Billing.jsx and MarketingHome.jsx.
PLAN_MONTHLY_PRICE_USD: dict[str, int] = {"trades_starter": 299, "trades_pro": 499}

OPEN_LEAD_STATUSES = frozenset({"new", "contacted", "qualified", "proposal"})
PROPOSAL_QUIET_DAYS = 14
SAVED_JOB_LOOKBACK_DAYS = 180
ROUTE_BASIS = "Scheduled order, straight-line distance. Not road routing."
TECH_POSITION_BASIS = "Location of the tech's current or next job today. Not GPS."


def _parse_dt(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        try:
            dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _num(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(v) or math.isinf(v):
        return None
    return v


def coords(row: dict[str, Any] | None) -> tuple[float, float] | None:
    """Stored (lat, lon) when both are present and in range, else None."""
    if not row:
        return None
    lat, lon = _num(row.get("lat")), _num(row.get("lon"))
    if lat is None or lon is None:
        return None
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        return None
    return (lat, lon)


def haversine_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1 = map(math.radians, a)
    lat2, lon2 = map(math.radians, b)
    h = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    )
    return 2 * 6371.0088 * math.asin(math.sqrt(h))


def lead_risk(lead: dict[str, Any], now: datetime) -> dict[str, Any] | None:
    """Why this open lead is at risk, or None. One reason per lead."""
    if (lead.get("status") or "").lower() not in OPEN_LEAD_STATUSES:
        return None
    follow_up = _parse_dt(lead.get("follow_up_at"))
    contacted = _parse_dt(lead.get("contacted_at"))
    if follow_up and follow_up <= now and (contacted is None or contacted < follow_up):
        return {
            "reason": "follow_up_overdue",
            "days_overdue": int((now - follow_up).total_seconds() // 86400),
        }
    if (lead.get("status") or "").lower() == "proposal":
        ref = _parse_dt(lead.get("updated_at")) or _parse_dt(lead.get("created_at"))
        if ref and (now - ref) >= timedelta(days=PROPOSAL_QUIET_DAYS):
            return {
                "reason": "proposal_quiet",
                "days_quiet": int((now - ref).total_seconds() // 86400),
            }
    return None


def saved_job_math(
    jobs: list[dict[str, Any]], plan: str | None, now: datetime
) -> dict[str, Any]:
    price = PLAN_MONTHLY_PRICE_USD.get(plan or "")
    cutoff = now - timedelta(days=SAVED_JOB_LOOKBACK_DAYS)
    totals: list[float] = []
    for job in jobs:
        if (job.get("status") or "").lower() != "completed":
            continue
        done = _parse_dt(job.get("completed_at"))
        total = _num(job.get("total"))
        if done is None or done < cutoff or total is None or total <= 0:
            continue
        totals.append(total)
    out: dict[str, Any] = {
        "plan": plan if price else None,
        "plan_monthly_price": price,
        "completed_jobs_counted": len(totals),
        "lookback_days": SAVED_JOB_LOOKBACK_DAYS,
        "average_completed_job": None,
        "jobs_to_cover_plan": None,
        "pays_for_itself_with_one_job": None,
    }
    if not totals:
        out["status"] = "no_completed_jobs"
        return out
    avg = round(sum(totals) / len(totals), 2)
    out["average_completed_job"] = avg
    if price is None:
        out["status"] = "no_trades_plan"
        return out
    out["jobs_to_cover_plan"] = math.ceil(price / avg)
    out["pays_for_itself_with_one_job"] = avg >= price
    out["status"] = "ok"
    return out


def build_shop_map(
    *,
    leads: list[dict[str, Any]],
    customers: list[dict[str, Any]],
    jobs: list[dict[str, Any]],
    technicians: list[dict[str, Any]],
    plan: str | None,
    now: datetime | None = None,
) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    day_end = day_start + timedelta(days=1)
    customers_by_id = {c.get("id"): c for c in customers}
    techs_by_id = {t.get("id"): t for t in technicians}

    # Jobs (located through their customer).
    job_features: list[dict[str, Any]] = []
    jobs_unlocated = 0
    today_by_tech: dict[str, list[dict[str, Any]]] = {}
    open_jobs = [
        j
        for j in jobs
        if (j.get("status") or "").lower() in ("scheduled", "in_progress")
    ]
    for job in open_jobs:
        customer = customers_by_id.get(job.get("customer_id"))
        point = coords(customer)
        if point is None:
            jobs_unlocated += 1
            continue
        when = _parse_dt(job.get("scheduled_at"))
        feature = {
            "id": job.get("id"),
            "status": job.get("status"),
            "job_type": job.get("job_type"),
            "scheduled_at": when.isoformat() if when else None,
            "total": _num(job.get("total")),
            "technician_id": job.get("technician_id"),
            "customer_name": customer.get("name") if customer else None,
            "lat": point[0],
            "lon": point[1],
        }
        job_features.append(feature)
        tech_id = job.get("technician_id")
        if tech_id and when and day_start <= when < day_end:
            today_by_tech.setdefault(tech_id, []).append(feature)

    # Routes and tech positions from today's located jobs.
    routes: list[dict[str, Any]] = []
    tech_features: list[dict[str, Any]] = []
    for tech_id, stops in sorted(today_by_tech.items(), key=lambda kv: str(kv[0])):
        stops.sort(key=lambda f: f["scheduled_at"] or "")
        distance = sum(
            haversine_km((a["lat"], a["lon"]), (b["lat"], b["lon"]))
            for a, b in zip(stops, stops[1:])
        )
        tech = techs_by_id.get(tech_id) or {}
        routes.append(
            {
                "technician_id": tech_id,
                "technician_name": tech.get("name"),
                "stops": [
                    {
                        "job_id": s["id"],
                        "lat": s["lat"],
                        "lon": s["lon"],
                        "scheduled_at": s["scheduled_at"],
                    }
                    for s in stops
                ],
                "straight_line_km": round(distance, 1),
            }
        )
        current = next((s for s in stops if s["status"] == "in_progress"), None)
        if current is None:
            current = next(
                (
                    s
                    for s in stops
                    if s["scheduled_at"] and _parse_dt(s["scheduled_at"]) >= now
                ),
                stops[-1],
            )
        tech_features.append(
            {
                "id": tech_id,
                "name": tech.get("name"),
                "at_job_id": current["id"],
                "lat": current["lat"],
                "lon": current["lon"],
            }
        )

    # Leads and money at risk.
    lead_features: list[dict[str, Any]] = []
    risk_features: list[dict[str, Any]] = []
    leads_unlocated = 0
    open_pipeline = 0.0
    risk_total = 0.0
    risk_unlocated_value = 0.0
    risk_count = 0
    risk_unvalued = 0
    overdue = 0
    for lead in leads:
        status = (lead.get("status") or "").lower()
        if status not in OPEN_LEAD_STATUSES:
            continue
        value = _num(lead.get("estimated_value"))
        if value and value > 0:
            open_pipeline += value
        risk = lead_risk(lead, now)
        point = coords(lead)
        if risk:
            risk_count += 1
            if risk["reason"] == "follow_up_overdue":
                overdue += 1
            if value and value > 0:
                risk_total += value
                if point is None:
                    risk_unlocated_value += value
            else:
                risk_unvalued += 1
        if point is None:
            leads_unlocated += 1
            continue
        base = {
            "id": lead.get("id"),
            "name": lead.get("name"),
            "status": status,
            "estimated_value": value,
            "lat": point[0],
            "lon": point[1],
        }
        lead_features.append(base)
        if risk:
            risk_features.append({**base, **risk})

    located = len(job_features) + len(lead_features)
    total_mappable = located + jobs_unlocated + leads_unlocated
    return {
        "generated_at": now.isoformat(),
        "kpis": {
            "open_pipeline_value": round(open_pipeline, 2),
            "money_at_risk": round(risk_total, 2),
            "at_risk_leads": risk_count,
            "at_risk_leads_unvalued": risk_unvalued,
            "overdue_follow_ups": overdue,
            "open_jobs": len(open_jobs),
            "jobs_today": sum(len(s) for s in today_by_tech.values()),
            "techs_routed_today": len(routes),
            "located_share": round(located / total_mappable, 3)
            if total_mappable
            else None,
        },
        "layers": {
            "jobs": {"features": job_features, "unlocated": jobs_unlocated},
            "leads": {"features": lead_features, "unlocated": leads_unlocated},
            "techs": {"features": tech_features, "basis": TECH_POSITION_BASIS},
            "routes": {"features": routes, "basis": ROUTE_BASIS},
            "money_at_risk": {
                "features": risk_features,
                "total": round(risk_total, 2),
                "unlocated_value": round(risk_unlocated_value, 2),
            },
        },
        "saved_job": saved_job_math(jobs, plan, now),
        "empty": not (leads or jobs),
    }
