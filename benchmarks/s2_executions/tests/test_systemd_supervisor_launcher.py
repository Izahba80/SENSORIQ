"""Tests for systemd Supervisor launch, readiness and verified stop."""

# ruff: noqa: S101

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from benchmarks.s2_executions import systemd_supervisor_launcher
from benchmarks.s2_executions.supervisor_identity import (
    SupervisorIdentity,
    supervisor_unit_name,
)
from benchmarks.s2_executions.supervisor_ipc import SupervisorIpcError
from benchmarks.s2_executions.supervisor_rpc import JsonValue, SupervisorRpcResponse

GENERATION_ID = "a" * 32


class FakeRunner:
    def __init__(
        self,
        *,
        start_returncode: int = 0,
        start_timeout: bool = False,
        stop_returncode: int = 0,
        load_state: str = "loaded",
        active_state: str = "inactive",
        sub_state: str = "dead",
        main_pid: int = 0,
        control_group: str = "",
    ) -> None:
        self.start_returncode = start_returncode
        self.start_timeout = start_timeout
        self.stop_returncode = stop_returncode
        self.load_state = load_state
        self.active_state = active_state
        self.sub_state = sub_state
        self.main_pid = main_pid
        self.control_group = control_group
        self.commands: list[list[str]] = []

    def run(
        self,
        args: Any,
        *,
        timeout: float,
    ) -> subprocess.CompletedProcess[str]:
        command = list(args)
        self.commands.append(command)
        if command[0] == "systemd-run":
            if self.start_timeout:
                raise subprocess.TimeoutExpired(command, timeout)
            return subprocess.CompletedProcess(
                command,
                self.start_returncode,
                "",
                "systemd-run failed" if self.start_returncode else "",
            )
        if command[:3] == ["systemctl", "--user", "stop"]:
            return subprocess.CompletedProcess(command, self.stop_returncode, "", "stop failed")
        if command[:3] == ["systemctl", "--user", "show"]:
            return subprocess.CompletedProcess(
                command,
                0,
                (
                    f"LoadState={self.load_state}\n"
                    f"ActiveState={self.active_state}\n"
                    f"SubState={self.sub_state}\n"
                    f"MainPID={self.main_pid}\n"
                    f"ControlGroup={self.control_group}\n"
                ),
                "",
            )
        raise AssertionError(f"Unexpected command: {command}")


class FakeClient:
    def __init__(
        self,
        generation_id: str,
        *,
        ping_result: object | None = None,
        shutdown_result: object | None = None,
        fail_ping: bool = False,
    ) -> None:
        self.generation_id = generation_id
        self.ping_result = ping_result
        self.shutdown_result = shutdown_result
        self.fail_ping = fail_ping
        self.calls: list[str] = []

    def call(
        self,
        operation: str,
        arguments: dict[str, JsonValue] | None = None,
        *,
        request_id: str | None = None,
    ) -> SupervisorRpcResponse:
        self.calls.append(operation)
        if operation == "ping":
            if self.fail_ping:
                raise SupervisorIpcError("socket pas encore prêt")
            result = (
                {"ok": True, "generation_id": self.generation_id}
                if self.ping_result is None
                else self.ping_result
            )
            return SupervisorRpcResponse(
                self.generation_id,
                "b" * 32,
                result=result,  # type: ignore[arg-type]
            )
        result = (
            {"accepted": True, "generation_id": self.generation_id}
            if self.shutdown_result is None
            else self.shutdown_result
        )
        return SupervisorRpcResponse(
            self.generation_id,
            "c" * 32,
            result=result,  # type: ignore[arg-type]
        )


def _identity(generation_id: str) -> SupervisorIdentity:
    return SupervisorIdentity(
        generation_id=generation_id,
        unit_name=supervisor_unit_name(generation_id),
        main_pid=os.getpid(),
        control_group=f"/user.slice/sensoriq-supervisor-{generation_id}.service",
        uid=os.geteuid(),
        process_start_time_ticks=12345,
    )


def _runtime_directory(tmp_path: Path) -> Path:
    runtime = tmp_path / "runtime"
    runtime.mkdir(mode=0o700)
    runtime.chmod(0o700)
    return runtime


