"""TW-1515 Twistor Social — Notify delivery worker.

TW-1496 built the outbox and stopped at honest 'queued': the
welfare escalation enqueues a notice in rsn_notifications, and
service.mark_notification_sent is the only path to 'sent'. This
worker is the delivery layer that drains the outbox:

- Fan-out (founder ruling, Dec 1 2026): a welfare alert notifies
  EVERY trusted contact on the member's list, not just the
  earliest added. The escalation enqueues the earliest contact;
  this worker expands each welfare case to one notice per
  trusted contact. Fan-out is idempotent per (case, contact):
  a re-run creates nothing twice, and a notice that has left
  'queued' is never re-created or re-sent, so a re-run can
  never double-notify.

- Channel truth: the Social schema stores ONLY the sha256 of a
  contact's channel (PB-TW-1496: the raw channel exists nowhere
  in rsn_ tables). Delivery therefore resolves hash -> channel
  on the Notify side of the boundary, through a directory the
  Notify layer owns (SOCIAL_NOTIFY_CHANNEL_DIRECTORY: a JSON
  file mapping channel hash -> raw channel, held outside the
  Social schema). No directory is provisioned in this codebase
  today, so the default resolver resolves nothing and every
  notice honestly stays 'queued' with the reason recorded.

- Sender truth: sends go through the TW-620 Notify providers
  (Resend for email, Twilio for SMS), built from app settings.
  A channel with no configured provider is 'no_sender_
  configured': the notice stays 'queued', the reason is
  recorded, and nothing is marked sent. A provider attempt that
  fails is recorded and the notice stays 'queued' for a later
  run; provider error text is scrubbed before storage (TW-552:
  provider errors echo the destination).

- Outcomes: every state the worker reaches is recorded per
  notice + contact in rsn_notification_deliveries
  (migration_social_v5): sent / undelivered (with reason) /
  provider_failed / skipped (terminal). A repeat run over an
  unchanged undelivered gap does not pile up duplicate outcome
  rows; send attempts and terminal outcomes are always recorded.

- Sanctions: a member banned since the alert fired is terminal
  (notice -> 'failed', outcome skipped/member_banned): the
  platform does not deliver for a removed account. A suspension
  or a restriction does NOT block delivery — those sanctions
  gate voice, hosting, and reveals; a welfare notice is about
  the member's physical safety and carries no location, so
  withholding it would punish the person the alert exists to
  protect. Member-to-member blocks (rsn_blocks) cannot bind
  here: trusted contacts are channel-addressed, not members,
  so there is no member identity on the receiving side to
  check a block against.

'sent' is still written ONLY by service.mark_notification_sent.
This worker writes 'failed' only for the two terminal states
above (contact removed, member banned); every other non-send
leaves the notice at 'queued'.
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from . import service

log = logging.getLogger(__name__)

WELFARE_KIND = "welfare_trusted_contact"
DIRECTORY_ENV = "SOCIAL_NOTIFY_CHANNEL_DIRECTORY"
DEFAULT_LIMIT = 100

# Undelivered reasons (retryable: the notice stays queued).
REASON_CHANNEL_UNRESOLVED = "channel_unresolved"
REASON_NO_SENDER = "no_sender_configured"
# Terminal skip reasons (the notice moves to 'failed').
REASON_MEMBER_BANNED = "member_banned"
REASON_CONTACT_REMOVED = "contact_removed"


@dataclass(frozen=True)
class DeliveryResult:
    """One sender attempt's outcome, in the Notify providers'
    vocabulary (providers.ProviderResult, minus the pipe)."""

    ok: bool
    provider: str | None = None
    provider_message_id: str | None = None
    error: str | None = None


# ---------------------------------------------------------------------------
# Notify-side seams: channel directory + provider-backed senders.
# Both are injectable so the worker's contract is testable without
# a provisioned directory or live provider credentials.
# ---------------------------------------------------------------------------


def directory_resolver():
    """Build the hash -> channel resolver from the Notify side's
    own directory. The directory is a JSON object mapping
    contact_channel_hash -> raw channel, held in a file the
    Notify layer owns (never in the Social schema). Unset,
    missing, or unreadable all resolve nothing: fail closed to
    honest 'queued', never guess a channel."""
    path = os.environ.get(DIRECTORY_ENV)
    if not path:
        return lambda channel_hash: None
    try:
        mapping = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(mapping, dict):
            raise ValueError("channel directory is not a JSON object")
    except Exception as exc:
        log.warning("notify worker: channel directory unusable: %s", exc)
        return lambda channel_hash: None
    return lambda channel_hash: mapping.get(channel_hash)


def _provider_sender(provider) -> callable:
    def _send(*, channel, to, subject, body) -> DeliveryResult:
        result = provider.send(to=to, subject=subject, body=body, metadata={})
        return DeliveryResult(
            ok=bool(result.ok),
            provider=provider.name,
            provider_message_id=result.provider_message_id,
            error=result.error,
        )

    return _send


def configured_senders() -> dict:
    """The real senders this deployment can actually use, built
    from app settings via the TW-620 providers. A channel whose
    provider credentials are absent is simply not in the map —
    the worker reads that as no_sender_configured, never as a
    reason to fake a send."""
    from ..config import settings
    from ..notify import providers

    senders: dict = {}
    if getattr(settings, "resend_api_key", None):
        senders["email"] = _provider_sender(
            providers.ResendEmailProvider(api_key=settings.resend_api_key)
        )
    if all(
        [
            getattr(settings, "twilio_account_sid", None),
            getattr(settings, "twilio_auth_token", None),
            getattr(settings, "twilio_from_number", None),
        ]
    ):
        senders["sms"] = _provider_sender(
            providers.TwilioSmsProvider(
                account_sid=settings.twilio_account_sid,
                auth_token=settings.twilio_auth_token,
                from_number=settings.twilio_from_number,
            )
        )
    return senders


# ---------------------------------------------------------------------------
# Outcome records (rsn_notification_deliveries, migration_social_v5)
# ---------------------------------------------------------------------------


def _record_outcome(
    db,
    note: dict,
    *,
    outcome: str,
    reason: str | None,
    provider: str | None = None,
    provider_message_id: str | None = None,
    now,
    dedupe: bool = False,
) -> None:
    if dedupe:
        prior = service._fetch(
            db, "rsn_notification_deliveries", notification_id=note["id"]
        )
        prior.sort(key=lambda r: str(r.get("attempted_at") or ""))
        if prior:
            last = prior[-1]
            if last.get("outcome") == outcome and last.get("reason") == reason:
                return
    service._insert(
        db,
        "rsn_notification_deliveries",
        {
            "id": str(uuid4()),
            "notification_id": note["id"],
            "user_id": note["user_id"],
            "trusted_contact_id": note.get("trusted_contact_id"),
            "contact_channel_hash": note.get("contact_channel_hash"),
            "outcome": outcome,
            "reason": reason,
            "provider": provider,
            "provider_message_id": provider_message_id,
            "attempted_at": now,
        },
    )


def _mark_failed(db, note: dict) -> None:
    """Terminal non-delivery. 'sent' has exactly one writer
    (service.mark_notification_sent); this is its counterpart
    for the two states that can never deliver."""
    service._update_by_id(db, "rsn_notifications", note["id"], {"status": "failed"})


# ---------------------------------------------------------------------------
# Fan-out: one notice per trusted contact per welfare case
# ---------------------------------------------------------------------------


def _fan_out(db, *, now) -> int:
    created = 0
    cases: dict[str, dict] = {}
    for note in service._fetch(db, "rsn_notifications", kind=WELFARE_KIND):
        case_ref = note.get("case_ref")
        if case_ref:
            cases.setdefault(str(case_ref), note)
    for case_ref, seed in cases.items():
        member_id = seed["user_id"]
        existing = {
            n.get("trusted_contact_id")
            for n in service._fetch(db, "rsn_notifications", case_ref=case_ref)
        }
        contacts = service._fetch(db, "rsn_trusted_contacts", user_id=member_id)
        contacts.sort(key=lambda r: str(r.get("created_at") or ""))
        for contact in contacts:
            if contact["id"] in existing:
                continue
            service.enqueue_notification(
                db,
                user_id=member_id,
                kind=WELFARE_KIND,
                contact_row=contact,
                event_id=seed.get("event_id"),
                case_ref=case_ref,
                now=now,
            )
            created += 1
            service._audit(
                db,
                member_id,
                "welfare.notify_fanout",
                f"notification-case:{case_ref}",
                f"contact:{contact['id']}",
                now=now,
            )
    return created


# ---------------------------------------------------------------------------
# Delivery: one queued notice, honestly resolved
# ---------------------------------------------------------------------------


def _member_display_name(db, user_id: str) -> str:
    profile = service._fetch_one(db, "rsn_profiles", user_id=user_id)
    name = str((profile or {}).get("display_name") or "").strip()
    return name or "A Twistor Social member"


def _message(db, note: dict) -> tuple[str, str]:
    name = _member_display_name(db, note["user_id"])
    subject = "Twistor Social welfare alert"
    body = (
        f"Twistor Social safety alert: {name} triggered a welfare "
        "alert and listed you as a trusted contact. Please check "
        "on them as soon as you can."
    )
    return subject, body


def _deliver_one(db, note: dict, *, resolver, senders: dict, now) -> str:
    """Attempt one queued notice. Returns the outcome word."""
    contact = None
    if note.get("trusted_contact_id"):
        contact = service._fetch_one(
            db, "rsn_trusted_contacts", id=note["trusted_contact_id"]
        )
    if contact is None:
        _record_outcome(
            db, note, outcome="skipped", reason=REASON_CONTACT_REMOVED, now=now
        )
        _mark_failed(db, note)
        service._audit(
            db,
            note["user_id"],
            "welfare.notify_skipped",
            f"notification:{note['id']}",
            REASON_CONTACT_REMOVED,
            now=now,
        )
        return "skipped"

    ctx = service.get_member_context(db, note["user_id"], now=now)
    if ctx.banned:
        _record_outcome(
            db, note, outcome="skipped", reason=REASON_MEMBER_BANNED, now=now
        )
        _mark_failed(db, note)
        service._audit(
            db,
            note["user_id"],
            "welfare.notify_skipped",
            f"notification:{note['id']}",
            REASON_MEMBER_BANNED,
            now=now,
        )
        return "skipped"

    channel_value = resolver(note.get("contact_channel_hash"))
    if not channel_value:
        _record_outcome(
            db,
            note,
            outcome="undelivered",
            reason=REASON_CHANNEL_UNRESOLVED,
            now=now,
            dedupe=True,
        )
        return "undelivered"

    channel = "email" if "@" in channel_value else "sms"
    sender = senders.get(channel)
    if sender is None:
        _record_outcome(
            db,
            note,
            outcome="undelivered",
            reason=REASON_NO_SENDER,
            now=now,
            dedupe=True,
        )
        return "undelivered"

    subject, body = _message(db, note)
    result = sender(channel=channel, to=channel_value, subject=subject, body=body)
    if not result.ok:
        from ..notify.routing import _sanitize_error

        _record_outcome(
            db,
            note,
            outcome="provider_failed",
            reason=_sanitize_error(result.error) or "provider_failed",
            provider=result.provider,
            now=now,
        )
        return "provider_failed"

    service.mark_notification_sent(db, note["id"], now=now)
    _record_outcome(
        db,
        note,
        outcome="sent",
        reason=None,
        provider=result.provider,
        provider_message_id=result.provider_message_id,
        now=now,
    )
    service._audit(
        db,
        note["user_id"],
        "welfare.notify_sent",
        f"notification:{note['id']}",
        f"provider:{result.provider}",
        now=now,
    )
    return "sent"


# ---------------------------------------------------------------------------
# The drain
# ---------------------------------------------------------------------------


def run_delivery(
    db, now=None, *, resolver=None, senders=None, limit=DEFAULT_LIMIT
) -> dict:
    """One delivery pass: fan out, then drain the queue.

    resolver / senders are injectable seams; the defaults are the
    real Notify-side directory and the settings-built providers,
    which today resolve and configure nothing — so a default run
    fans out, records channel_unresolved, and sends nothing."""
    now = service._resolve_now(now)
    if resolver is None:
        resolver = directory_resolver()
    if senders is None:
        senders = configured_senders()

    summary = {
        "fanned_out": _fan_out(db, now=now),
        "examined": 0,
        "sent": 0,
        "undelivered": 0,
        "provider_failed": 0,
        "skipped": 0,
    }
    queued = [
        n
        for n in service._fetch(db, "rsn_notifications", kind=WELFARE_KIND)
        if n.get("status") == "queued"
    ]
    queued.sort(key=lambda r: str(r.get("created_at") or ""))
    for note in queued[:limit]:
        summary["examined"] += 1
        outcome = _deliver_one(db, note, resolver=resolver, senders=senders, now=now)
        summary[outcome] += 1
    if summary["examined"]:
        log.info("notify worker: %s", summary)
    return summary
