"""Fail-closed tests for systemd property parsing and readiness validation."""

# ruff: noqa: S101

from __future__ import annotations

import pytest
from benchmarks.s2_executions.systemd_properties import (
    SystemdPropertyError,
    parse_show_output,
    parse_unit_properties,
    validate_worker_properties,
)

SUPERVISOR = "sensoriq-supervisor-g1.service"
WORKER_CGROUP = "/user.slice/user-1000.slice/sensoriq-worker-g1.service"


def show_output(**overrides: str) -> str:
    values = {
        "MainPID": "4123",
        "ActiveState": "active",
        "SubState": "running",
        "ControlGroup": WORKER_CGROUP,
        "KillMode": "control-group",
        "MemoryMax": "67108864",
        "MemorySwapMax": "0",
        "BindsTo": SUPERVISOR,
        "After": f"basic.target {SUPERVISOR}",
        "Result": "success",
        "ExecMainCode": "1",
        "ExecMainStatus": "0",
    }
    values.update(overrides)
    return "\n".join(f"{name}={value}" for name, value in values.items())


def test_properties_are_parsed_by_name_not_output_order() -> None:
    output = "\n".join(reversed(show_output().splitlines()))

    properties = parse_unit_properties(output)

    assert properties.main_pid == 4123
    assert properties.control_group == WORKER_CGROUP
    assert properties.memory_max_bytes == 67108864
    assert properties.memory_swap_max_bytes == 0
    assert properties.exec_main_code == 1
    assert properties.exec_main_status == 0
    assert SUPERVISOR in properties.binds_to
    assert SUPERVISOR in properties.after


def test_parser_rejects_missing_required_property() -> None:
    output = "\n".join(
        line for line in show_output().splitlines() if not line.startswith("MemorySwapMax=")
    )

    with pytest.raises(SystemdPropertyError, match="MemorySwapMax"):
        parse_show_output(output)


def test_parser_rejects_duplicate_property() -> None:
    output = show_output() + "\nMainPID=9999"

    with pytest.raises(SystemdPropertyError, match="dupliquée"):
        parse_show_output(output)


def test_parser_requires_exec_main_code() -> None:
    output = "\n".join(
        line for line in show_output().splitlines() if not line.startswith("ExecMainCode=")
    )

    with pytest.raises(SystemdPropertyError, match="ExecMainCode"):
        parse_show_output(output)


@pytest.mark.parametrize("output", ["MainPID", "=value", "MainPID=1\nbroken"])
def test_parser_rejects_malformed_lines(output: str) -> None:
    with pytest.raises(SystemdPropertyError):
        parse_show_output(output)


@pytest.mark.parametrize(
    ("value", "message"),
    [("not-an-int", "entier"), ("-1", "négatif")],
)
def test_parser_rejects_invalid_exec_main_code(value: str, message: str) -> None:
    with pytest.raises(SystemdPropertyError, match=message):
        parse_unit_properties(show_output(ExecMainCode=value))


@pytest.mark.parametrize("property_name", ["MemoryMax", "MemorySwapMax"])
def test_memory_limit_infinity_is_parsed_as_unbounded(property_name: str) -> None:
    properties = parse_unit_properties(show_output(**{property_name: "infinity"}))

    assert (
        getattr(
            properties,
            "memory_max_bytes" if property_name == "MemoryMax" else "memory_swap_max_bytes",
        )
        is None
    )


@pytest.mark.parametrize(
    "control_group",
    ["relative/path", "/safe/../escape", "safe/path"],
)
def test_parser_rejects_unsafe_control_group(control_group: str) -> None:
    with pytest.raises(SystemdPropertyError, match="ControlGroup"):
        parse_unit_properties(show_output(ControlGroup=control_group))


def test_worker_properties_pass_only_when_all_ownership_checks_match() -> None:
    properties = parse_unit_properties(show_output())

    validate_worker_properties(
        properties,
        expected_supervisor_unit=SUPERVISOR,
        expected_memory_max_bytes=67108864,
        expected_control_group=WORKER_CGROUP,
    )


@pytest.mark.parametrize(
    ("overrides", "expected_fragment"),
    [
        ({"MainPID": "0"}, "MainPID"),
        ({"ActiveState": "inactive"}, "non active"),
        ({"KillMode": "process"}, "KillMode"),
        ({"MemoryMax": "infinity"}, "MemoryMax"),
        ({"MemorySwapMax": "infinity"}, "memory.swap.max"),
        ({"MemorySwapMax": "67108864"}, "memory.swap.max"),
        ({"BindsTo": "other.service"}, "BindsTo"),
        ({"After": "basic.target"}, "After"),
        ({"ControlGroup": ""}, "ControlGroup"),
    ],
)
def test_worker_validation_fails_closed(
    overrides: dict[str, str], expected_fragment: str
) -> None:
    properties = parse_unit_properties(show_output(**overrides))

    with pytest.raises(SystemdPropertyError, match=expected_fragment):
        validate_worker_properties(
            properties,
            expected_supervisor_unit=SUPERVISOR,
            expected_memory_max_bytes=67108864,
        )