def _launcher(
    tmp_path: Path,
    runner: FakeRunner,
    client: FakeClient,
    *,
    identity_inspector: Any | None = None,
    startup_timeout_s: float = 0.1,
    python_executable: Path | None = None,
    retain_exit_metadata: bool = False,
) -> systemd_supervisor_launcher.SystemdSupervisorLauncher:
    def inspect(generation_id: str) -> SupervisorIdentity:
        if identity_inspector is not None:
            return identity_inspector(generation_id)
        return _identity(generation_id)

    def make_client(
        _path: Path,
        identity: SupervisorIdentity,
        _timeout: float,
    ) -> FakeClient:
        created = FakeClient(
            identity.generation_id,
            ping_result=client.ping_result,
            shutdown_result=client.shutdown_result,
            fail_ping=client.fail_ping,
        )
        created.calls = client.calls
        return created

    return systemd_supervisor_launcher.SystemdSupervisorLauncher(
        runner=runner,
        python_executable=python_executable,
        cgroup_root=tmp_path / "cgroup",
        generation_id_factory=lambda: GENERATION_ID,
        working_directory=tmp_path,
        command_timeout_s=0.2,
        startup_timeout_s=startup_timeout_s,
        shutdown_timeout_s=0.2,
        poll_interval_s=0.01,
        retain_exit_metadata=retain_exit_metadata,
        identity_inspector=inspect,
        client_factory=make_client,
    )


@pytest.mark.skipif(
    not sys.platform.startswith("linux"),
    reason="liens symboliques Python testés sous Linux",
)
def test_start_preserves_virtualenv_python_symlink_in_systemd_command(
    tmp_path: Path,
) -> None:
    python_link = tmp_path / ".venv" / "bin" / "python"
    python_link.parent.mkdir(parents=True)
    python_link.symlink_to(Path(sys.executable).resolve())

    runner = FakeRunner()
    client = FakeClient(GENERATION_ID)
    launcher = _launcher(
        tmp_path,
        runner,
        client,
        python_executable=python_link,
    )
    handle = launcher.start(
        db=tmp_path / "queue.db",
        workdir=tmp_path / "work",
        runtime_dir=_runtime_directory(tmp_path),
    )

    command = runner.commands[0]
    expected_python = os.path.abspath(os.fspath(python_link))
    assert command[command.index("--") + 1] == expected_python
    assert expected_python != str(python_link.resolve())
    handle.stop()


@pytest.mark.skipif(
    not sys.platform.startswith("linux"),
    reason="systemd launcher Linux uniquement",
)
def test_start_builds_safe_systemd_run_argv_and_waits_for_authenticated_ping(
    tmp_path: Path,
) -> None:
    runner = FakeRunner()
    client = FakeClient(GENERATION_ID)
    launcher = _launcher(tmp_path, runner, client)

    handle = launcher.start(
        db=tmp_path / "queue.db",
        workdir=tmp_path / "work",
        runtime_dir=_runtime_directory(tmp_path),
        sample_ms=150,
        mem_limit_mb=1024,
        watch_deaths=True,
        memory_budget_bytes=2_000_000,
        memory_max_heavy=1,
    )

    command = runner.commands[0]
    assert command[:3] == ["systemd-run", "--user", "--quiet"]
    assert f"--unit={handle.unit_name}" in command
    assert "--property=Type=exec" in command
    assert "--property=Restart=no" in command
    assert "--property=KillMode=control-group" in command
    assert "--" in command
    assert "sensoriq.execution.supervisor_daemon" in command
    assert command[command.index("--generation-id") + 1] == handle.generation_id
    assert command[command.index("--db") + 1] == str((tmp_path / "queue.db").resolve())
    assert command[command.index("--watch-deaths")] == "--watch-deaths"
    assert client.calls == ["ping"]
    handle.stop()
    assert client.calls == ["ping", "shutdown"]
    assert runner.commands[1][:3] == ["systemctl", "--user", "stop"]
    assert runner.commands[2][:3] == ["systemctl", "--user", "show"]


@pytest.mark.skipif(
    not sys.platform.startswith("linux"),
    reason="systemd launcher Linux uniquement",
)
def test_start_can_retain_exit_metadata_for_runtime_diagnostics(
    tmp_path: Path,
) -> None:
    runner = FakeRunner()
    launcher = _launcher(
        tmp_path,
        runner,
        FakeClient(GENERATION_ID),
        retain_exit_metadata=True,
    )

    handle = launcher.start(
        db=tmp_path / "queue.db",
        workdir=tmp_path / "work",
        runtime_dir=_runtime_directory(tmp_path),
    )

    command = runner.commands[0]
    assert "--remain-after-exit" in command
    assert command.index("--remain-after-exit") < command.index("--")
    handle.stop()


