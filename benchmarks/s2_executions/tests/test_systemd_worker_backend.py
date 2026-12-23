# ruff: noqa: S101
"""Tests for the opt-in systemd worker backend."""

from __future__ import annotations

import os
import stat
from pathlib import Path
from typing import Any

from benchmarks.s2_executions import systemd_worker_backend

import pytest

from benchmarks.s2_executions.supervisor_identity import (
    SupervisorIdentity,
    supervisor_unit_name,
)
from benchmarks.s2_executions.worker_backend import WorkerLaunchSpec

GENERATION_ID = "a" * 32
SUPERVISOR = supervisor_unit_name(GENERATION_ID)
OWNER_CGROUP = f"/user.slice/{SUPERVISOR}"


class FakeLifecycle:
    def __init__(self) -> None:
        self.terminated = False
        self.closed = False
        self.empty_waits: list[float] = []

    @property
    def memory_usage_source(self) -> str:
        return "cgroup_memory_current"

    def terminate(self) -> None:
        self.terminated = True

    def wait_for_empty(self, timeout: float) -> bool:
        self.empty_waits.append(timeout)
        return True

    def close(self) -> None:
        self.closed = True


class FakeController:
    def __init__(self) -> None:
        self.startup_timeout = 3.0
        self.cleanup_timeout = 2.0
        self.proc_root = Path("/proc")
        self.kwargs: dict[str, Any] | None = None
        self.lifecycle = FakeLifecycle()
        self.token_file_existed = False
        self.token_file_mode: int | None = None
        self.token_directory_mode: int | None = None
        self.token_value: str | None = None
        self.socket_existed = False
        self.log_file_mode: int | None = None

    def start_worker(self, **kwargs: Any) -> FakeLifecycle:
        self.kwargs = kwargs
        command = kwargs["command"]
        token_path = Path(command[command.index("--readiness-token-file") + 1])
        self.token_file_existed = token_path.exists()
        self.token_file_mode = stat.S_IMODE(token_path.stat().st_mode)
        self.token_directory_mode = stat.S_IMODE(token_path.parent.stat().st_mode)
        self.token_value = token_path.read_text(encoding="ascii")
        self.socket_existed = kwargs["readiness_server"].socket_path.exists()
        log_path = Path(kwargs["log_path"])
        self.log_file_mode = stat.S_IMODE(log_path.stat().st_mode)
        return self.lifecycle


def _identity() -> SupervisorIdentity:
    return SupervisorIdentity(
        generation_id=GENERATION_ID,
        unit_name=SUPERVISOR,
        main_pid=os.getpid(),
        control_group=OWNER_CGROUP,
        uid=os.geteuid(),
        process_start_time_ticks=12345,
    )


def _spec(tmp_path: Path, *, os_mechanism: str = "none", os_limit_mb: int = 0) -> WorkerLaunchSpec:
    workdir = tmp_path / "work"
    workdir.mkdir()
    log_path = workdir / "worker.log"
    return WorkerLaunchSpec(
        worker_id="b" * 32,
        worker_label="heavy worker",
        command=(
            "/usr/bin/python3.12",
            "-m",
            "benchmarks.s2_executions.worker",
            "--worker-id",
            "b" * 32,
            "--die-with-parent",
        ),
        cwd=Path("/workspace/SENSORIQ"),
        stats_path=workdir / "worker.stats.json",
        log_path=log_path,
        os_limit_mb=os_limit_mb,
        os_mechanism=os_mechanism,
    )


@pytest.mark.skipif(not hasattr(os, "geteuid"), reason="backend systemd Linux uniquement")
def test_systemd_backend_passes_v3_handshake_and_owner_identity(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    controller = FakeController()
    identity = _identity()
    verified: list[SupervisorIdentity] = []
    monkeypatch.setattr(
        systemd_worker_backend,
        "verify_supervisor_process_identity",
        lambda value, **_kwargs: verified.append(value),
    )
    backend = systemd_worker_backend.SystemdWorkerBackend(
        identity,
        memory_max_bytes=128 * 1024 * 1024,
        controller=controller,  # type: ignore[arg-type]
    )

    lifecycle = backend.launch(_spec(tmp_path))

    assert lifecycle is controller.lifecycle
    assert verified == [identity, identity]
    assert controller.kwargs is not None
    call = controller.kwargs
    assert call["supervisor_identity"] is identity
    assert call["supervisor_unit"] == SUPERVISOR
    assert call["generation_id"] == GENERATION_ID
    assert call["worker_uuid"] == "b" * 32
    assert call["memory_max_bytes"] == 128 * 1024 * 1024
    assert call["working_directory"] == Path("/workspace/SENSORIQ")
    assert call["log_path"] == tmp_path / "work" / "worker.log"
    command = call["command"]
    assert "--readiness-generation-id" in command
    assert "--readiness-worker-uuid" in command
    assert "--readiness-worker-unit" in command
    assert "--readiness-socket" in command
    assert "--readiness-token-file" in command
    assert "--die-with-parent" not in command
    assert all("one-shot-readiness-token" not in part for part in command)
    token_arg = command[command.index("--readiness-token-file") + 1]
    token_file = Path(token_arg)
    assert controller.token_file_existed
    assert controller.token_file_mode == 0o600
    assert controller.token_directory_mode == 0o700
    assert controller.token_value == call["expected_token"]
    assert controller.socket_existed
    assert controller.log_file_mode == 0o600
    assert not token_file.exists()
    assert call["expected_token"] not in command


@pytest.mark.skipif(not hasattr(os, "geteuid"), reason="backend systemd Linux uniquement")
def test_systemd_backend_rejects_job_object_memory_mechanisms(tmp_path: Path) -> None:
    backend = systemd_worker_backend.SystemdWorkerBackend(
        _identity(),
        memory_max_bytes=128 * 1024 * 1024,
        controller=FakeController(),  # type: ignore[arg-type]
    )
    with pytest.raises(ValueError, match="Job Object"):
        backend.launch(_spec(tmp_path, os_mechanism="job_process_memory", os_limit_mb=128))


@pytest.mark.skipif(not hasattr(os, "geteuid"), reason="backend systemd Linux uniquement")
def test_systemd_backend_owner_identity_failure_prevents_worker_start(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    controller = FakeController()
    monkeypatch.setattr(
        systemd_worker_backend,
        "verify_supervisor_process_identity",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("owner changed")),
    )
    backend = systemd_worker_backend.SystemdWorkerBackend(
        _identity(),
        memory_max_bytes=128 * 1024 * 1024,
        controller=controller,  # type: ignore[arg-type]
    )
    with pytest.raises(RuntimeError, match="owner changed"):
        backend.launch(_spec(tmp_path))
    assert controller.kwargs is None
