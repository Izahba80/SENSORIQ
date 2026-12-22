"""Durable, kernel-verified identity for one systemd Supervisor generation."""

from __future__ import annotations

import math
import os
import re
import subprocess
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path

from benchmarks.s2_executions.systemd_lifecycle import (
    SubprocessSystemdRunner,
    SystemdCommandRunner,
)

_GENERATION_ID_RE = re.compile(r"[0-9a-f]{32}$")
_DEFAULT_COMMAND_TIMEOUT_S = 5.0
_IDENTITY_PROPERTIES = ("MainPID", "ActiveState", "SubState", "ControlGroup")


class SupervisorIdentityError(RuntimeError):
    """Raised when the current process cannot prove ownership of its systemd unit."""


@dataclass(frozen=True, slots=True)
class SupervisorIdentity:
    """Immutable systemd ownership snapshot for exactly one Supervisor generation."""

    generation_id: str
    unit_name: str
    main_pid: int
    control_group: str
    uid: int
    process_start_time_ticks: int

    def __post_init__(self) -> None:
        if not isinstance(self.generation_id, str) or not _GENERATION_ID_RE.fullmatch(
            self.generation_id
        ):
            raise ValueError("generation_id doit être un UUID hexadécimal de 32 caractères")
        if self.unit_name != supervisor_unit_name(self.generation_id):
            raise ValueError("unit_name ne correspond pas à generation_id")
        if type(self.main_pid) is not int or self.main_pid <= 1:
            raise ValueError("MainPID invalide")
        if type(self.uid) is not int or self.uid < 0:
            raise ValueError("UID invalide")
        if type(self.process_start_time_ticks) is not int or self.process_start_time_ticks <= 0:
            raise ValueError("heure de démarrage du processus invalide")
        if not _valid_control_group(self.control_group):
            raise ValueError("ControlGroup invalide")

    def worker_unit_name(self, worker_uuid: str) -> str:
        """Build the canonical unit name for one worker of this generation."""
        return worker_unit_name(self.generation_id, worker_uuid)


def new_generation_id() -> str:
    """Create a random UUID-hex identifier for a Supervisor generation."""
    return uuid.uuid4().hex


def supervisor_unit_name(generation_id: str) -> str:
    """Build the canonical owner-unit name from a generation UUID."""
    if not isinstance(generation_id, str) or not _GENERATION_ID_RE.fullmatch(generation_id):
        raise ValueError("generation_id invalide")
    return f"sensoriq-supervisor-{generation_id}.service"


def worker_unit_name(generation_id: str, worker_uuid: str) -> str:
    """Build a worker unit name from technical UUIDs, never from a human label."""
    if not isinstance(generation_id, str) or not _GENERATION_ID_RE.fullmatch(generation_id):
        raise ValueError("generation_id invalide")
    if not isinstance(worker_uuid, str) or not _GENERATION_ID_RE.fullmatch(worker_uuid):
        raise ValueError("worker_uuid invalide")
    return f"sensoriq-worker-{generation_id}-{worker_uuid}.service"


def _valid_control_group(value: str) -> bool:
    if not isinstance(value, str) or not value.startswith("/") or value == "/":
        return False
    components = value.split("/")[1:]
    return all(
        component not in {"", ".", ".."}
        and all(
            character.isascii() and (character.isalnum() or character in "_.:@-")
            for character in component
        )
        for component in components
    )


def _read_process_snapshot(proc_root: Path, pid: int) -> tuple[int, str, int]:
    """Return (starttime ticks, unified cgroup path, effective UID) for a live PID."""
    process_root = proc_root / str(pid)
    try:
        stat_text = (process_root / "stat").read_text(encoding="ascii")
        cgroup_text = (process_root / "cgroup").read_text(encoding="utf-8")
        status_text = (process_root / "status").read_text(encoding="ascii")
    except (OSError, UnicodeError) as error:
        raise SupervisorIdentityError(f"lecture de /proc/{pid} impossible") from error

    # The comm field is parenthesized and can itself contain spaces or ')'.
    closing_paren = stat_text.rfind(")")
    if closing_paren < 0:
        raise SupervisorIdentityError("format /proc/<pid>/stat invalide")
    stat_fields = stat_text[closing_paren + 1 :].split()
    if len(stat_fields) <= 19 or stat_fields[0] in {"Z", "X"}:
        raise SupervisorIdentityError("processus superviseur absent ou non exécutable")
    try:
        start_time_ticks = int(stat_fields[19], 10)
    except ValueError as error:
        raise SupervisorIdentityError("heure de démarrage /proc/<pid>/stat invalide") from error
    if start_time_ticks <= 0:
        raise SupervisorIdentityError("heure de démarrage du processus invalide")

    unified_groups = [line[3:] for line in cgroup_text.splitlines() if line.startswith("0::")]
    if len(unified_groups) != 1 or not _valid_control_group(unified_groups[0]):
        raise SupervisorIdentityError("cgroup v2 du processus superviseur absent ou invalide")

    uid_values: list[int] | None = None
    for line in status_text.splitlines():
        if line.startswith("Uid:"):
            try:
                uid_values = [int(value, 10) for value in line.split()[1:]]
            except ValueError as error:
                raise SupervisorIdentityError("UID /proc/<pid>/status invalide") from error
            break
    if uid_values is None or len(uid_values) < 2 or uid_values[1] < 0:
        raise SupervisorIdentityError("UID effectif du processus superviseur introuvable")

    return start_time_ticks, unified_groups[0], uid_values[1]


