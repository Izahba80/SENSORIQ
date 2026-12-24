"""Runtime proof for durable CLI recovery after an unexpected Supervisor crash.

The probe starts a real generation through the public CLI, kills only its systemd
MainPID, and verifies that status/start remain fail-closed while stop performs a
verified systemd fallback and reconciles the private SQLite state.
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import cast

from benchmarks.s2_executions import systemd_supervisor_runtime_probe as runtime_probe
from benchmarks.s2_executions.supervisor_identity import supervisor_unit_name
from sensoriq.execution.generation_state import GenerationRecord, GenerationStateStore

_CLI_ENTRYPOINT = (
    "from sensoriq.cli.main import main; raise SystemExit(main())"
)
_TERMINAL_STATES = frozenset({"inactive", "failed"})


def _run(
    arguments: list[str],
    *,
    timeout: float = 10.0,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run a probe-owned system command with a bounded timeout."""
    return subprocess.run(  # noqa: S603
        arguments,
        check=False,
        capture_output=True,
        text=True,
        timeout=timeout,
        env=env,
    )


def _run_cli(
    arguments: list[str],
    *,
    env: dict[str, str],
) -> subprocess.CompletedProcess[str]:
    """Invoke the actual CLI entry point in a fresh interpreter."""
    return subprocess.run(  # noqa: S603
        [sys.executable, "-c", _CLI_ENTRYPOINT, *arguments],
        check=False,
        capture_output=True,
        text=True,
        timeout=45.0,
        env=env,
    )


def _parse_cli_payload(result: subprocess.CompletedProcess[str]) -> dict[str, object]:
    """Decode the CLI JSON response and reject non-object payloads."""
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as error:
        detail = result.stderr.strip() or result.stdout.strip() or "sortie vide"
        raise RuntimeError(f"sortie JSON CLI invalide: {detail}") from error
    if not isinstance(payload, dict):
        raise RuntimeError("la sortie JSON CLI doit être un objet")
    return cast(dict[str, object], payload)


def _require_record(
    store: GenerationStateStore,
    *,
    generation_id: str,
    phase: str,
    main_pid: int | None = None,
    control_group: str | None = None,
) -> GenerationRecord:
    """Require the durable record to retain the exact generation and requested phase."""
    record = store.get()
    if record is None:
        raise RuntimeError("enregistrement durable Supervisor absent")
    if record.generation_id != generation_id:
        raise RuntimeError("la génération persistée a changé")
    if record.phase != phase:
        raise RuntimeError(
            f"phase persistée inattendue: {record.phase!r}, attendu {phase!r}"
        )
    if main_pid is not None and record.main_pid != main_pid:
        raise RuntimeError("MainPID persisté inattendu")
    if control_group is not None and record.control_group != control_group:
        raise RuntimeError("ControlGroup persisté inattendu")
    return record


