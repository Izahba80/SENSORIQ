"""Probe destructive uniquement pour ses propres processus : cycle de vie d'un scope systemd.

Vérifie qu'un lanceur intermédiaire, protégé par PR_SET_PDEATHSIG, arrête un scope
systemd entier lorsque son superviseur disparaît brutalement. Le worker crée aussi
un descendant détaché (nouvelle session) afin de vérifier que systemd le tue malgré
sa sortie du groupe POSIX. Aucun fichier du projet ni configuration système n'est modifié.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import textwrap
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from shutil import which

import psutil

MEMORY_LIMIT_BYTES = 64 * 1024 * 1024


def wait_until(predicate: Callable[[], bool], timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return predicate()


def process_gone(pid: int) -> bool:
    try:
        psutil.Process(pid)
    except psutil.NoSuchProcess:
        return True
    return False


def cgroup_path(pid: int) -> str | None:
    try:
        for line in Path(f"/proc/{pid}/cgroup").read_text(encoding="utf-8").splitlines():
            if line.startswith("0::"):
                return line[3:]
    except (FileNotFoundError, ProcessLookupError, PermissionError):
        return None
    return None


def command(args: list[str], timeout: float = 8.0) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - arguments are built only from controlled values.
        args, check=False, capture_output=True, text=True, timeout=timeout
    )


def main() -> int:
    report: dict[str, object] = {
        "status": "NOT_AVAILABLE",
        "manager": "user",
        "scope_created": False,
        "memory_max_verified": False,
        "worker_placed": False,
        "detached_child_placed": False,
        "supervisor_killed": False,
        "launcher_reaped": False,
        "worker_gone": False,
        "detached_child_gone": False,
    }
    systemd_run = which("systemd-run")
    systemctl = which("systemctl")
    if not sys.platform.startswith("linux") or not systemd_run or not systemctl:
        report["reason"] = "Linux, systemd-run and systemctl are required"
        return emit(report)
    user_status = command([systemctl, "--user", "is-system-running"])
    if user_status.returncode not in (0, 1):
        report["reason"] = "the systemd user manager is unavailable: " + user_status.stderr.strip()
        return emit(report)

    # Dès que le gestionnaire utilisateur est accessible, toute erreur du probe
    # est un échec de validation et non une simple indisponibilité.
    report["status"] = "FAILED"

    with tempfile.TemporaryDirectory(prefix="sensoriq-scope-lifecycle-") as directory:
        root = Path(directory)
        pids_file = root / "worker-pids.json"
        supervisor_file = root / "supervisor.json"
        error_file = root / "launcher-error.txt"
        unit = f"sensoriq-lifecycle-{os.getpid()}-{uuid.uuid4().hex[:8]}.scope"

        child_code = "import time; time.sleep(300)"
        worker_code = textwrap.dedent(
            f"""
            import json, os, subprocess, sys, time
            child = subprocess.Popen(
                [sys.executable, "-c", {child_code!r}],
                start_new_session=True,
            )
            with open({str(pids_file)!r}, "w", encoding="utf-8") as stream:
                json.dump({{"worker": os.getpid(), "child": child.pid}}, stream)
            time.sleep(300)
            """
        )
        launcher_code = textwrap.dedent(
            f"""
            import ctypes, os, signal, subprocess, sys, time
            stopped = False
            parent_pid = os.getppid()

            def on_parent_death(_signum, _frame):
                global stopped
                stopped = True

            signal.signal(signal.SIGTERM, on_parent_death)
            libc = ctypes.CDLL(None, use_errno=True)
            if libc.prctl(1, int(signal.SIGTERM), 0, 0, 0) != 0 or os.getppid() != parent_pid:
                open({str(error_file)!r}, "w", encoding="utf-8").write("parent-death guard failed")
                raise SystemExit(2)

            client = subprocess.Popen(
                [
                    {systemd_run!r}, "--user", "--scope",
                    "--unit={unit.removesuffix(".scope")}",
                    "--property=MemoryMax={MEMORY_LIMIT_BYTES}",
                    "--quiet", "--", sys.executable, "-c", {worker_code!r},
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline and not os.path.exists({str(pids_file)!r}):
                if stopped or client.poll() is not None:
                    break
                time.sleep(0.05)
            if not os.path.exists({str(pids_file)!r}) and client.poll() is None:
                stopped = True

            while client.poll() is None:
                if stopped:
                    subprocess.run(
                        [{systemctl!r}, "--user", "stop", {unit!r}],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        timeout=10,
                        check=False,
                    )
                time.sleep(0.05)

            try:
                client.wait(timeout=10)
            except subprocess.TimeoutExpired:
                client.kill()
                client.wait(timeout=5)
            """
        )
        supervisor_code = textwrap.dedent(
            f"""
            import json, subprocess, sys, time
            launcher = subprocess.Popen(
                [sys.executable, "-c", {launcher_code!r}],
                start_new_session=True,
            )
            with open({str(supervisor_file)!r}, "w", encoding="utf-8") as stream:
                json.dump({{"launcher": launcher.pid}}, stream)
            time.sleep(300)
            """
        )

        supervisor = subprocess.Popen(  # noqa: S603 - fixed interpreter and generated probe code.
            [sys.executable, "-c", supervisor_code],
            start_new_session=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        pids: dict[str, int] = {}
        launcher_pid: int | None = None
        try:
            if not wait_until(
                lambda: (pids_file.exists() and supervisor_file.exists()) or error_file.exists(),
                25,
            ):
                report["reason"] = "worker did not start in the transient scope"
                return emit(report)
            if error_file.exists():
                report["reason"] = error_file.read_text(encoding="utf-8")
                return emit(report)
            if not supervisor_file.exists():
                report["reason"] = "supervisor did not publish launcher PID"
                return emit(report)

            pids = json.loads(pids_file.read_text(encoding="utf-8"))
            launcher_pid = int(json.loads(supervisor_file.read_text(encoding="utf-8"))["launcher"])
            worker_pid = int(pids["worker"])
            child_pid = int(pids["child"])
            report["scope_created"] = True

            show = command(
                [
                    systemctl,
                    "--user",
                    "show",
                    unit,
                    "--property=ControlGroup",
                    "--property=MemoryMax",
                    "--value",
                ]
            )
            if show.returncode != 0:
                report["reason"] = "cannot inspect scope: " + show.stderr.strip()
                return emit(report)
            values = show.stdout.splitlines()
            if len(values) < 2:
                report["reason"] = "systemctl returned incomplete scope properties"
                return emit(report)
            group = values[0].strip()
            try:
                configured_limit = int(values[1].strip())
            except ValueError:
                configured_limit = -1
            mount = Path("/sys/fs/cgroup") / group.lstrip("/")
            memory_max = mount / "memory.max"
            report["memory_max_verified"] = (
                configured_limit == MEMORY_LIMIT_BYTES
                and memory_max.is_file()
                and memory_max.read_text(encoding="utf-8").strip() == str(MEMORY_LIMIT_BYTES)
            )
            report["worker_placed"] = cgroup_path(worker_pid) == group
            report["detached_child_placed"] = cgroup_path(child_pid) == group

            supervisor.kill()
            supervisor.wait(timeout=5)
            report["supervisor_killed"] = supervisor.returncode is not None
            report["worker_gone"] = wait_until(lambda: process_gone(worker_pid), 12)
            report["detached_child_gone"] = wait_until(lambda: process_gone(child_pid), 12)
            report["launcher_reaped"] = wait_until(lambda: process_gone(launcher_pid), 12)

            required = (
                "scope_created",
                "memory_max_verified",
                "worker_placed",
                "detached_child_placed",
                "supervisor_killed",
                "launcher_reaped",
                "worker_gone",
                "detached_child_gone",
            )
            if all(report[key] is True for key in required):
                report["status"] = "AVAILABLE"
                report["reason"] = (
                    "parent death triggered systemd scope stop; "
                    "worker and detached child disappeared"
                )
            else:
                report["reason"] = "one or more lifecycle or cgroup verification checks failed"
        except (OSError, subprocess.SubprocessError, ValueError, KeyError) as error:
            report["reason"] = f"{type(error).__name__}: {error}"
        finally:
            command([systemctl, "--user", "stop", unit], timeout=10)
            if supervisor.poll() is None:
                supervisor.kill()
                supervisor.wait(timeout=5)
            for pid in [*pids.values(), *([launcher_pid] if launcher_pid else [])]:
                if not process_gone(int(pid)):
                    with __import__("contextlib").suppress(psutil.Error):
                        proc = psutil.Process(int(pid))
                        if proc.is_running() and proc.status() != psutil.STATUS_ZOMBIE:
                            proc.kill()
    return emit(report)


def emit(report: dict[str, object]) -> int:
    print("SYSTEMD_SCOPE_LIFECYCLE_PROBE")
    print(json.dumps(report, indent=2, sort_keys=True))
    exit_codes = {"AVAILABLE": 0, "FAILED": 1, "NOT_AVAILABLE": 2}
    return exit_codes.get(str(report.get("status")), 1)


if __name__ == "__main__":
    raise SystemExit(main())
