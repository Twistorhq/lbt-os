"""TW-1475 — the Twistor Trades SMS sending path (Twilio).

Founder ruling (Dec 1, 2026): the Twilio exception is approved for
Trades SMS — a named spend-gate/FOSS exception scoped to Trades
texting. Fonoster remains the voice provider; this module is SMS
only, and it is the one sanctioned way Trades code sends a text.

Design:
  - Provider pattern: sends ride the Twistor Notify provider
    abstraction (app/notify), pinned to the `twilio_sms` adapter —
    the same dumb-pipe adapter the missed-call layer's migration
    shim (app/notify/legacy.py) already pins. Notify owns routing,
    the per-message delivery ledger (ntf_messages) and the attempt
    trail (ntf_attempts); this module owns the Trades-facing
    contract and the configuration gate.
  - Credentials come only from deploy-time environment secrets —
    TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_FROM_NUMBER —
    read through app.config.settings. Nothing is read from the
    database and no credential is ever logged.
  - Unconfigured is an honest state, not an error and never a fake
    send: send_sms returns status "not_configured", constructs no
    Twilio client, writes no ledger row, and raises nothing, so
    unrelated flows (the weekly brief job, onboarding) proceed.
  - No Twilio account is created and no number is purchased here;
    provisioning is a founder step riding the TW-704 launch.

PII: the destination number is never logged raw (TW-552 doctrine);
log lines use call_service._mask_number, and the Notify ledger
stores the recipient hash alongside the RLS deny-all recipient.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from supabase import Client

from ..config import settings
from .call_service import _mask_number

log = logging.getLogger(__name__)

STATUS_SENT = "sent"
STATUS_FAILED = "failed"
STATUS_NOT_CONFIGURED = "not_configured"

# Same sentinel the missed-call layer raises (call_service.py), so
# operators see one vocabulary for "Twilio is not configured".
NOT_CONFIGURED_ERROR = "twilio-not-configured"

DEFAULT_WORKFLOW = "trades_sms"


@dataclass
class TradesSmsResult:
    """Outcome of one Trades SMS attempt.

    status is one of STATUS_SENT / STATUS_FAILED /
    STATUS_NOT_CONFIGURED. On a sent or failed send, message_id is
    the ntf_messages ledger row (the receipt) and provider_used
    names the adapter; provider_message_id is the Twilio message
    SID when Twilio accepted the message.
    """

    status: str
    message_id: str | None = None
    provider_message_id: str | None = None
    provider_used: str | None = None
    error: str | None = None


def twilio_sms_configured() -> bool:
    """True only when all three Twilio deploy secrets are present."""
    return all(
        [
            settings.twilio_account_sid,
            settings.twilio_auth_token,
            settings.twilio_from_number,
        ]
    )


def send_sms(
    db: Client,
    org_id: str,
    *,
    to: str,
    body: str,
    workflow: str = DEFAULT_WORKFLOW,
) -> TradesSmsResult:
    """Send one Trades SMS to `to` on behalf of org `org_id`.

    Never raises for configuration or provider failures: an
    unconfigured deploy returns STATUS_NOT_CONFIGURED and a provider
    failure returns STATUS_FAILED with the delivery status recorded
    in the Notify ledger. The ledger row is the receipt — callers
    that need the delivery status read it from the returned
    message_id, not from a second send path.
    """
    if not twilio_sms_configured():
        log.debug("trades sms skipped (twilio not configured): %s", _mask_number(to))
        return TradesSmsResult(status=STATUS_NOT_CONFIGURED, error=NOT_CONFIGURED_ERROR)

    # Function-level import: notify.service pulls in toll_service and
    # the provider factory; keeping it lazy matches the codebase's
    # existing cycle-avoidance pattern for service cross-imports.
    from ..notify import legacy as notify_legacy

    record = notify_legacy.send_sms(db, org_id, to=to, body=body, workflow=workflow)
    if record.get("status") == STATUS_SENT:
        log.info("trades sms sent to %s", _mask_number(to))
        return TradesSmsResult(
            status=STATUS_SENT,
            message_id=record.get("id"),
            provider_message_id=record.get("provider_message_id"),
            provider_used=record.get("provider_used"),
        )
    log.warning("trades sms failed (%s)", _mask_number(to))
    return TradesSmsResult(
        status=STATUS_FAILED,
        message_id=record.get("id"),
        provider_used=record.get("provider_used"),
        error="provider send failed; see the ntf_attempts trail for this message",
    )
