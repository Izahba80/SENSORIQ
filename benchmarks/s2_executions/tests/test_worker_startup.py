"""Politique d'installation de la protection contre la disparition du parent."""

import pytest

from benchmarks.s2_executions import worker


def test_linux_parent_death_guard_failure_stops_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(worker.sys, "platform", "linux")
    monkeypatch.setattr(worker.platform_ops, "die_with_parent", lambda: False)

    with pytest.raises(RuntimeError, match="PR_SET_PDEATHSIG"):
        worker._require_parent_death_protection(True)


def test_linux_parent_death_guard_success_allows_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(worker.sys, "platform", "linux")
    monkeypatch.setattr(worker.platform_ops, "die_with_parent", lambda: True)

    worker._require_parent_death_protection(True)


def test_parent_death_guard_is_not_required_when_disabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(worker.sys, "platform", "linux")

    def unexpected_call() -> bool:
        raise AssertionError("la protection ne devait pas être appelée")

    monkeypatch.setattr(worker.platform_ops, "die_with_parent", unexpected_call)
    worker._require_parent_death_protection(False)


@pytest.mark.parametrize("platform", ["win32", "darwin"])
def test_non_linux_platforms_do_not_require_linux_parent_death_guard(
    monkeypatch: pytest.MonkeyPatch, platform: str
) -> None:
    monkeypatch.setattr(worker.sys, "platform", platform)

    def unexpected_call() -> bool:
        raise AssertionError("PR_SET_PDEATHSIG ne doit pas être appelé hors Linux")

    monkeypatch.setattr(worker.platform_ops, "die_with_parent", unexpected_call)
    worker._require_parent_death_protection(True)


def test_main_installs_parent_guard_before_spawning_child(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace

    monkeypatch.setattr(worker.sys, "platform", "linux")
    monkeypatch.setattr(
        worker,
        "_parse",
        lambda argv: SimpleNamespace(die_with_parent=True, spawn_child_first="child.pid"),
    )
    monkeypatch.setattr(worker.platform_ops, "die_with_parent", lambda: False)
    spawned: list[str] = []
    monkeypatch.setattr(worker, "_spawn_child_first", spawned.append)

    with pytest.raises(RuntimeError, match="PR_SET_PDEATHSIG"):
        worker.main([])

    if spawned:
        raise AssertionError(f"Un enfant a été lancé malgré l’échec de la protection : {spawned}")