@pytest.mark.skipif(
    not sys.platform.startswith("linux"),
    reason="systemd launcher Linux uniquement",
)
def test_start_rejects_wrong_generation_identity_and_stops_unit(
    tmp_path: Path,
) -> None:
    runner = FakeRunner()
    client = FakeClient(GENERATION_ID)

    def wrong_identity(generation_id: str) -> SupervisorIdentity:
        return _identity("d" * 32)

    launcher = _launcher(
        tmp_path,
        runner,
        client,
        identity_inspector=wrong_identity,
        startup_timeout_s=0.03,
    )
    with pytest.raises(systemd_supervisor_launcher.SystemdCommandError):
        launcher.start(
            db=tmp_path / "queue.db",
            workdir=tmp_path / "work",
            runtime_dir=_runtime_directory(tmp_path),
        )
    assert runner.commands[0][0] == "systemd-run"
    assert any(command[:3] == ["systemctl", "--user", "stop"] for command in runner.commands)


@pytest.mark.skipif(
    not sys.platform.startswith("linux"),
    reason="systemd launcher Linux uniquement",
)
def test_start_cleans_up_when_rpc_ping_is_not_ready_before_deadline(
    tmp_path: Path,
) -> None:
    runner = FakeRunner()
    client = FakeClient(GENERATION_ID, fail_ping=True)
    launcher = _launcher(tmp_path, runner, client, startup_timeout_s=0.03)

    with pytest.raises(systemd_supervisor_launcher.SystemdCommandError, match="expiration"):
        launcher.start(
            db=tmp_path / "queue.db",
            workdir=tmp_path / "work",
            runtime_dir=_runtime_directory(tmp_path),
        )
    assert client.calls
    assert any(command[:3] == ["systemctl", "--user", "stop"] for command in runner.commands)


@pytest.mark.skipif(
    not sys.platform.startswith("linux"),
    reason="systemd launcher Linux uniquement",
)
def test_stop_verifies_inactive_unit_and_empty_cgroup(
    tmp_path: Path,
) -> None:
    runner = FakeRunner()
    client = FakeClient(GENERATION_ID)
    launcher = _launcher(tmp_path, runner, client)
    handle = launcher.start(
        db=tmp_path / "queue.db",
        workdir=tmp_path / "work",
        runtime_dir=_runtime_directory(tmp_path),
    )

    handle.stop()
    handle.stop()

    assert client.calls == ["ping", "shutdown"]
    assert sum(command[:3] == ["systemctl", "--user", "stop"] for command in runner.commands) == 1


@pytest.mark.parametrize(
    "timeout_field",
    ["command_timeout_s", "startup_timeout_s", "shutdown_timeout_s", "poll_interval_s"],
)
def test_launcher_rejects_invalid_timeout(tmp_path: Path, timeout_field: str) -> None:
    runner = FakeRunner()
    with pytest.raises(ValueError, match="doit être fini et strictement positif"):
        systemd_supervisor_launcher.SystemdSupervisorLauncher(
            runner=runner,
            working_directory=tmp_path,
            **{timeout_field: 0},
        )


@pytest.mark.skipif(
    not sys.platform.startswith("linux"),
    reason="systemd launcher Linux uniquement",
)
@pytest.mark.parametrize("failure_mode", ["nonzero", "timeout"])
def test_start_failure_always_attempts_verified_cleanup(
    tmp_path: Path,
    failure_mode: str,
) -> None:
    runner = FakeRunner(
        start_returncode=1 if failure_mode == "nonzero" else 0,
        start_timeout=failure_mode == "timeout",
    )
    client = FakeClient(GENERATION_ID)
    launcher = _launcher(tmp_path, runner, client)

    with pytest.raises(systemd_supervisor_launcher.SystemdCommandError):
        launcher.start(
            db=tmp_path / "queue.db",
            workdir=tmp_path / "work",
            runtime_dir=_runtime_directory(tmp_path),
        )

    assert runner.commands[0][0] == "systemd-run"
    assert any(command[:3] == ["systemctl", "--user", "stop"] for command in runner.commands)
    assert any(command[:3] == ["systemctl", "--user", "show"] for command in runner.commands)


@pytest.mark.skipif(
    not sys.platform.startswith("linux"),
    reason="systemd launcher Linux uniquement",
)
def test_start_failure_reports_unconfirmed_cleanup(tmp_path: Path) -> None:
    runner = FakeRunner(start_returncode=1, stop_returncode=1)
    launcher = _launcher(tmp_path, runner, FakeClient(GENERATION_ID))

    with pytest.raises(
        systemd_supervisor_launcher.SystemdCommandError,
        match="nettoyage de l'unité non confirmé",
    ):
        launcher.start(
            db=tmp_path / "queue.db",
            workdir=tmp_path / "work",
            runtime_dir=_runtime_directory(tmp_path),
        )


