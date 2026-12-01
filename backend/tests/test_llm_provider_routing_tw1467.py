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
"""

from __future__ import annotations

import pytest

from app.config import settings
from app.services import ai_audit
from app.services.messaging import _strip_bot_context_pii, _summarize_row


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
