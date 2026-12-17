"""Destructive runtime probe: SIGKILL the scope launcher without calling systemctl stop.

Creates only a uniquely named transient user scope and disposable processes.
The scope is explicitly stopped in finally so a failed probe cannot leave them behind.
"""

from __future__ import annotations

import contextlib
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import time
import uuid
from pathlib import Path
from shutil import which

import psutil

MEMORY_LIMIT_BYTES = 64 * 1024 * 1024


def command(args: list[str], timeout: float = 8.0) -> subprocess.CompletedProcess[str]:
    # Arguments are assembled internally from trusted executable paths and constants.
    return subprocess.run(  # noqa: S603
        args, check=False, capture_output=True, text=True, timeout=timeout
    )


def process_gone(pid: int) -> bool:
    try:
        process = psutil.Process(pid)
        return process.status() == psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return True


def wait_until(predicate, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return predicate()


def cgroup_path(pid: int) -> str | None:
    try:
        for line in Path(f"/proc/{pid}/cgroup").read_text(encoding="utf-8").splitlines():
            if line.startswith("0::"):
                return line[3:]
    except (OSError, ProcessLookupError):
        return None
    return None


def main() -> int:
    report: dict[str, object] = {
        "status": "NOT_AVAILABLE",
        "scope_created": False,
        "launcher_sigkill_confirmed": False,
        "systemd_run_client_gone": False,
        "scope_gone_without_systemctl_stop": False,
        "worker_gone_without_systemctl_stop": False,
        "detached_child_gone_without_systemctl_stop": False,
        "worker_in_scope": False,
        "detached_child_in_scope": False,
    }
    systemd_run = which("systemd-run")
    systemctl = which("systemctl")
    if not sys.platform.startswith("linux") or not systemd_run or not systemctl:
        report["reason"] = "Linux, systemd-run and systemctl are required"
        return emit(report)
    manager = command([systemctl, "--user", "is-system-running"])
    if manager.returncode not in (0, 1):
        report["reason"] = "systemd user manager unavailable: " + manager.stderr.strip()
        return emit(report)
    report["status"] = "FAILED"

    unit = f"sensoriq-launcher-sigkill-{os.getpid()}-{uuid.uuid4().hex[:8]}.scope"
    with tempfile.TemporaryDirectory(prefix="sensoriq-launcher-sigkill-") as directory:
        root = Path(directory)
        worker_file = root / "worker.json"
        launcher_file = root / "launcher.json"
        error_file = root / "launcher-error.txt"
        child_code = "import time; time.sleep(300)"
        worker_code = textwrap.dedent(f"""
            import json, os, subprocess, sys, time
            child = subprocess.Popen([sys.executable, "-c", {child_code!r}], start_new_session=True)
            with open({str(worker_file)!r}, "w", encoding="utf-8") as stream:
                json.dump({{"worker_pid": os.getpid(), "child_pid": child.pid}}, stream)
            time.sleep(300)
        """)
        launcher_code = textwrap.dedent(f"""
            import json, os, subprocess, sys, time
            client = subprocess.Popen([
                {systemd_run!r}, "--user", "--scope", "--unit={unit.removesuffix(".scope")}",
                "--property=MemoryMax={MEMORY_LIMIT_BYTES}", "--quiet", "--",
                sys.executable, "-c", {worker_code!r}
            ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            with open({str(launcher_file)!r}, "w", encoding="utf-8") as stream:
                json.dump({{"launcher_pid": os.getpid(), "client_pid": client.pid}}, stream)
            client.wait()
        """)
        # The child command is generated above from this probe's own constants and paths.
        launcher = subprocess.Popen(  # noqa: S603
            [sys.executable, "-c", launcher_code],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        client_pid: int | None = None
        worker_pid: int | None = None
        child_pid: int | None = None
        try:
            ready = wait_until(
                lambda: (worker_file.exists() and launcher_file.exists()) or error_file.exists(),
                25,
            )
            if not ready:
                report["reason"] = "worker did not start in transient scope"
                return emit(report)
            if error_file.exists():
                report["reason"] = error_file.read_text(encoding="utf-8")
                return emit(report)

            worker_info = json.loads(worker_file.read_text(encoding="utf-8"))
            launcher_info = json.loads(launcher_file.read_text(encoding="utf-8"))
            worker_pid = int(worker_info["worker_pid"])
            child_pid = int(worker_info["child_pid"])
            client_pid = int(launcher_info["client_pid"])
            report["scope_created"] = True

            properties = command(
                [
                    systemctl,
                    "--user",
                    "show",
                    unit,
                    "--property=LoadState",
                    "--property=ActiveState",
                    "--property=ControlGroup",
                    "--property=MemoryMax",
                ]
            )
            values = dict(
                line.split("=", 1) for line in properties.stdout.splitlines() if "=" in line
            )
            group = values.get("ControlGroup", "")
            report["worker_in_scope"] = bool(group) and cgroup_path(worker_pid) == group
            report["detached_child_in_scope"] = bool(group) and cgroup_path(child_pid) == group
            report["memory_max_verified"] = (
                values.get("MemoryMax") == str(MEMORY_LIMIT_BYTES)
                and bool(group)
                and (Path("/sys/fs/cgroup") / group.lstrip("/") / "memory.max")
                .read_text(encoding="utf-8")
                .strip()
                == str(MEMORY_LIMIT_BYTES)
            )

            # Critical action: kill the launcher itself. Do NOT call systemctl stop
            # until after the observations below have been recorded.
            launcher.kill()
            launcher.wait(timeout=5)
            report["launcher_sigkill_confirmed"] = launcher.returncode == -9
            report["systemd_run_client_gone"] = wait_until(lambda: process_gone(client_pid), 8)
            report["worker_gone_without_systemctl_stop"] = wait_until(
                lambda: process_gone(worker_pid), 8
            )
            report["detached_child_gone_without_systemctl_stop"] = wait_until(
                lambda: process_gone(child_pid), 8
            )
            after = command(
                [
                    systemctl,
                    "--user",
                    "show",
                    unit,
                    "--property=LoadState",
                    "--property=ActiveState",
                ]
            )
            after_values = dict(
                line.split("=", 1) for line in after.stdout.splitlines() if "=" in line
            )
            report["scope_gone_without_systemctl_stop"] = after_values.get(
                "LoadState"
            ) == "not-found" or after_values.get("ActiveState") in {"inactive", "failed"}

            required = (
                "scope_created",
                "launcher_sigkill_confirmed",
                "worker_in_scope",
                "detached_child_in_scope",
                "systemd_run_client_gone",
                "scope_gone_without_systemctl_stop",
                "worker_gone_without_systemctl_stop",
                "detached_child_gone_without_systemctl_stop",
            )
            if all(report.get(key) is True for key in required):
                report["status"] = "AVAILABLE"
                report["reason"] = (
                    "scope and all processes disappeared after launcher SIGKILL "
                    "without explicit stop"
                )
            else:
                report["reason"] = (
                    "scope or one or more processes survived launcher SIGKILL; inspect observations"
                )
        except (OSError, subprocess.SubprocessError, ValueError, KeyError) as error:
            report["reason"] = f"{type(error).__name__}: {error}"
        finally:
            # Cleanup is deliberately delayed until all no-stop observations are complete.
            command([systemctl, "--user", "stop", unit], timeout=10)
            for pid in (client_pid, worker_pid, child_pid, launcher.pid):
                if pid is not None and not process_gone(pid):
                    with contextlib.suppress(psutil.Error, ProcessLookupError):
                        psutil.Process(pid).kill()
    return emit(report)


def emit(report: dict[str, object]) -> int:
    print("SYSTEMD_SCOPE_LAUNCHER_SIGKILL_PROBE")
    print(json.dumps(report, indent=2, sort_keys=True))
    return {"AVAILABLE": 0, "FAILED": 1, "NOT_AVAILABLE": 2}.get(str(report.get("status")), 1)


if __name__ == "__main__":
    raise SystemExit(main())