def test_runtime_directory_symlink_is_rejected(tmp_path: Path) -> None:
    target = _runtime_directory(tmp_path)
    link = tmp_path / "runtime-link"
    link.symlink_to(target, target_is_directory=True)

    with pytest.raises(
        systemd_supervisor_launcher.SystemdCommandError,
        match="répertoire réel",
    ):
        systemd_supervisor_launcher._validate_runtime_directory(link)


@pytest.mark.skipif(
    not sys.platform.startswith("linux"),
    reason="systemd launcher Linux uniquement",
)
def test_start_passes_explicit_systemd_worker_backend_options(
    tmp_path: Path,
) -> None:
    runner = FakeRunner()
    launcher = _launcher(tmp_path, runner, FakeClient(GENERATION_ID))

    handle = launcher.start(
        db=tmp_path / "queue.sqlite",
        workdir=tmp_path / "work",
        runtime_dir=_runtime_directory(tmp_path),
        worker_backend_mode="systemd",
        systemd_worker_memory_max_bytes=256 * 1024 * 1024,
    )

    command = runner.commands[0]
    assert command[command.index("--worker-backend") + 1] == "systemd"
    assert command[command.index("--systemd-worker-memory-max-bytes") + 1] == str(256 * 1024 * 1024)
    handle.stop()


@pytest.mark.skipif(
    not sys.platform.startswith("linux"),
    reason="systemd launcher Linux uniquement",
)
@pytest.mark.parametrize("memory_max", [None, 0, -1, True])
def test_start_rejects_systemd_worker_backend_without_positive_memory_max(
    tmp_path: Path,
    memory_max: int | None,
) -> None:
    runner = FakeRunner()
    launcher = _launcher(tmp_path, runner, FakeClient(GENERATION_ID))

    with pytest.raises(ValueError, match="strictement positif"):
        launcher.start(
            db=tmp_path / "queue.sqlite",
            workdir=tmp_path / "work",
            runtime_dir=_runtime_directory(tmp_path),
            worker_backend_mode="systemd",
            systemd_worker_memory_max_bytes=memory_max,
        )

    assert runner.commands == []


@pytest.mark.skipif(
    not sys.platform.startswith("linux"),
    reason="systemd launcher Linux uniquement",
)
def test_connect_reauthenticates_and_reuses_existing_generation(tmp_path: Path) -> None:
    runtime = _runtime_directory(tmp_path)
    runner = FakeRunner()
    client = FakeClient(GENERATION_ID)
    launcher = _launcher(tmp_path, runner, client)

    handle = launcher.connect(GENERATION_ID, runtime_dir=runtime)

    assert handle.generation_id == GENERATION_ID
    assert handle.unit_name == supervisor_unit_name(GENERATION_ID)
    assert handle.identity.main_pid == os.getpid()
    assert client.calls == ["ping"]
    assert runner.commands == []


@pytest.mark.skipif(
    not sys.platform.startswith("linux"),
    reason="systemd launcher Linux uniquement",
)
def test_connect_rejects_ping_for_another_generation(tmp_path: Path) -> None:
    runtime = _runtime_directory(tmp_path)
    runner = FakeRunner()
    client = FakeClient(GENERATION_ID, ping_result={"ok": True, "generation_id": "b" * 32})
    launcher = _launcher(tmp_path, runner, client)

    with pytest.raises(systemd_supervisor_launcher.SystemdCommandError, match="ping"):
        launcher.connect(GENERATION_ID, runtime_dir=runtime)


@pytest.mark.skipif(
    not sys.platform.startswith("linux"),
    reason="systemd launcher Linux uniquement",
)
def test_start_accepts_a_generation_id_reserved_by_the_cli(tmp_path: Path) -> None:
    runtime = _runtime_directory(tmp_path)
    runner = FakeRunner()
    client = FakeClient(GENERATION_ID)
    launcher = _launcher(tmp_path, runner, client)
    explicit_generation = "d" * 32

    handle = launcher.start(
        generation_id=explicit_generation,
        db=tmp_path / "queue.db",
        workdir=tmp_path / "work",
        runtime_dir=runtime,
    )

    assert handle.generation_id == explicit_generation
    assert handle.unit_name == supervisor_unit_name(explicit_generation)
    start_command = next(command for command in runner.commands if command[0] == "systemd-run")
    assert explicit_generation in start_command


