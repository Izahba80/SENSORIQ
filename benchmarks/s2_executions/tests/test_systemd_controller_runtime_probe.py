"""Tests for transient-unit cleanup in the systemd runtime probe."""

# ruff: noqa: S101

from __future__ import annotations

import subprocess

from benchmarks.s2_executions import systemd_controller_runtime_probe as probe


def test_cleanup_stops_active_units_then_resets_all_terminal_units(
    monkeypatch,
) -> None:
    calls: list[list[str]] = []
    terminal = {"worker.service"}

    def fake_run(args: list[str], timeout: float = 10.0):
        calls.append(args)
        if args[2] == "stop":
            terminal.add(args[3])
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(probe, "run", fake_run)
    monkeypatch.setattr(
        probe,
        "unit_inactive",
        lambda _systemctl, unit: unit in terminal,
    )
    monkeypatch.setattr(probe, "unit_loaded", lambda _systemctl, _unit: True)

    errors = probe.cleanup_units(
        "systemctl",
        ["supervisor.service"],
        ["supervisor.service", "worker.service"],
    )

    assert errors == []
    assert calls == [
        ["systemctl", "--user", "stop", "supervisor.service"],
        ["systemctl", "--user", "reset-failed", "worker.service"],
        ["systemctl", "--user", "reset-failed", "supervisor.service"],
    ]


def test_cleanup_does_not_reset_a_unit_that_remains_active(monkeypatch) -> None:
    calls: list[list[str]] = []

    def fake_run(args: list[str], timeout: float = 10.0):
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(probe, "run", fake_run)
    monkeypatch.setattr(probe, "unit_inactive", lambda _systemctl, _unit: False)
    monkeypatch.setattr(probe, "unit_loaded", lambda _systemctl, _unit: True)

    errors = probe.cleanup_units(
        "systemctl",
        ["worker.service"],
        ["worker.service"],
    )

    assert errors == ["reset-failed skipped for non-terminal unit worker.service"]
    assert calls == [["systemctl", "--user", "stop", "worker.service"]]


def test_cleanup_skips_reset_for_transient_units_already_unloaded(monkeypatch) -> None:
    calls: list[list[str]] = []

    def fake_run(args: list[str], timeout: float = 10.0):
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(probe, "run", fake_run)
    monkeypatch.setattr(probe, "unit_inactive", lambda _systemctl, _unit: True)
    monkeypatch.setattr(probe, "unit_loaded", lambda _systemctl, _unit: False)

    errors = probe.cleanup_units(
        "systemctl",
        [],
        ["worker-a.service", "worker-b.service"],
    )

    assert errors == []
    assert calls == []


def test_cleanup_failure_overrides_available_probe_result() -> None:
    report: dict[str, object] = {
        "status": "AVAILABLE",
        "reason": "worker lifecycle checks passed",
    }

    probe.record_cleanup_failure(
        report,
        ["stop worker.service: access denied", "reset-failed supervisor.service: timeout"],
    )

    assert report["status"] == "FAILED"
    assert report["reason"] == (
        "worker lifecycle checks passed; systemd probe cleanup failed: "
        "stop worker.service: access denied; "
        "reset-failed supervisor.service: timeout"
    )


def test_cleanup_failure_sets_reason_when_probe_has_no_prior_reason() -> None:
    report: dict[str, object] = {"status": "FAILED"}

    probe.record_cleanup_failure(report, ["stop worker.service: timeout"])

    assert report["status"] == "FAILED"
    assert report["reason"] == "systemd probe cleanup failed: stop worker.service: timeout"


def test_cleanup_failure_forces_nonzero_probe_exit_and_preserves_diagnostics() -> None:
    report: dict[str, object] = {
        "status": "AVAILABLE",
        "reason": "worker lifecycle checks passed",
    }

    exit_code, preserve_diagnostics = probe.finalize_cleanup(
        report,
        0,
        ["stop worker.service: timeout"],
    )

    assert exit_code == 1
    assert preserve_diagnostics is True
    assert report["status"] == "FAILED"
    assert "systemd probe cleanup failed" in str(report["reason"])


def test_successful_cleanup_preserves_probe_exit_code() -> None:
    report: dict[str, object] = {"status": "AVAILABLE"}

    exit_code, preserve_diagnostics = probe.finalize_cleanup(report, 0, [])

    assert exit_code == 0
    assert preserve_diagnostics is False
    assert report["status"] == "AVAILABLE"


def test_cleanup_reports_unknown_load_state_instead_of_assuming_unloaded(
    monkeypatch,
) -> None:
    calls: list[list[str]] = []

    def fake_run(args: list[str], timeout: float = 10.0):
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, "", "")

    def fail_to_read_load_state(_systemctl: str, _unit: str) -> bool:
        raise RuntimeError("systemctl show unavailable")

    monkeypatch.setattr(probe, "run", fake_run)
    monkeypatch.setattr(probe, "unit_inactive", lambda _systemctl, _unit: True)
    monkeypatch.setattr(probe, "unit_loaded", fail_to_read_load_state)

    errors = probe.cleanup_units(
        "systemctl",
        [],
        ["worker.service"],
    )

    assert errors == ["load-state worker.service: systemctl show unavailable"]
    assert calls == []

