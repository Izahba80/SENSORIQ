"""Tests isolés du bootstrap systemd : aucun scope réel n'est créé."""

# ruff: noqa: S101

from __future__ import annotations

from pathlib import Path

import pytest
from benchmarks.s2_executions import systemd_scope_bootstrap as bootstrap


class FakeCompletedProcess:
    returncode = 0
    stdout = "/user.slice/sensoriq.scope\n67108864\n"
    stderr = ""


def _fixture(tmp_path: Path, *, memory_max: str = "67108864") -> tuple[Path, Path]:
    cgroup_root = tmp_path / "cgroup"
    group = cgroup_root / "user.slice" / "sensoriq.scope"
    group.mkdir(parents=True)
    (group / "memory.max").write_text(memory_max, encoding="utf-8")
    proc_cgroup = tmp_path / "proc-cgroup"
    proc_cgroup.write_text("0::/user.slice/sensoriq.scope\n", encoding="utf-8")
    return proc_cgroup, cgroup_root


def test_current_cgroup_path_reads_unified_hierarchy(tmp_path: Path) -> None:
    proc_cgroup = tmp_path / "cgroup"
    proc_cgroup.write_text("0::/user.slice/job.scope\n", encoding="utf-8")
    assert bootstrap.current_cgroup_path(proc_cgroup) == "/user.slice/job.scope"


@pytest.mark.parametrize(
    "content",
    [
        "2:cpu:/user.slice/job.scope\n",
        "0::relative/path\n",
        "0::/safe/../escape\n",
        "0::/safe//scope\n",
        "0::/safe/./scope\n",
    ],
)
def test_current_cgroup_path_rejects_missing_or_unsafe_path(tmp_path: Path, content: str) -> None:
    proc_cgroup = tmp_path / "cgroup"
    proc_cgroup.write_text(content, encoding="utf-8")
    with pytest.raises(bootstrap.ScopeVerificationError):
        bootstrap.current_cgroup_path(proc_cgroup)


def test_verify_scope_accepts_matching_membership_and_memory_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    proc_cgroup, cgroup_root = _fixture(tmp_path)
    monkeypatch.setattr(bootstrap.subprocess, "run", lambda *args, **kwargs: FakeCompletedProcess())

    result = bootstrap.verify_scope(
        "sensoriq.scope",
        67108864,
        systemctl="/usr/bin/systemctl",
        proc_cgroup=proc_cgroup,
        cgroup_root=cgroup_root,
    )

    assert result == cgroup_root / "user.slice" / "sensoriq.scope" / "memory.max"


def test_verify_scope_rejects_wrong_cgroup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    proc_cgroup, cgroup_root = _fixture(tmp_path)
    proc_cgroup.write_text("0::/user.slice/other.scope\n", encoding="utf-8")
    monkeypatch.setattr(bootstrap.subprocess, "run", lambda *args, **kwargs: FakeCompletedProcess())

    with pytest.raises(bootstrap.ScopeVerificationError, match="hors du scope"):
        bootstrap.verify_scope(
            "sensoriq.scope",
            67108864,
            systemctl="/usr/bin/systemctl",
            proc_cgroup=proc_cgroup,
            cgroup_root=cgroup_root,
        )


def test_verify_scope_rejects_memory_max_mismatch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    proc_cgroup, cgroup_root = _fixture(tmp_path, memory_max="max")
    monkeypatch.setattr(bootstrap.subprocess, "run", lambda *args, **kwargs: FakeCompletedProcess())

    with pytest.raises(bootstrap.ScopeVerificationError, match=r"memory.max incorrect"):
        bootstrap.verify_scope(
            "sensoriq.scope",
            67108864,
            systemctl="/usr/bin/systemctl",
            proc_cgroup=proc_cgroup,
            cgroup_root=cgroup_root,
        )


def test_verify_scope_rejects_systemd_property_mismatch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    proc_cgroup, cgroup_root = _fixture(tmp_path)

    def wrong_properties(*args: object, **kwargs: object) -> FakeCompletedProcess:
        result = FakeCompletedProcess()
        result.stdout = "/user.slice/sensoriq.scope\nmax\n"
        return result

    monkeypatch.setattr(bootstrap.subprocess, "run", wrong_properties)

    with pytest.raises(bootstrap.ScopeVerificationError, match="MemoryMax systemd incorrect"):
        bootstrap.verify_scope(
            "sensoriq.scope",
            67108864,
            systemctl="/usr/bin/systemctl",
            proc_cgroup=proc_cgroup,
            cgroup_root=cgroup_root,
        )


@pytest.mark.parametrize(
    "unit",
    [
        "bad unit",
        "../sensoriq.scope",
        "/tmp/sensoriq.scope",
        "--help.scope",
        "sensoriq.scope/other",
        ".scope",
    ],
)
def test_verify_scope_rejects_invalid_unit_before_systemctl(
    monkeypatch: pytest.MonkeyPatch, unit: str
) -> None:
    def unexpected_call(*args: object, **kwargs: object) -> FakeCompletedProcess:
        raise AssertionError("systemctl ne doit pas être appelé")

    monkeypatch.setattr(bootstrap.subprocess, "run", unexpected_call)
    with pytest.raises(bootstrap.ScopeVerificationError, match="nom de scope"):
        bootstrap.verify_scope(unit, 67108864, systemctl="/usr/bin/systemctl")


def test_exec_worker_verifies_before_replacing_process(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, list[str]]] = []
    monkeypatch.setattr(bootstrap, "verify_scope", lambda *args, **kwargs: Path("/unused"))
    monkeypatch.setattr(
        bootstrap.os,
        "execvpe",
        lambda executable, command, environment: calls.append((executable, command)),
    )

    bootstrap.exec_worker("sensoriq.scope", 67108864, ["python", "-m", "worker"])

    assert calls == [("python", ["python", "-m", "worker"])]


def test_exec_worker_does_not_exec_when_verification_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    executed: list[bool] = []
    monkeypatch.setattr(
        bootstrap,
        "verify_scope",
        lambda *args, **kwargs: (_ for _ in ()).throw(bootstrap.ScopeVerificationError("bad")),
    )
    monkeypatch.setattr(bootstrap.os, "execvpe", lambda *args: executed.append(True))

    with pytest.raises(bootstrap.ScopeVerificationError, match="bad"):
        bootstrap.exec_worker("sensoriq.scope", 67108864, ["python", "-m", "worker"])

    assert executed == []


@pytest.mark.parametrize(
    "control_group", ["/", "/user.slice/../escape", "/user.slice//bad", "/user.slice/./bad"]
)
def test_scope_properties_rejects_noncanonical_control_group(
    monkeypatch: pytest.MonkeyPatch, control_group: str
) -> None:
    class InvalidControlGroup:
        returncode = 0
        stdout = f"{control_group}\n67108864\n"
        stderr = ""

    monkeypatch.setattr(
        bootstrap.subprocess, "run", lambda *args, **kwargs: InvalidControlGroup()
    )
    with pytest.raises(bootstrap.ScopeVerificationError, match="ControlGroup"):
        bootstrap._scope_properties("sensoriq.scope", "/usr/bin/systemctl")
