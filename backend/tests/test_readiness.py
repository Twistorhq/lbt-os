"""Readiness checks report pass/fail only and fail when any check fails.

Prepared by Twistor Holdings LLC
"""

from app.readiness import compliance_rules_check, run_checks


def _boom():
    raise RuntimeError("postgres://user:secret@host/db refused")


def test_all_pass_is_ready():
    assert run_checks({"a": lambda: None, "b": lambda: 1}) == (
        True,
        {"a": True, "b": True},
    )


def test_one_failure_is_not_ready_and_leaks_nothing():
    ok, checks = run_checks({"database": _boom, "compliance_rules": lambda: None})
    assert ok is False
    assert checks == {"database": False, "compliance_rules": True}
    assert "secret" not in repr(checks)


def test_compliance_rule_table_loads():
    compliance_rules_check()
