"""Parsing and fail-closed validation for systemd worker-unit properties.

This module does not start or stop services. SystemdWorkerController and the
lifecycle adapter use it to verify ownership, cgroup and resource properties
before the worker readiness handshake is accepted.
"""

from __future__ import annotations

from dataclasses import dataclass


class SystemdPropertyError(RuntimeError):
    """Raised when systemd properties are missing, malformed, or unsafe."""


@dataclass(frozen=True)
class SystemdUnitProperties:
    """Typed snapshot of the systemd properties relevant to worker ownership."""

    main_pid: int
    active_state: str
    sub_state: str
    control_group: str
    kill_mode: str
    memory_max_bytes: int | None
    memory_swap_max_bytes: int | None
    binds_to: frozenset[str]
    after: frozenset[str]
    result: str
    exec_main_code: int
    exec_main_status: int


_REQUIRED_PROPERTIES = frozenset(
    {
        "MainPID",
        "ActiveState",
        "SubState",
        "ControlGroup",
        "KillMode",
        "MemoryMax",
        "MemorySwapMax",
        "BindsTo",
        "After",
        "Result",
        "ExecMainCode",
        "ExecMainStatus",
    }
)


def parse_show_output(output: str) -> dict[str, str]:
    """Parse systemctl show output by key, independent of property order."""
    values: dict[str, str] = {}
    for line_number, line in enumerate(output.splitlines(), start=1):
        if not line:
            continue
        name, separator, value = line.partition("=")
        if not separator or not name:
            raise SystemdPropertyError(
                f"sortie systemctl invalide à la ligne {line_number}: {line!r}"
            )
        if name in values:
            raise SystemdPropertyError(f"propriété systemd dupliquée: {name}")
        values[name] = value.strip()

    missing = sorted(_REQUIRED_PROPERTIES - values.keys())
    if missing:
        raise SystemdPropertyError(
            "propriétés systemd obligatoires absentes: " + ", ".join(missing)
        )
    return values


def _positive_or_zero_int(name: str, value: str) -> int:
    try:
        parsed = int(value, 10)
    except ValueError as error:
        raise SystemdPropertyError(f"{name} n'est pas un entier: {value!r}") from error
    if parsed < 0:
        raise SystemdPropertyError(f"{name} ne peut pas être négatif")
    return parsed


def _nonnegative_int_or_infinity(name: str, value: str) -> int | None:
    """Parse a systemd resource limit, preserving infinity as an unbounded value."""
    if value == "infinity":
        return None
    return _positive_or_zero_int(name, value)


def parse_unit_properties(output: str) -> SystemdUnitProperties:
    """Convert a complete systemctl property response into a typed snapshot."""
    values = parse_show_output(output)
    memory_max = _nonnegative_int_or_infinity("MemoryMax", values["MemoryMax"])
    memory_swap_max = _nonnegative_int_or_infinity("MemorySwapMax", values["MemorySwapMax"])
    control_group = values["ControlGroup"]
    if control_group and (not control_group.startswith("/") or ".." in control_group.split("/")):
        raise SystemdPropertyError(f"ControlGroup invalide: {control_group!r}")

    return SystemdUnitProperties(
        main_pid=_positive_or_zero_int("MainPID", values["MainPID"]),
        active_state=values["ActiveState"],
        sub_state=values["SubState"],
        control_group=control_group,
        kill_mode=values["KillMode"],
        memory_max_bytes=memory_max,
        memory_swap_max_bytes=memory_swap_max,
        binds_to=frozenset(values["BindsTo"].split()),
        after=frozenset(values["After"].split()),
        result=values["Result"],
        exec_main_code=_positive_or_zero_int("ExecMainCode", values["ExecMainCode"]),
        exec_main_status=_positive_or_zero_int("ExecMainStatus", values["ExecMainStatus"]),
    )


def validate_worker_properties(
    properties: SystemdUnitProperties,
    *,
    expected_supervisor_unit: str,
    expected_memory_max_bytes: int,
    expected_control_group: str | None = None,
) -> None:
    """Fail closed unless the worker unit has the expected ownership and limits."""
    failures: list[str] = []
    if properties.main_pid <= 0:
        failures.append("MainPID est nul")
    if properties.active_state != "active" or properties.sub_state not in {
        "running",
        "start",
    }:
        failures.append(
            f"unité non active (ActiveState={properties.active_state!r}, "
            f"SubState={properties.sub_state!r})"
        )
    if not properties.control_group:
        failures.append("ControlGroup est vide")
    if expected_control_group is not None and (properties.control_group != expected_control_group):
        failures.append("ControlGroup ne correspond pas au cgroup attendu")
    if properties.kill_mode != "control-group":
        failures.append("KillMode n'est pas control-group")
    if properties.memory_max_bytes != expected_memory_max_bytes:
        failures.append("MemoryMax ne correspond pas à la limite demandée")
    if properties.memory_swap_max_bytes != 0:
        failures.append("MemorySwapMax doit être égal à zéro (memory.swap.max)")
    if expected_supervisor_unit not in properties.binds_to:
        failures.append("BindsTo ne référence pas le superviseur attendu")
    if expected_supervisor_unit not in properties.after:
        failures.append("After ne référence pas le superviseur attendu")
    if failures:
        raise SystemdPropertyError("validation du worker systemd refusée: " + "; ".join(failures))
