"""Packaging regression tests for the SensorIQ execution runtime."""

from __future__ import annotations

from importlib import import_module
from pathlib import Path


def test_execution_modules_live_in_the_product_package() -> None:
    module = import_module("sensoriq.execution.supervisor")
    assert module.__file__ is not None
    module_path = Path(module.__file__).as_posix()

    assert module.__name__ == "sensoriq.execution.supervisor"
    assert "/sensoriq/execution/" in module_path


def test_benchmark_imports_are_compatibility_aliases() -> None:
    for name in ("lifecycle", "supervisor", "worker", "systemd_supervisor_launcher"):
        product_module = import_module(f"sensoriq.execution.{name}")
        benchmark_module = import_module(f"benchmarks.s2_executions.{name}")
        assert benchmark_module is product_module


def test_packaged_runtime_entrypoints_are_importable() -> None:
    generation_state = import_module("sensoriq.execution.generation_state")
    assert callable(generation_state.GenerationStateStore)
    assert callable(generation_state.default_generation_state_path)

    worker = import_module("sensoriq.execution.worker")
    daemon = import_module("sensoriq.execution.supervisor_daemon")

    assert callable(worker.main)
    assert callable(daemon.main)


def test_packaged_runtime_uses_its_package_root_as_default_working_directory() -> None:
    supervisor = import_module("sensoriq.execution.supervisor")
    launcher_module = import_module("sensoriq.execution.systemd_supervisor_launcher")
    assert supervisor.__file__ is not None
    package_root = Path(supervisor.__file__).resolve().parents[2]

    assert package_root == supervisor.EXECUTION_PACKAGE_ROOT
    launcher = launcher_module.SystemdSupervisorLauncher()
    assert launcher.working_directory == package_root