def _wait_for_process_exit(
    *,
    proc_root: Path,
    pid: int,
    expected_start_time: int,
    timeout: float,
) -> None:
    """Wait for the original PID identity to disappear, not merely change state."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        observed = runtime_probe._process_start_time(proc_root, pid)
        if observed is None or observed != expected_start_time:
            return
        time.sleep(0.05)
    raise TimeoutError(f"le processus Supervisor PID {pid} est toujours présent")


def _wait_for_terminal_unit(
    *,
    systemctl: str,
    unit_name: str,
    timeout: float,
) -> runtime_probe.UnitState:
    """Wait for systemd to record a terminal unit state and zero MainPID."""
    deadline = time.monotonic() + timeout
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            state = runtime_probe._unit_state(systemctl, unit_name)
        except (OSError, RuntimeError, ValueError) as error:
            last_error = error
        else:
            if state.active_state in _TERMINAL_STATES and state.main_pid == 0:
                return state
        time.sleep(0.05)
    raise TimeoutError(
        f"l'unité {unit_name} n'est pas devenue terminale"
    ) from last_error


def _wait_for_empty_cgroup(
    *,
    cgroup_root: Path,
    control_group: str,
    timeout: float,
) -> int:
    """Wait until the recorded cgroup is empty or has been removed by systemd."""
    directory = runtime_probe._cgroup_directory(cgroup_root, control_group)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        count = runtime_probe._count_cgroup_processes(directory)
        if count == 0:
            return 0
        time.sleep(0.05)
    raise TimeoutError(f"le cgroup {control_group} n'est pas vide")


def _emit(report: dict[str, object], exit_code: int) -> int:
    print("SYSTEMD_SUPERVISOR_CRASH_RECOVERY_RUNTIME_PROBE")
    print(json.dumps(report, indent=2, sort_keys=True))
    return exit_code


def main() -> int:
    """Prove durable-state behavior after SIGKILL of the real CLI-owned daemon."""
    available, reason, runtime_directory = runtime_probe._preflight()
    report: dict[str, object] = {
        "result": "not_available" if not available else "failure",
        "environment": "wsl2" if os.environ.get("WSL_INTEROP") else "linux",
        "manager": "user",
        "preflight": reason,
        "generation": {},
        "crash": {},
        "cli_recovery": {},
        "cleanup_errors": [],
    }
    if not available or runtime_directory is None:
        return _emit(report, 2)

    systemctl = shutil.which("systemctl")
    if systemctl is None or os.name != "posix":
        report["result"] = "not_available"
        report["reason"] = "systemctl POSIX est requis"
        return _emit(report, 2)

    temporary_root = Path(tempfile.mkdtemp(prefix="sensoriq-supervisor-crash-recovery-"))
    os.chmod(temporary_root, 0o700)
    data_root = temporary_root / "data"
    database = temporary_root / "execution.sqlite"
    workdir = temporary_root / "work"
    state_path = temporary_root / "state" / "supervisor.sqlite3"
    data_root.mkdir(mode=0o700)
    workdir.mkdir(mode=0o700)
    environment = os.environ.copy()
    environment["XDG_RUNTIME_DIR"] = str(runtime_directory)

    state_store: GenerationStateStore | None = None
    generation_id: str | None = None
    unit_name: str | None = None
    control_group: str | None = None
    preserve_diagnostics = True
    exit_code = 1

    try:
        start_result = _run_cli(
            [
                "supervisor",
                "start",
                "--data-root",
                str(data_root),
                "--db",
                str(database),
                "--workdir",
                str(workdir),
                "--runtime-dir",
                str(runtime_directory),
                "--state-db",
                str(state_path),
                "--json",
            ],
            env=environment,
        )
        start_payload = _parse_cli_payload(start_result)
        if start_result.returncode != 0 or start_payload.get("phase") != "running":
            raise RuntimeError(
                "le démarrage CLI réel a échoué: "
                + json.dumps(start_payload, ensure_ascii=False, sort_keys=True)
            )

        generation_value = start_payload.get("generation_id")
        main_pid_value = start_payload.get("main_pid")
        control_group_value = start_payload.get("control_group")
        if (
            not isinstance(generation_value, str)
            or len(generation_value) != 32
            or any(character not in "0123456789abcdef" for character in generation_value)
            or type(main_pid_value) is not int
            or main_pid_value <= 1
            or not isinstance(control_group_value, str)
            or not control_group_value.startswith("/")
        ):
            raise RuntimeError("identité de génération publiée par la CLI invalide")

        generation_id = generation_value
        supervisor_pid = main_pid_value
        control_group = control_group_value
        unit_name = supervisor_unit_name(generation_id)
        state_store = GenerationStateStore(state_path)
        record = _require_record(
            state_store,
            generation_id=generation_id,
            phase="running",
            main_pid=supervisor_pid,
            control_group=control_group,
        )
        if record.runtime_dir != str(runtime_directory):
            raise RuntimeError("runtime_dir persisté différent du répertoire de lancement")
        if start_payload.get("unit_name") != unit_name:
            raise RuntimeError("nom d'unité publié par la CLI incohérent")
        supervisor_start_time = runtime_probe._process_start_time(
            Path("/proc"),
            supervisor_pid,
        )
        if supervisor_start_time is None:
            raise RuntimeError("MainPID Supervisor absent avant le crash")
        report["generation"] = {
            "generation_id": generation_id,
            "unit_name": unit_name,
            "main_pid": supervisor_pid,
            "control_group": control_group,
            "state_database": str(state_path),
            "database": str(database),
            "workdir": str(workdir),
            "phase_before_crash": record.phase,
        }

        # Simulate a process crash, not the supported graceful shutdown RPC.
        os.kill(supervisor_pid, signal.SIGKILL)
        _wait_for_process_exit(
            proc_root=Path("/proc"),
            pid=supervisor_pid,
            expected_start_time=supervisor_start_time,
            timeout=15.0,
        )
        terminal_state = _wait_for_terminal_unit(
            systemctl=systemctl,
            unit_name=unit_name,
            timeout=15.0,
        )
        runtime_probe._require_unit_exit_state(
            terminal_state,
            scenario="crash du daemon Supervisor",
            expected_result="signal",
            expected_exec_main_code=2,
            expected_exec_main_status=9,
        )
        supervisor_cgroup_processes = _wait_for_empty_cgroup(
            cgroup_root=Path("/sys/fs/cgroup"),
            control_group=control_group,
            timeout=15.0,
        )
        report["crash"] = {
            "signal": "SIGKILL",
            "supervisor_gone": True,
            "supervisor_exit": {
                "active_state": terminal_state.active_state,
                "sub_state": terminal_state.sub_state,
                "main_pid": terminal_state.main_pid,
                "result": terminal_state.result,
                "exec_main_code": terminal_state.exec_main_code,
                "exec_main_status": terminal_state.exec_main_status,
            },
            "supervisor_cgroup_processes_after_crash": supervisor_cgroup_processes,
        }

        # status must fail closed and must not erase or rewrite the durable identity.
        status_result = _run_cli(
            ["supervisor", "status", "--state-db", str(state_path), "--json"],
            env=environment,
        )
        status_payload = _parse_cli_payload(status_result)
        if (
            status_result.returncode != 2
            or status_payload.get("code") != "execution.supervisor_status_unavailable"
        ):
            raise RuntimeError("status n'a pas signalé proprement le daemon indisponible")
        _require_record(
            state_store,
            generation_id=generation_id,
            phase="running",
            main_pid=supervisor_pid,
            control_group=control_group,
        )

        # start must not replace an unresolved generation with a new owner.
        second_start_result = _run_cli(
            ["supervisor", "start", "--state-db", str(state_path), "--json"],
            env=environment,
        )
        second_start_payload = _parse_cli_payload(second_start_result)
        if (
            second_start_result.returncode != 2
            or second_start_payload.get("code") != "execution.generation_unresolved"
        ):
            raise RuntimeError("start a tenté de remplacer une génération non résolue")
        _require_record(
            state_store,
            generation_id=generation_id,
            phase="running",
            main_pid=supervisor_pid,
            control_group=control_group,
        )

        # stop must reconcile only this recorded generation through systemd.
        stop_result = _run_cli(
            ["supervisor", "stop", "--state-db", str(state_path), "--json"],
            env=environment,
        )
        stop_payload = _parse_cli_payload(stop_result)
        if (
            stop_result.returncode != 0
            or stop_payload.get("phase") != "stopped"
            or stop_payload.get("stop_method") != "systemd_verified_fallback"
            or stop_payload.get("cgroup_empty_confirmed") is not True
        ):
            raise RuntimeError(
                "stop n'a pas réconcilié la génération par fallback systemd vérifié: "
                + json.dumps(stop_payload, ensure_ascii=False, sort_keys=True)
            )
        stopped_record = _require_record(
            state_store,
            generation_id=generation_id,
            phase="stopped",
        )
        final_cgroup_processes = _wait_for_empty_cgroup(
            cgroup_root=Path("/sys/fs/cgroup"),
            control_group=control_group,
            timeout=5.0,
        )
        report["cli_recovery"] = {
            "status_returncode": status_result.returncode,
            "status_error": status_payload.get("code"),
            "state_after_status": "running",
            "start_returncode": second_start_result.returncode,
            "start_error": second_start_payload.get("code"),
            "state_after_refused_start": "running",
            "stop_returncode": stop_result.returncode,
            "stop_method": stop_payload.get("stop_method"),
            "final_state": stopped_record.phase,
            "final_cgroup_processes": final_cgroup_processes,
        }
        if final_cgroup_processes != 0:
            raise RuntimeError("le cgroup Supervisor n'est pas vide après récupération")

        report["result"] = "success"
        preserve_diagnostics = False
        exit_code = 0
    except Exception as error:
        report["error"] = {
            "type": type(error).__name__,
            "message": str(error),
        }
    finally:
        cleanup_errors: list[str] = []
        if state_store is not None and generation_id is not None and state_path.exists():
            try:
                current = state_store.get()
                if current is not None and current.phase != "stopped":
                    cleanup_result = _run_cli(
                        ["supervisor", "stop", "--state-db", str(state_path), "--json"],
                        env=environment,
                    )
                    if cleanup_result.returncode != 0:
                        cleanup_errors.append(
                            "cleanup CLI stop: "
                            + (cleanup_result.stderr.strip() or cleanup_result.stdout.strip())
                        )
            except Exception as error:
                cleanup_errors.append(f"cleanup CLI stop: {type(error).__name__}: {error}")

        if unit_name is not None:
            reset_result = _run(
                [systemctl, "--user", "reset-failed", unit_name],
                timeout=10.0,
                env=environment,
            )
            if reset_result.returncode != 0:
                detail = reset_result.stderr.strip() or reset_result.stdout.strip()
                cleanup_errors.append("systemctl reset-failed: " + detail)

        report["cleanup_errors"] = cleanup_errors
        if cleanup_errors:
            preserve_diagnostics = True
            report["result"] = "failure"
            exit_code = 1

        if preserve_diagnostics:
            report["diagnostics_directory"] = str(temporary_root)
        else:
            shutil.rmtree(temporary_root, ignore_errors=False)

    return _emit(report, exit_code)


if __name__ == "__main__":
    raise SystemExit(main())
