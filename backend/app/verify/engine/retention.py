"""Retention execution for the verification engine (TW-1507).

Finding V4: retention was recorded but never executed. The
pipeline and the consent module write vfy_retention_actions and
rely on a job to carry them out; sweep_staging existed but nothing
called it; abandoned sessions kept their encrypted payloads
forever; the 24-month dormancy drop had no job. run_retention is
that job — pure over (store, staging, now, config) so it is tested
against the in-memory doubles; the app scheduler wraps it hourly.

What one run does:
1. Executes every due, unheld retention action. destroy_biometric
   tombstones the template (stamp + trigger together, payload
   emptied — the schema pair CHECK). Document actions ensure the
   document payload is in its cleared state.
2. Sweeps expired staging blobs (the staging TTL).
3. Expires abandoned sessions — non-terminal sessions older than
   the staging TTL — clearing any document payload and recording
   the execution under trigger no_longer_necessary. The payload is
   cleared AT expiry rather than after the schedule's usual 45-day
   window: a staged capture from a session that never finished has
   no retention basis past the TTL, and the finding's harm was
   payloads kept indefinitely.
4. Applies the 24-month dormancy drop: standing dropped, live
   templates tombstoned under dormancy_24mo, the age attestation
   superseded, and one executed retention action per template
   whose determined_at/due_at are the 24-month date itself (the
   schema comment's rule), with tier_dropped_at stamped.

notice_sent_at stays None on dormancy actions: the engine has no
member-notify mechanism today, and this module does not fabricate
one. Wiring the notice is a separate, visible gap.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

from .config import EngineConfig
from .store import VerifyStore, _as_datetime

log = logging.getLogger(__name__)

_NON_TERMINAL_SESSION_STATUSES = ("started", "document_received")
_DORMANCY_MONTHS = 24


def _add_months(at: datetime, months: int) -> datetime:
    month_index = at.month - 1 + months
    year = at.year + month_index // 12
    month = month_index % 12 + 1
    # Clamp the day for short months (Jan 31 + 1mo, Feb 29 + 24mo).
    if month == 12:
        next_month = datetime(year + 1, 1, 1, tzinfo=at.tzinfo)
    else:
        next_month = datetime(year, month + 1, 1, tzinfo=at.tzinfo)
    last_day = (next_month - timedelta(days=1)).day
    return at.replace(year=year, month=month, day=min(at.day, last_day))


def _execute_due_actions(store: VerifyStore, now: datetime) -> int:
    executed = 0
    for action in store.list_due_retention_actions(now):
        if action["action"] == "destroy_biometric" and action.get("biometric_id"):
            store.destroy_biometric(action["biometric_id"], now, action["trigger"])
        elif action.get("document_id"):
            # The pipeline clears at decision time; executing the
            # recorded action re-asserts the cleared state so a row
            # written any other way is also drained honestly.
            store.update_document(
                action["document_id"],
                match_payload_encrypted=None,
                match_payload_cleared_at=now,
                image_destroyed_at=now,
            )
        store.mark_retention_action_executed(action["id"], now)
        executed += 1
    return executed


def _expire_abandoned_sessions(
    store: VerifyStore, now: datetime, ttl_hours: float
) -> int:
    expired = 0
    cutoff = now - timedelta(hours=ttl_hours)
    for session in store.list_sessions():
        if session.get("status") not in _NON_TERMINAL_SESSION_STATUSES:
            continue
        created = session.get("created_at") or session.get("expires_at")
        if created is None or _as_datetime(created) > cutoff:
            continue
        document = store.get_document_for_session(session["id"])
        if document is not None:
            store.update_document(
                document["id"],
                match_payload_encrypted=None,
                match_payload_cleared_at=now,
                image_destroyed_at=now,
            )
            for action_name in ("clear_document_payload", "destroy_document_image"):
                store.add_retention_action(
                    {
                        "user_id": session["user_id"],
                        "biometric_id": None,
                        "document_id": document["id"],
                        "action": action_name,
                        "trigger": "no_longer_necessary",
                        "determined_at": now,
                        "due_at": now,
                        "extended_due_at": None,
                        "executed_at": now,
                        "hold": False,
                        "hold_reason": None,
                        "notice_sent_at": None,
                        "tier_dropped_at": None,
                    }
                )
        store.update_session(session["id"], status="expired")
        expired += 1
    return expired


def _apply_dormancy(store: VerifyStore, now: datetime) -> int:
    dropped = 0
    for state in store.list_verification_states():
        if state.get("status") != "verified":
            continue
        last = state.get("last_interaction_at")
        if not last:
            continue
        drop_date = _add_months(_as_datetime(last), _DORMANCY_MONTHS)
        if drop_date > now:
            continue
        user_id = state["user_id"]
        for biometric in store.list_live_biometrics(user_id):
            store.destroy_biometric(biometric["id"], now, "dormancy_24mo")
            store.add_retention_action(
                {
                    "user_id": user_id,
                    "biometric_id": biometric["id"],
                    "document_id": None,
                    "action": "destroy_biometric",
                    "trigger": "dormancy_24mo",
                    "determined_at": drop_date,
                    "due_at": drop_date,
                    "extended_due_at": None,
                    "executed_at": now,
                    "hold": False,
                    "hold_reason": None,
                    # No member-notify mechanism exists in the
                    # engine; recorded honestly as unsent.
                    "notice_sent_at": None,
                    "tier_dropped_at": now,
                }
            )
        anchor = state.get("identity_anchor_hash")
        if anchor:
            store.supersede_age_attestation(anchor, now)
        store.set_verification_state(
            user_id,
            status="dropped",
            current_tier=0,
            dropped_at=now,
            drop_reason="dormancy_24mo",
        )
        dropped += 1
    return dropped


def run_retention(
    store: VerifyStore,
    staging,
    *,
    now: datetime,
    config: EngineConfig,
) -> dict:
    """One retention pass. Returns the run summary (also logged)."""
    summary = {
        "actions_executed": _execute_due_actions(store, now),
        "staging_swept": len(
            staging.sweep_expired(config.staging_ttl_hours, now=now.timestamp())
        ),
        "sessions_expired": _expire_abandoned_sessions(
            store, now, config.staging_ttl_hours
        ),
        "dormancy_dropped": _apply_dormancy(store, now),
    }
    log.info("verify retention run: %s", summary)
    return summary