@pytest.mark.skipif(
    not sys.platform.startswith("linux"),
    reason="systemd launcher Linux uniquement",
)
def test_stop_generation_uses_only_the_canonical_unit_name(tmp_path: Path) -> None:
    runner = FakeRunner()
    client = FakeClient(GENERATION_ID)
    launcher = _launcher(tmp_path, runner, client)

    launcher.stop_generation(
        GENERATION_ID,
        expected_control_group=f"/user.slice/sensoriq-supervisor-{GENERATION_ID}.service",
    )

    stop_commands = [
        command for command in runner.commands if command[:3] == ["systemctl", "--user", "stop"]
    ]
    assert stop_commands == [["systemctl", "--user", "stop", supervisor_unit_name(GENERATION_ID)]]


@pytest.mark.skipif(
    not sys.platform.startswith("linux"),
    reason="systemd launcher Linux uniquement",
)
def test_stop_generation_accepts_absent_unit_and_missing_cgroup(
    tmp_path: Path,
) -> None:
    runner = FakeRunner(stop_returncode=5, load_state="not-found")
    launcher = _launcher(tmp_path, runner, FakeClient(GENERATION_ID))
    expected_group = f"/user.slice/sensoriq-supervisor-{GENERATION_ID}.service"

    launcher.stop_generation(
        GENERATION_ID,
        expected_control_group=expected_group,
    )

    assert any(command[:3] == ["systemctl", "--user", "stop"] for command in runner.commands)
    show_commands = [
        command for command in runner.commands if command[:3] == ["systemctl", "--user", "show"]
    ]
    assert len(show_commands) == 1
    assert "--property=LoadState" in show_commands[0]


@pytest.mark.skipif(
    not sys.platform.startswith("linux"),
    reason="systemd launcher Linux uniquement",
)
def test_stop_generation_rejects_absent_unit_with_live_cgroup(
    tmp_path: Path,
) -> None:
    expected_group = f"/user.slice/sensoriq-supervisor-{GENERATION_ID}.service"
    cgroup = tmp_path / "cgroup" / expected_group.lstrip("/")
    cgroup.mkdir(parents=True)
    (cgroup / "cgroup.procs").write_text("4321\n", encoding="ascii")
    runner = FakeRunner(stop_returncode=5, load_state="not-found")
    launcher = _launcher(tmp_path, runner, FakeClient(GENERATION_ID))

    with pytest.raises(
        systemd_supervisor_launcher.SystemdCommandError,
        match="expiration",
    ):
        launcher.stop_generation(
            GENERATION_ID,
            expected_control_group=expected_group,
        )


@pytest.mark.skipif(
    not sys.platform.startswith("linux"),
    reason="systemd launcher Linux uniquement",
)
def test_stop_generation_rejects_failed_stop_while_unit_is_still_loaded(
    tmp_path: Path,
) -> None:
    runner = FakeRunner(
        stop_returncode=1,
        load_state="loaded",
        active_state="active",
        main_pid=4321,
    )
    launcher = _launcher(tmp_path, runner, FakeClient(GENERATION_ID))

    with pytest.raises(
        systemd_supervisor_launcher.SystemdCommandError,
        match="systemctl stop n'a pas confirmé",
    ):
        launcher.stop_generation(GENERATION_ID)


@pytest.mark.skipif(
    not sys.platform.startswith("linux"),
    reason="systemd launcher Linux uniquement",
)
def test_stop_generation_rejects_unexpected_load_state(
    tmp_path: Path,
) -> None:
    runner = FakeRunner(stop_returncode=5, load_state="masked")
    launcher = _launcher(tmp_path, runner, FakeClient(GENERATION_ID))

    with pytest.raises(
        systemd_supervisor_launcher.SystemdCommandError,
        match="LoadState inattendu",
    ):
        launcher.stop_generation(GENERATION_ID)


@pytest.mark.skipif(
    not sys.platform.startswith("linux"),
    reason="systemd launcher Linux uniquement",
)
def test_stop_generation_rejects_unverifiable_cgroup(
    tmp_path: Path,
) -> None:
    expected_group = f"/user.slice/sensoriq-supervisor-{GENERATION_ID}.service"
    (tmp_path / "cgroup" / expected_group.lstrip("/")).mkdir(parents=True)
    runner = FakeRunner(stop_returncode=5, load_state="not-found")
    launcher = _launcher(tmp_path, runner, FakeClient(GENERATION_ID))

    with pytest.raises(
        systemd_supervisor_launcher.SystemdCommandError,
        match=r"fichier cgroup\.procs absent",
    ):
        launcher.stop_generation(
            GENERATION_ID,
            expected_control_group=expected_group,
        )
