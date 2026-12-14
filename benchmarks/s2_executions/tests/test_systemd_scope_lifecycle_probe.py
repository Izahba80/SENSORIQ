"""Tests du contrat de sortie du probe systemd : aucun scope réel n'est créé."""

# ruff: noqa: S101

from __future__ import annotations

import pytest
from benchmarks.s2_executions import systemd_scope_lifecycle_probe as probe


@pytest.mark.parametrize(
    ("status", "expected"),
    [("AVAILABLE", 0), ("FAILED", 1), ("NOT_AVAILABLE", 2), ("UNKNOWN", 1)],
)
def test_emit_returns_status_specific_exit_code(
    status: str, expected: int, capsys: pytest.CaptureFixture[str]
) -> None:
    result = probe.emit({"status": status, "reason": "test"})
    output = capsys.readouterr().out

    assert result == expected
    assert "SYSTEMD_SCOPE_LIFECYCLE_PROBE" in output
    assert f'"status": "{status}"' in output


def test_main_reports_missing_systemd_as_not_available(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(probe.sys, "platform", "linux")
    monkeypatch.setattr(probe, "which", lambda _name: None)

    assert probe.main() == 2
