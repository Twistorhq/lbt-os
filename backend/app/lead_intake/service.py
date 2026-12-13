"""Lead intake and follow-up planning (Trades), pure functions.

Intake: a shop puts a small form on its own website. The form posts to
the public intake endpoint with the shop's intake key. The key is
stored only as a SHA-256 hash; the raw key is shown once at creation.
A submission becomes a lead with source "website", status "new", and
a follow-up due soon, so the shop sees it in the follow-up queue.

Follow-ups: the due queue lists open leads whose follow-up time has
passed with no contact since, oldest first, with a plain draft the
owner can send. Nothing here sends a message. Sending goes through
Twistor Notify once the founder picks a provider.

Prepared by Twistor Holdings LLC
"""

from __future__ import annotations

import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

KEY_PREFIX = "twi_"
SPEED_TO_LEAD = timedelta(minutes=15)
OPEN_STATUSES = ("new", "contacted", "qualified", "proposal")
HONEYPOT_FIELD = "company_website"
_MAX = {
    "name": 120,
    "email": 254,
    "phone": 32,
    "service_interest": 120,
    "address": 300,
    "notes": 2000,
}
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_PHONE_DIGITS = re.compile(r"\d")


class IntakeRejected(ValueError):
    """A submission that must not become a lead."""


def new_intake_key() -> str:
    return KEY_PREFIX + secrets.token_urlsafe(24)


def hash_key(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _clean(value: Any, field: str) -> str | None:
    if value is None:
        return None
    text = " ".join(str(value).split())
    if not text:
        return None
    if len(text) > _MAX[field]:
        raise IntakeRejected(f"{field} is too long")
    return text


def normalize_submission(
    form: dict[str, Any], now: datetime | None = None
) -> dict[str, Any]:
    """Validate a public form post into a lead row (without org_id)."""
    now = now or datetime.now(timezone.utc)
    if (form.get(HONEYPOT_FIELD) or "").strip():
        raise IntakeRejected("spam")
    name = _clean(form.get("name"), "name")
    email = _clean(form.get("email"), "email")
    phone = _clean(form.get("phone"), "phone")
    if not name:
        raise IntakeRejected("name is required")
    if not email and not phone:
        raise IntakeRejected("a phone or email is required")
    if email and not _EMAIL.match(email):
        raise IntakeRejected("email is not valid")
    if phone and len(_PHONE_DIGITS.findall(phone)) < 7:
        raise IntakeRejected("phone is not valid")
    row = {
        "name": name,
        "email": email,
        "phone": phone,
        "service_interest": _clean(form.get("service_interest"), "service_interest"),
        "address": _clean(form.get("address"), "address"),
        "notes": _clean(form.get("notes"), "notes"),
        "source": "website",
        "status": "new",
        "follow_up_at": (now + SPEED_TO_LEAD).isoformat(),
    }
    return {k: v for k, v in row.items() if v is not None}


def _parse(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def draft_for(lead: dict[str, Any], shop_name: str | None) -> str:
    first = (lead.get("name") or "there").split()[0]
    shop = shop_name or "our team"
    interest = lead.get("service_interest")
    about = f" about your {interest.lower()}" if interest else ""
    if (lead.get("status") or "") == "proposal":
        return (
            f"Hi {first}, this is {shop}. Checking in on the estimate we sent{about}. "
            "Any questions we can answer?"
        )
    return (
        f"Hi {first}, this is {shop} following up{about}. When is a good time to talk?"
    )


def due_follow_ups(
    leads: list[dict[str, Any]],
    *,
    shop_name: str | None = None,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    now = now or datetime.now(timezone.utc)
    due: list[tuple[datetime, dict[str, Any]]] = []
    for lead in leads:
        if (lead.get("status") or "").lower() not in OPEN_STATUSES:
            continue
        at = _parse(lead.get("follow_up_at"))
        contacted = _parse(lead.get("contacted_at"))
        if at is None or at > now:
            continue
        if contacted is not None and contacted >= at:
            continue
        due.append(
            (
                at,
                {
                    "lead_id": lead.get("id"),
                    "name": lead.get("name"),
                    "status": lead.get("status"),
                    "estimated_value": lead.get("estimated_value"),
                    "follow_up_at": at.isoformat(),
                    "minutes_overdue": int((now - at).total_seconds() // 60),
                    "channel_hint": "sms"
                    if lead.get("phone")
                    else ("email" if lead.get("email") else None),
                    "draft": draft_for(lead, shop_name),
                    "sent": False,
                },
            )
        )
    due.sort(key=lambda pair: pair[0])
    return [item for _, item in due]
