"""TW-1497: the Social session tick must actually be scheduled.

Finding X2 of the Phase 1 Social review: sessions.run_tick drives
midpoint welfare prompts (and reports recurring-series instances
due), but the app scheduler registered only the three Trades jobs,
so the tick never ran in production. These tests pin the
registration: starting the app scheduler must register a
social_tick job on a one-minute interval, alongside the legacy
jobs, and the job must invoke sessions.run_tick.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from app.services import scheduler


@pytest.fixture()
def started_scheduler():
    scheduler.start_scheduler()
    try:
        yield scheduler._scheduler
    finally:
        scheduler.stop_scheduler()


class TestSocialTickRegistration:
    def test_social_tick_job_is_registered(self, started_scheduler):
        job = started_scheduler.get_job("social_tick")
        assert job is not None, "run_tick is not scheduled (finding X2)"

    def test_social_tick_runs_every_minute(self, started_scheduler):
        job = started_scheduler.get_job("social_tick")
        assert job is not None
        assert job.trigger.interval == timedelta(minutes=1)

    def test_legacy_trades_jobs_still_registered(self, started_scheduler):
        for job_id in ("weekly_sync", "weekly_brief", "monthly_audit"):
            assert started_scheduler.get_job(job_id) is not None


class TestSocialTickJobBody:
    def test_job_invokes_run_tick_with_the_app_db(self, monkeypatch):
        calls = []

        class _Db:
            pass

        db = _Db()
        monkeypatch.setattr(scheduler, "get_db", lambda: db)

        from app.social import sessions

        def fake_run_tick(db_arg, now=None):
            calls.append(db_arg)
            return {"welfare_prompts_created": 0, "prompts_due": {}}

        monkeypatch.setattr(sessions, "run_tick", fake_run_tick)
        scheduler._job_social_tick()
        assert calls == [db]

    def test_job_swallows_tick_errors(self, monkeypatch):
        # Scheduler jobs are fire-and-forget: a tick failure is
        # logged, never raised into the scheduler thread.
        monkeypatch.setattr(scheduler, "get_db", lambda: object())

        from app.social import sessions

        def boom(db_arg, now=None):
            raise RuntimeError("tick broke")

        monkeypatch.setattr(sessions, "run_tick", boom)
        scheduler._job_social_tick()  # must not raise
