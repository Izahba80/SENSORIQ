# ruff: noqa: S101
"""Vérification fail-closed du compteur de processus du backend POSIX."""

from __future__ import annotations

import importlib
import sys
from typing import Any

import pytest


class FakeProcess:
    def __init__(self, pid: int | None, status: str | None) -> None:
        self.info: dict[str, Any] = {"pid": pid, "status": status}


@pytest.mark.skipif(sys.platform == "win32", reason="backend POSIX uniquement")
def test_unattached_posix_containment_is_unknown() -> None:
    posix = importlib.import_module("benchmarks.s2_executions._posix")
    containment = posix.Containment()

    assert containment.active_processes() == -1


@pytest.mark.skipif(sys.platform == "win32", reason="backend POSIX uniquement")
def test_posix_active_processes_counts_members_and_excludes_zombies(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    posix = importlib.import_module("benchmarks.s2_executions._posix")
    containment = posix.Containment()
    containment.attach(101)
    processes = [
        FakeProcess(101, "running"),
        FakeProcess(102, "sleeping"),
        FakeProcess(103, posix.psutil.STATUS_ZOMBIE),
        FakeProcess(104, "running"),
    ]
    groups = {101: 101, 102: 101, 104: 999}
    monkeypatch.setattr(
        posix.psutil,
        "process_iter",
        lambda *_args, **_kwargs: iter(processes),
    )
    monkeypatch.setattr(posix.os, "getpgid", lambda pid: groups[pid])

    assert containment.active_processes() == 2


@pytest.mark.skipif(sys.platform == "win32", reason="backend POSIX uniquement")
def test_posix_permission_error_is_unknown_not_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    posix = importlib.import_module("benchmarks.s2_executions._posix")
    containment = posix.Containment()
    containment.attach(101)
    monkeypatch.setattr(
        posix.psutil,
        "process_iter",
        lambda *_args, **_kwargs: iter([FakeProcess(101, "running")]),
    )

    def denied(_pid: int) -> int:
        raise PermissionError("permission denied")

    monkeypatch.setattr(posix.os, "getpgid", denied)

    assert containment.active_processes() == -1


@pytest.mark.skipif(sys.platform == "win32", reason="backend POSIX uniquement")
def test_posix_access_denied_during_inventory_is_unknown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    posix = importlib.import_module("benchmarks.s2_executions._posix")
    containment = posix.Containment()
    containment.attach(101)

    def denied(*_args: object, **_kwargs: object) -> Any:
        raise posix.psutil.AccessDenied(pid=101)

    monkeypatch.setattr(posix.psutil, "process_iter", denied)

    assert containment.active_processes() == -1


@pytest.mark.skipif(sys.platform == "win32", reason="backend POSIX uniquement")
def test_posix_process_disappearance_during_scan_is_not_counted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    posix = importlib.import_module("benchmarks.s2_executions._posix")
    containment = posix.Containment()
    containment.attach(101)
    monkeypatch.setattr(
        posix.psutil,
        "process_iter",
        lambda *_args, **_kwargs: iter([FakeProcess(101, "running")]),
    )

    def disappeared(_pid: int) -> int:
        raise ProcessLookupError

    monkeypatch.setattr(posix.os, "getpgid", disappeared)

    assert containment.active_processes() == 0


@pytest.mark.skipif(sys.platform == "win32", reason="backend POSIX uniquement")
def test_posix_missing_process_metadata_is_unknown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    posix = importlib.import_module("benchmarks.s2_executions._posix")
    containment = posix.Containment()
    containment.attach(101)
    monkeypatch.setattr(
        posix.psutil,
        "process_iter",
        lambda *_args, **_kwargs: iter([FakeProcess(101, None)]),
    )

    assert containment.active_processes() == -1
