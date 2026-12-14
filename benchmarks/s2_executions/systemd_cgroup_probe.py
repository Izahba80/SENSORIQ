"""Non-destructive feasibility probe for delegated systemd cgroup memory limits.

This probe never allocates memory intentionally. It reports AVAILABLE only after
systemd creates a transient scope, memory.max is verified, a child inherits the
scope, and stopping the scope removes both processes.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

MEMORY_LIMIT_BYTES = 64 * 1024 * 1024


def command(args: list[str], timeout: float = 8.0) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - executable and arguments are fixed by this probe.
        args,
        check=False,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def cgroup_path(pid: int) -> str | None:
    try:
        for line in Path(f"/proc/{pid}/cgroup").read_text(encoding="utf-8").splitlines():
            if line.startswith("0::"):
                return line[3:]
    except (FileNotFoundError, ProcessLookupError, PermissionError):
        return None
    return None


def process_gone(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    except PermissionError:
        return False
    return False


def main() -> int:
    report: dict[str, object] = {
        "status": "NOT_AVAILABLE",
        "reason": "",
        "systemd_run": False,
        "manager": None,
        "scope_created": False,
        "memory_max_verified": None,
        "worker_placed": None,
        "child_placed": None,
        "scope_stopped": None,
        "worker_gone": None,
        "child_gone": None,
    }
    systemd_run = shutil_which("systemd-run")
    systemctl = shutil_which("systemctl")
    if not systemd_run or not systemctl:
        report["reason"] = "systemd-run or systemctl is not installed"
        print(json.dumps(report, indent=2))
        return 0

    report["systemd_run"] = True
    unit = f"sensoriq-cgroup-probe-{os.getpid()}-{uuid.uuid4().hex[:8]}.scope"
    unit_name = unit.removesuffix(".scope")
    with tempfile.TemporaryDirectory(prefix="sensoriq-cgroup-probe-") as directory:
        marker = Path(directory) / "pids.json"
        child_code = "import time; time.sleep(300)"
        worker_code = (
            "import json,subprocess,sys,time; "
            f"child=subprocess.Popen([sys.executable,'-c',{child_code!r}]); "
            f"open({str(marker)!r},'w',encoding='utf-8').write("
            "json.dumps({'worker':__import__('os').getpid(),'child':child.pid})); "
            "time.sleep(300)"
        )
        process: subprocess.Popen[str] | None = None
        worker_pid: int | None = None
        child_pid: int | None = None
        manager_args: list[str] = []
        try:
            start_error = ""
            # Prefer the system manager (CI/server); fall back to the delegated
            # user manager (e.g. WSL) when system-manager authorization is absent.
            for candidate in ([], ["--user"]):
                manager_args = candidate
                args = [
                    systemd_run,
                    *manager_args,
                    "--scope",
                    f"--unit={unit_name}",
                    f"--property=MemoryMax={MEMORY_LIMIT_BYTES}",
                    "--quiet",
                    "--",
                    sys.executable,
                    "-c",
                    worker_code,
                ]
                process = subprocess.Popen(  # noqa: S603 - executable and embedded code are controlled.
                    args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
                )
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline and not marker.exists():
                    if process.poll() is not None:
                        break
                    time.sleep(0.1)
                if marker.exists():
                    break

                stderr = ""
                if process.poll() is not None:
                    _, stderr = process.communicate(timeout=2)
                else:
                    process.terminate()
                    try:
                        process.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=2)
                process = None
                start_error = stderr.strip()[-1200:] or "no worker marker was produced"

            if not marker.exists():
                report["reason"] = (
                    "transient scope could not be started with system or user manager; "
                    + start_error
                )
                return emit(report)

            pids = json.loads(marker.read_text(encoding="utf-8"))
            worker_pid = int(pids["worker"])
            child_pid = int(pids["child"])
            report["scope_created"] = True
            report["manager"] = "user" if manager_args else "system"

            show = command(
                [
                    systemctl,
                    *manager_args,
                    "show",
                    unit,
                    "--property=ControlGroup",
                    "--property=MemoryMax",
                    "--value",
                ]
            )
            if show.returncode != 0:
                report["reason"] = (
                    "systemctl could not inspect the transient scope: " + show.stderr.strip()
                )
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
            mount_path = Path("/sys/fs/cgroup") / group.lstrip("/")
            memory_max = mount_path / "memory.max"
            if configured_limit == MEMORY_LIMIT_BYTES and memory_max.is_file():
                report["memory_max_verified"] = memory_max.read_text(
                    encoding="utf-8"
                ).strip() == str(MEMORY_LIMIT_BYTES)
            report["worker_placed"] = cgroup_path(worker_pid) == group
            report["child_placed"] = cgroup_path(child_pid) == group

            stopped = command([systemctl, *manager_args, "stop", unit], timeout=10)
            report["scope_stopped"] = stopped.returncode == 0
            # Reap the systemd-run client before checking whether the worker PID
            # has disappeared; otherwise a just-killed worker can remain a zombie
            # until its parent is reaped and produce a false NOT_AVAILABLE result.
            if process is not None:
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    pass
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                if process_gone(worker_pid) and process_gone(child_pid):
                    break
                time.sleep(0.1)
            report["worker_gone"] = process_gone(worker_pid)
            report["child_gone"] = process_gone(child_pid)

            required = (
                "scope_created",
                "memory_max_verified",
                "worker_placed",
                "child_placed",
                "scope_stopped",
                "worker_gone",
                "child_gone",
            )
            if all(report[key] is True for key in required):
                report["status"] = "AVAILABLE"
                report["reason"] = (
                    "transient scope, aggregate memory.max, process placement and cleanup verified"
                )
            else:
                report["reason"] = "one or more cgroup scope verification checks failed"
        except (OSError, subprocess.SubprocessError, ValueError, KeyError) as error:
            report["reason"] = f"{type(error).__name__}: {error}"
        finally:
            # Best-effort cleanup is always attempted, including partial setup.
            command([systemctl, *manager_args, "stop", unit], timeout=10)
            if process is not None and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=2)
        return emit(report)


def shutil_which(name: str) -> str | None:
    from shutil import which

    return which(name)


def emit(report: dict[str, object]) -> int:
    print("SYSTEMD_CGROUP_PROBE")
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
