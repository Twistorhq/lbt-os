"""TW-1467: llm_provider governs every plan; bot context carries no lead PII.

Phase 1 finding T2: the legacy premium plan always returned the OpenAI
client, ignoring settings.llm_provider, so premium orgs sent customer
PII (lead names and notes, via channel-bot context) to a metered third
party even when the operator configured local Ollama.

These tests pin the fixed behavior:
  - premium + llm_provider=ollama  -> Ollama client (the reported bug)
  - premium + llm_provider=openai  -> OpenAI premium model (explicit opt-in)
  - pro routing is unchanged in both provider modes
  - every other plan stays on Ollama regardless of provider setting
  - channel-bot context rows are stripped of names, emails, and notes
  - expansion/reactivation signals are projected to operational fields
    before entering bot context (Rosa FAIL round: the signals carried
    raw customer name and email from revenue_intelligence)
"""

from __future__ import annotations

import pytest

from app.config import settings
from app.services import ai_audit, revenue_intelligence
from app.services.messaging import (
    _build_connected_data_context,
    _project_signals_for_bot_context,
    _strip_bot_context_pii,
    _summarize_row,
)


@pytest.fixture(autouse=True)
def _clean_client_cache():
    ai_audit._clients.clear()
    yield
    ai_audit._clients.clear()


def _route(plan: str, provider: str, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "llm_provider", provider)
    return ai_audit._get_llm_client_for_plan(plan)


def test_premium_plan_with_ollama_provider_gets_ollama_client(monkeypatch):
    client, model, is_external = _route("premium", "ollama", monkeypatch)
    assert model == settings.ollama_model
    assert is_external is False
    assert str(client.base_url).startswith(settings.ollama_base_url)


def test_premium_plan_with_openai_provider_gets_openai_premium_model(monkeypatch):
    client, model, is_external = _route("premium", "openai", monkeypatch)
    assert model == settings.openai_premium_model
    assert is_external is True
    assert "api.openai.com" in str(client.base_url)


def test_pro_plan_with_ollama_provider_gets_ollama_client(monkeypatch):
    client, model, is_external = _route("pro", "ollama", monkeypatch)
    assert model == settings.ollama_model
    assert is_external is False
    assert str(client.base_url).startswith(settings.ollama_base_url)


def test_pro_plan_with_openai_provider_gets_openai_mini_model(monkeypatch):
    client, model, is_external = _route("pro", "openai", monkeypatch)
    assert model == settings.openai_model
    assert is_external is True
    assert "api.openai.com" in str(client.base_url)


@pytest.mark.parametrize(
    "plan", ["basic", "trades_starter", "trades_pro", "enterprise"]
)
@pytest.mark.parametrize("provider", ["ollama", "openai"])
def test_other_plans_stay_on_ollama(monkeypatch, plan, provider):
    # Only premium and pro have an OpenAI route, and only under an
    # explicit llm_provider=openai (covered by the dedicated tests
    # above). Every other plan is local under both provider settings.
    client, model, is_external = _route(plan, provider, monkeypatch)
    assert model == settings.ollama_model
    assert is_external is False
    assert str(client.base_url).startswith(settings.ollama_base_url)


def test_strip_bot_context_pii_removes_names_emails_and_notes():
    rows = [
        {
            "id": "lead-1",
            "name": "Jane Homeowner",
            "email": "jane@example.com",
            "notes": "Gate code 4417, dog in yard",
            "phone": "+1-303-555-0142",
            "source": "google",
            "status": "new",
            "service_interest": "roof replacement",
            "estimated_value": 12000,
        }
    ]
    stripped = _strip_bot_context_pii(rows)
    assert stripped == [
        {
            "id": "lead-1",
            "source": "google",
            "status": "new",
            "service_interest": "roof replacement",
            "estimated_value": 12000,
        }
    ]
    # Originals are not mutated.
    assert rows[0]["name"] == "Jane Homeowner"


def test_summarize_row_never_emits_name_or_notes():
    row = {
        "name": "Jane Homeowner",
        "notes": "Gate code 4417",
        "service": "roof replacement",
        "source": "google",
        "status": "won",
        "estimated_value": 12000,
    }
    summary = _summarize_row(row)
    assert "Jane Homeowner" not in summary
    assert "Gate code 4417" not in summary
    assert "roof replacement" in summary


def test_summarize_row_fallback_never_emits_pii_fields():
    # A row with no preferred key used to fall back to dumping the first
    # six items verbatim, PII included. The fallback now excludes the
    # same field set as the strip.
    row = {"name": "Jane Homeowner", "email": "jane@example.com", "region": "north"}
    summary = _summarize_row(row)
    assert "Jane Homeowner" not in summary
    assert "jane@example.com" not in summary
    assert "region=north" in summary


_SIGNAL_WITH_PII = {
    "id": "cust-9",
    "name": "Jane Homeowner",
    "email": "jane@example.com",
    "lifetime_value": 4200.0,
    "total_orders": 5,
    "days_inactive": 88,
    "last_purchase_at": "2026-08-01",
}


def test_project_signals_for_bot_context_keeps_only_operational_fields():
    projected = _project_signals_for_bot_context([_SIGNAL_WITH_PII])
    assert projected == [
        {
            "lifetime_value": 4200.0,
            "total_orders": 5,
            "days_inactive": 88,
            "last_purchase_at": "2026-08-01",
        }
    ]
    # Originals are not mutated; revenue_intelligence keeps name/email
    # for the org's own UI.
    assert _SIGNAL_WITH_PII["name"] == "Jane Homeowner"


class _ExplodingDb:
    """Stand-in for the Supabase client: every table read fails, which
    the context builder tolerates (it degrades to empty sections)."""

    def table(self, _name):
        raise RuntimeError("no database in unit tests")


def test_built_context_never_contains_expansion_signal_name_or_email(monkeypatch):
    # Rosa's reproduced leak: get_expansion_signals puts each customer's
    # raw name and email into its signals, and the context builder used
    # to embed those signals verbatim.
    monkeypatch.setattr(
        revenue_intelligence,
        "get_expansion_signals",
        lambda db, org_id: {"signals": [_SIGNAL_WITH_PII], "count": 1},
    )
    context = _build_connected_data_context(
        _ExplodingDb(), "org-1", "which customers should we reactivate?"
    )
    assert "Jane Homeowner" not in context
    assert "jane@example.com" not in context
    # The operational content of the signal still reaches the bot.
    assert "lifetime_value" in context
    assert "4200.0" in context
