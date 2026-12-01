"""TW-1507 (finding V4, Major) — retention is executed, not just recorded.

Before this fix nothing ran the retention state machine:
vfy_retention_actions piled up unexecuted (a revoked member's face
template was never destroyed), sweep_staging was never scheduled
(abandoned sessions kept staged images), abandoned sessions kept
their encrypted payloads indefinitely, and the 24-month dormancy
drop had no job.

run_retention is the executor; the scheduler registration test at
the bottom pins that it actually runs. CAPTURE MUST NOT BE ENABLED
before this job exists and runs — that is stated on the ticket.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.verify.engine.config import EngineConfig
from app.verify.engine.retention import run_retention
from app.verify.engine.staging import InMemoryStaging
from app.verify.engine.store import InMemoryVerifyStore

NOW = datetime(2026, 10, 20, 12, 0, tzinfo=timezone.utc)
USER = "u-ama"


def _run(store, staging=None):
    return run_retention(
        store,
        staging if staging is not None else InMemoryStaging(),
        now=NOW,
        config=EngineConfig(),
    )


def _biometric(store, user=USER):
    return store.save_biometric(
        {
            "user_id": user,
            "session_id": "s-1",
            "consent_id": "c-1",
            "template_encrypted": b"live-template-bytes",
            "template_key_ref": "k1",
        }
    )


def _action(store, **overrides):
    row = {
        "user_id": USER,
        "biometric_id": None,
        "document_id": None,
        "action": "destroy_biometric",
        "trigger": "verification_revocation",
        "determined_at": NOW - timedelta(days=1),
        "due_at": NOW - timedelta(days=1),
        "extended_due_at": None,
        "executed_at": None,
        "hold": False,
        "hold_reason": None,
        "notice_sent_at": None,
        "tier_dropped_at": None,
    }
    row.update(overrides)
    return store.add_retention_action(row)


class TestDueActions:
    def test_due_destroy_biometric_action_tombstones_template(self):
        store = InMemoryVerifyStore()
        bio = _biometric(store)
        action = _action(store, biometric_id=bio["id"])

        summary = _run(store)

        assert summary["actions_executed"] == 1
        assert bio["destroyed_at"] == NOW
        assert bio["destruction_trigger"] == "verification_revocation"
        assert bio["template_encrypted"] == b""
        assert action["executed_at"] == NOW

    def test_held_action_is_not_executed(self):
        store = InMemoryVerifyStore()
        bio = _biometric(store)
        action = _action(
            store, biometric_id=bio["id"], hold=True, hold_reason="counsel hold"
        )
        summary = _run(store)
        assert summary["actions_executed"] == 0
        assert bio["destroyed_at"] is None
        assert action["executed_at"] is None

    def test_not_yet_due_action_is_not_executed(self):
        store = InMemoryVerifyStore()
        bio = _biometric(store)
        action = _action(
            store,
            biometric_id=bio["id"],
            due_at=NOW + timedelta(days=3),
        )
        summary = _run(store)
        assert summary["actions_executed"] == 0
        assert bio["destroyed_at"] is None
        assert action["executed_at"] is None


class TestStagingSweep:
    def test_expired_staging_is_swept(self):
        store = InMemoryVerifyStore()
        staging = InMemoryStaging()
        old_ref = staging.put(b"abandoned-selfie")
        # Backdate against the run's fixed clock: 100h before NOW.
        staging._put_at[old_ref] = NOW.timestamp() - 100 * 3600
        fresh_ref = staging.put(b"fresh")
        staging._put_at[fresh_ref] = NOW.timestamp()

        summary = _run(store, staging)

        assert summary["staging_swept"] == 1
        assert staging.refs() == [fresh_ref]


class TestAbandonedSessions:
    def _session(self, store, *, age_hours, status="started", with_doc=True):
        session = store.create_session(
            user_id=USER,
            document_type="passport",
            tier_requested=2,
            engine_version_id="v1",
        )
        # The in-memory double carries no created_at (the production
        # column defaults NOW()); seed it directly on the row.
        session["created_at"] = NOW - timedelta(hours=age_hours)
        if status != "started":
            store.update_session(session["id"], status=status)
        doc = None
        if with_doc:
            doc = store.save_document(
                {
                    "session_id": session["id"],
                    "user_id": USER,
                    "match_payload_encrypted": b"encrypted-payload",
                    "match_payload_cleared_at": None,
                    "image_destroyed_at": None,
                }
            )
        return session, doc

    def test_abandoned_session_expires_and_payload_is_cleared(self):
        store = InMemoryVerifyStore()
        session, doc = self._session(store, age_hours=100)

        summary = _run(store)

        assert summary["sessions_expired"] == 1
        assert session["status"] == "expired"
        assert doc["match_payload_encrypted"] is None
        assert doc["match_payload_cleared_at"] == NOW
        assert doc["image_destroyed_at"] == NOW
        recorded = [
            a for a in store.retention_actions if a["trigger"] == "no_longer_necessary"
        ]
        assert {a["action"] for a in recorded} == {
            "clear_document_payload",
            "destroy_document_image",
        }
        assert all(a["executed_at"] == NOW for a in recorded)

    def test_fresh_and_decided_sessions_are_untouched(self):
        store = InMemoryVerifyStore()
        fresh, _ = self._session(store, age_hours=1)
        decided, decided_doc = self._session(store, age_hours=100, status="passed")
        summary = _run(store)
        assert summary["sessions_expired"] == 0
        assert fresh["status"] == "started"
        assert decided["status"] == "passed"
        assert decided_doc["match_payload_encrypted"] == b"encrypted-payload"


class TestDormancy:
    def _verified_state(self, store, *, last_interaction):
        store.set_verification_state(
            USER,
            identity_anchor_hash="anchor-1",
            status="verified",
            current_tier=2,
            verified_at=last_interaction,
            last_interaction_at=last_interaction,
        )
        store.save_age_attestation(
            {
                "identity_anchor_hash": "anchor-1",
                "band": "25_34",
                "superseded_at": None,
            }
        )

    def test_dormant_member_is_dropped_end_to_end(self):
        store = InMemoryVerifyStore()
        self._verified_state(store, last_interaction=NOW - timedelta(days=800))
        bio = _biometric(store)

        summary = _run(store)

        assert summary["dormancy_dropped"] == 1
        state = store.get_verification_state(USER)
        assert state["status"] == "dropped"
        assert state["current_tier"] == 0
        assert state["dropped_at"] == NOW
        assert state["drop_reason"] == "dormancy_24mo"
        assert bio["destroyed_at"] == NOW
        assert bio["destruction_trigger"] == "dormancy_24mo"
        assert bio["template_encrypted"] == b""
        actions = [
            a for a in store.retention_actions if a["trigger"] == "dormancy_24mo"
        ]
        assert len(actions) == 1
        assert actions[0]["executed_at"] == NOW
        assert actions[0]["tier_dropped_at"] == NOW
        # The schema comment's rule: determined and due ON the
        # 24-month date, not on the day the job happened to run.
        assert actions[0]["determined_at"] < NOW
        assert actions[0]["due_at"] == actions[0]["determined_at"]
        assert store.get_age_attestation("anchor-1")["superseded_at"] == NOW

    def test_recently_active_member_is_not_dropped(self):
        store = InMemoryVerifyStore()
        self._verified_state(store, last_interaction=NOW - timedelta(days=90))
        bio = _biometric(store)
        summary = _run(store)
        assert summary["dormancy_dropped"] == 0
        assert store.get_verification_state(USER)["status"] == "verified"
        assert bio["destroyed_at"] is None


class TestSchedulerRegistration:
    def test_retention_job_is_registered(self, monkeypatch):
        from app.services import scheduler

        registered = {}

        class FakeScheduler:
            def __init__(self, timezone=None):
                self.running = False

            def add_job(self, fn, trigger, id=None, **kwargs):
                registered[id] = fn

            def start(self):
                self.running = True

        monkeypatch.setattr(scheduler, "BackgroundScheduler", FakeScheduler)
        monkeypatch.setattr(scheduler, "_scheduler", None)
        scheduler.start_scheduler()
        assert "verify_retention" in registered
        assert registered["verify_retention"] is scheduler._job_verify_retention
        monkeypatch.setattr(scheduler, "_scheduler", None)
