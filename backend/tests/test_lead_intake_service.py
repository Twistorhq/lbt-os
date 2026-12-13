"""Lead intake validation and the follow-up queue (pure).

Prepared by Twistor Holdings LLC
"""

from datetime import datetime, timedelta, timezone

import pytest

from app.lead_intake import service

NOW = datetime(2026, 12, 13, 16, 0, tzinfo=timezone.utc)


def test_intake_key_is_prefixed_random_and_stored_as_hash():
    a, b = service.new_intake_key(), service.new_intake_key()
    assert a.startswith("twi_") and a != b
    assert service.hash_key(a) != a and len(service.hash_key(a)) == 64


def test_submission_becomes_new_website_lead_due_in_15_minutes():
    row = service.normalize_submission(
        {
            "name": "  Pat   Lee ",
            "phone": "(303) 555-0101",
            "service_interest": "Furnace",
        },
        now=NOW,
    )
    assert row == {
        "name": "Pat Lee",
        "phone": "(303) 555-0101",
        "service_interest": "Furnace",
        "source": "website",
        "status": "new",
        "follow_up_at": (NOW + timedelta(minutes=15)).isoformat(),
    }
    assert "org_id" not in row  # the key decides the org, never the body


@pytest.mark.parametrize(
    "form,reason",
    [
        ({"phone": "3035550101"}, "name is required"),
        ({"name": "Pat"}, "a phone or email is required"),
        ({"name": "Pat", "email": "nope"}, "email is not valid"),
        ({"name": "Pat", "phone": "12"}, "phone is not valid"),
        ({"name": "x" * 121, "phone": "3035550101"}, "name is too long"),
        ({"name": "Bot", "phone": "3035550101", "company_website": "x"}, "spam"),
    ],
)
def test_bad_submissions_are_rejected(form, reason):
    with pytest.raises(service.IntakeRejected, match=reason):
        service.normalize_submission(form, now=NOW)


def test_submission_cannot_set_status_value_or_org():
    row = service.normalize_submission(
        {
            "name": "Pat",
            "email": "p@example.com",
            "status": "won",
            "estimated_value": 1,
            "org_id": "other",
        },
        now=NOW,
    )
    assert row["status"] == "new"
    assert "estimated_value" not in row and "org_id" not in row


def test_due_queue_is_oldest_first_and_skips_contacted_closed_future():
    leads = [
        {
            "id": "a",
            "name": "Ann Ray",
            "status": "new",
            "phone": "1",
            "follow_up_at": (NOW - timedelta(hours=1)).isoformat(),
        },
        {
            "id": "b",
            "name": "Bo",
            "status": "proposal",
            "email": "b@x.io",
            "service_interest": "AC install",
            "follow_up_at": (NOW - timedelta(days=2)).isoformat(),
        },
        {
            "id": "c",
            "name": "Cy",
            "status": "contacted",
            "follow_up_at": (NOW - timedelta(days=1)).isoformat(),
            "contacted_at": (NOW - timedelta(hours=2)).isoformat(),
        },
        {
            "id": "d",
            "name": "Di",
            "status": "lost",
            "follow_up_at": (NOW - timedelta(days=1)).isoformat(),
        },
        {
            "id": "e",
            "name": "Ed",
            "status": "new",
            "follow_up_at": (NOW + timedelta(hours=1)).isoformat(),
        },
    ]
    due = service.due_follow_ups(leads, shop_name="Mile High Air", now=NOW)
    assert [d["lead_id"] for d in due] == ["b", "a"]
    assert due[0]["channel_hint"] == "email" and due[1]["channel_hint"] == "sms"
    assert due[1]["minutes_overdue"] == 60
    assert due[0]["draft"].startswith("Hi Bo, this is Mile High Air. Checking in")
    assert "ac install" in due[0]["draft"]
    assert all(d["sent"] is False for d in due)
    assert all("—" not in d["draft"] for d in due)


def test_intake_cors_answers_preflight_only_for_intake_path():
    import asyncio

    from app.lead_intake.cors import INTAKE_PATH, IntakeCORSMiddleware

    calls, sent = [], []

    async def inner(scope, receive, send):
        calls.append(scope["path"])
        await send({"type": "http.response.start", "status": 202, "headers": []})

    async def send(msg):
        sent.append(msg)

    mw = IntakeCORSMiddleware(inner)
    run = asyncio.run
    run(mw({"type": "http", "path": INTAKE_PATH, "method": "OPTIONS"}, None, send))
    assert calls == [] and sent[0]["status"] == 204
    sent.clear()
    run(mw({"type": "http", "path": INTAKE_PATH, "method": "POST"}, None, send))
    assert (b"access-control-allow-origin", b"*") in sent[0]["headers"]
    assert not any(
        k == b"access-control-allow-credentials" for k, _ in sent[0]["headers"]
    )
    sent.clear()
    run(mw({"type": "http", "path": "/api/v1/leads", "method": "POST"}, None, send))
    assert sent[0]["headers"] == []
