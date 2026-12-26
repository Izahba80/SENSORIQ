"""Tests for private log creation and systemd identity polling in probes."""

# ruff: noqa: S101

import os
import stat
from pathlib import Path

import pytest
from benchmarks.s2_executions import systemd_runtime_probe_utils as probe_utils
from benchmarks.s2_executions.supervisor_identity import (
    SupervisorIdentity,
    SupervisorIdentityError,
    supervisor_unit_name,
)

pytestmark = pytest.mark.skipif(
    not hasattr(os, "geteuid"),
    reason="les probes systemd requièrent les primitives UID POSIX",
)


def _identity(main_pid: int = 4321) -> SupervisorIdentity:
    generation_id = "a" * 32
    return SupervisorIdentity(
        generation_id=generation_id,
        unit_name=supervisor_unit_name(generation_id),
        main_pid=main_pid,
        control_group=f"/user.slice/sensoriq-supervisor-{generation_id}.service",
        uid=os.geteuid(),
        process_start_time_ticks=12345,
    )


def test_private_worker_log_is_created_with_mode_0600(tmp_path: Path) -> None:
    private_directory = tmp_path / "private"
    private_directory.mkdir(mode=0o700)
    private_directory.chmod(0o700)
    path = private_directory / "worker.log"

    assert probe_utils.prepare_private_worker_log(path) == path
    assert path.is_file()
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_private_worker_log_refuses_a_broadly_accessible_parent(tmp_path: Path) -> None:
    public_directory = tmp_path / "public"
    public_directory.mkdir(mode=0o700)
    public_directory.chmod(0o755)

    with pytest.raises(RuntimeError, match="non privé"):
        probe_utils.prepare_private_worker_log(public_directory / "worker.log")


def test_private_worker_log_does_not_follow_or_replace_symlink(tmp_path: Path) -> None:
    private_directory = tmp_path / "private"
    private_directory.mkdir(mode=0o700)
    private_directory.chmod(0o700)
    target = private_directory / "target.log"
    target.write_text("keep", encoding="utf-8")
    target.chmod(0o600)
    link = private_directory / "worker.log"
    link.symlink_to(target)

    with pytest.raises(FileExistsError):
        probe_utils.prepare_private_worker_log(link)

    assert link.is_symlink()
    assert target.read_text(encoding="utf-8") == "keep"


def test_inspect_running_supervisor_identity_retries_until_owner_is_running(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    identity = _identity()
    attempts = 0

    def inspect(_generation_id: str) -> SupervisorIdentity:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise SupervisorIdentityError("unité pas encore running")
        return identity

    monkeypatch.setattr(
        probe_utils,
        "inspect_supervisor_identity",
        inspect,
    )
    monkeypatch.setattr(probe_utils.time, "sleep", lambda _seconds: None)

    result = probe_utils.inspect_running_supervisor_identity(
        identity.generation_id,
        expected_main_pid=identity.main_pid,
        timeout_s=1,
    )
    assert result == identity


def test_inspect_running_supervisor_identity_rejects_pid_mismatch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    identity = _identity(main_pid=4321)
    monkeypatch.setattr(
        probe_utils,
        "inspect_supervisor_identity",
        lambda _generation_id: identity,
    )
    monkeypatch.setattr(probe_utils.time, "sleep", lambda _seconds: None)

    with pytest.raises(SupervisorIdentityError, match="indisponible avant échéance"):
        probe_utils.inspect_running_supervisor_identity(
            identity.generation_id,
            expected_main_pid=9876,
            timeout_s=0.01,
        )