def _parse_systemd_properties(output: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for line_number, line in enumerate(output.splitlines(), start=1):
        if not line:
            continue
        name, separator, value = line.partition("=")
        if not separator or not name or name in values:
            raise SupervisorIdentityError(f"sortie systemctl invalide à la ligne {line_number}")
        values[name] = value.strip()
    missing = sorted(set(_IDENTITY_PROPERTIES) - values.keys())
    if missing:
        raise SupervisorIdentityError("propriétés systemctl absentes : " + ", ".join(missing))
    return values


def capture_current_supervisor_identity(
    generation_id: str,
    *,
    runner: SystemdCommandRunner | None = None,
    systemctl: str = "systemctl",
    proc_root: Path = Path("/proc"),
    command_timeout_s: float = _DEFAULT_COMMAND_TIMEOUT_S,
) -> SupervisorIdentity:
    """Prove this process is the active MainPID of its generation's user unit.

    Process start time, effective UID and cgroup are sampled before and after
    the systemd query. A PID reuse or cgroup move during inspection fails closed.
    """
    unit_name = supervisor_unit_name(generation_id)
    if (
        isinstance(command_timeout_s, bool)
        or not isinstance(command_timeout_s, (int, float))
        or not math.isfinite(command_timeout_s)
        or command_timeout_s <= 0
    ):
        raise ValueError("command_timeout_s doit être fini et strictement positif")
    get_effective_uid = getattr(os, "geteuid", None)
    if not sys.platform.startswith("linux") or get_effective_uid is None:
        raise SupervisorIdentityError("l'identité systemd requiert Linux et un UID effectif")

    pid = os.getpid()
    expected_uid = get_effective_uid()
    before = _read_process_snapshot(proc_root, pid)
    if before[2] != expected_uid:
        raise SupervisorIdentityError("UID effectif /proc différent de celui du processus courant")

    active_runner = runner if runner is not None else SubprocessSystemdRunner()
    args = [
        systemctl,
        "--user",
        "show",
        unit_name,
        "--no-pager",
        *(f"--property={name}" for name in _IDENTITY_PROPERTIES),
    ]
    try:
        result = active_runner.run(args, timeout=float(command_timeout_s))
    except (OSError, subprocess.SubprocessError) as error:
        raise SupervisorIdentityError("interrogation de l'unité superviseur impossible") from error
    if result.returncode != 0:
        raise SupervisorIdentityError("systemctl n'a pas confirmé l'unité superviseur active")
    if not isinstance(result.stdout, str):
        raise SupervisorIdentityError("systemctl n'a pas fourni les propriétés de l'unité")

    values = _parse_systemd_properties(result.stdout)
    if values["ActiveState"] != "active" or values["SubState"] != "running":
        raise SupervisorIdentityError("unité superviseur non active ou non stable")
    try:
        main_pid = int(values["MainPID"], 10)
    except ValueError as error:
        raise SupervisorIdentityError("MainPID systemd invalide") from error
    if main_pid <= 1 or main_pid != pid:
        raise SupervisorIdentityError("MainPID systemd différent du processus Supervisor courant")

    control_group = values["ControlGroup"]
    if not _valid_control_group(control_group) or control_group != before[1]:
        raise SupervisorIdentityError(
            "ControlGroup systemd différent du cgroup du processus courant"
        )

    after = _read_process_snapshot(proc_root, pid)
    if after != before:
        raise SupervisorIdentityError("identité du processus modifiée pendant la vérification")

    return SupervisorIdentity(
        generation_id=generation_id,
        unit_name=unit_name,
        main_pid=pid,
        control_group=control_group,
        uid=expected_uid,
        process_start_time_ticks=before[0],
    )



def verify_supervisor_process_identity(
    identity: SupervisorIdentity,
    *,
    proc_root: Path = Path("/proc"),
) -> None:
    """Recheck the expected MainPID's start time, cgroup and effective UID."""
    if not isinstance(identity, SupervisorIdentity):
        raise SupervisorIdentityError("identité Supervisor attendue invalide")
    try:
        current = _read_process_snapshot(proc_root, identity.main_pid)
    except SupervisorIdentityError as error:
        raise SupervisorIdentityError("processus Supervisor attendu absent") from error
    expected = (
        identity.process_start_time_ticks,
        identity.control_group,
        identity.uid,
    )
    if current != expected:
        raise SupervisorIdentityError(
            "identité du MainPID Supervisor modifiée depuis son inspection"
        )


def inspect_supervisor_identity(
    generation_id: str,
    *,
    runner: SystemdCommandRunner | None = None,
    systemctl: str = "systemctl",
    proc_root: Path = Path("/proc"),
    command_timeout_s: float = _DEFAULT_COMMAND_TIMEOUT_S,
) -> SupervisorIdentity:
    """Inspect another process and prove it is the active MainPID of this unit.

    Unlike capture_current_supervisor_identity(), this function is intended for
    a client process that must discover the current daemon's trusted PID/UID.
    The process snapshot is read both before and after systemd inspection.
    """
    unit_name = supervisor_unit_name(generation_id)
    if (
        isinstance(command_timeout_s, bool)
        or not isinstance(command_timeout_s, (int, float))
        or not math.isfinite(command_timeout_s)
        or command_timeout_s <= 0
    ):
        raise ValueError("command_timeout_s doit être fini et strictement positif")
    if not sys.platform.startswith("linux"):
        raise SupervisorIdentityError("l'inspection systemd requiert Linux")

    active_runner = runner if runner is not None else SubprocessSystemdRunner()
    args = [
        systemctl,
        "--user",
        "show",
        unit_name,
        "--no-pager",
        *(f"--property={name}" for name in _IDENTITY_PROPERTIES),
    ]
    try:
        result = active_runner.run(args, timeout=float(command_timeout_s))
    except (OSError, subprocess.SubprocessError) as error:
        raise SupervisorIdentityError("interrogation de l'unité superviseur impossible") from error
    if result.returncode != 0:
        raise SupervisorIdentityError("systemctl n'a pas confirmé l'unité superviseur active")
    if not isinstance(result.stdout, str):
        raise SupervisorIdentityError("systemctl n'a pas fourni les propriétés de l'unité")

    values = _parse_systemd_properties(result.stdout)
    if values["ActiveState"] != "active" or values["SubState"] != "running":
        raise SupervisorIdentityError("unité superviseur non active ou non stable")
    try:
        main_pid = int(values["MainPID"], 10)
    except ValueError as error:
        raise SupervisorIdentityError("MainPID systemd invalide") from error
    if main_pid <= 1:
        raise SupervisorIdentityError("MainPID systemd invalide")

    control_group = values["ControlGroup"]
    if not _valid_control_group(control_group):
        raise SupervisorIdentityError("ControlGroup systemd absent ou invalide")
    before = _read_process_snapshot(proc_root, main_pid)
    if before[1] != control_group:
        raise SupervisorIdentityError(
            "ControlGroup systemd différent du cgroup du MainPID"
        )

    try:
        confirmation_result = active_runner.run(
            args,
            timeout=float(command_timeout_s),
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise SupervisorIdentityError(
            "revalidation de l'unité superviseur impossible"
        ) from error
    if confirmation_result.returncode != 0 or not isinstance(confirmation_result.stdout, str):
        raise SupervisorIdentityError("systemd n'a pas confirmé l'identité du superviseur")
    confirmation = _parse_systemd_properties(confirmation_result.stdout)
    if confirmation != values:
        raise SupervisorIdentityError(
            "propriétés systemd modifiées pendant l'inspection"
        )

    after = _read_process_snapshot(proc_root, main_pid)
    if after != before:
        raise SupervisorIdentityError("identité du MainPID modifiée pendant l'inspection")

    return SupervisorIdentity(
        generation_id=generation_id,
        unit_name=unit_name,
        main_pid=main_pid,
        control_group=control_group,
        uid=before[2],
        process_start_time_ticks=before[0],
    )
