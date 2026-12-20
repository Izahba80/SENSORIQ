# ruff: noqa: S101  (assert est l'idiome des tests pytest)
"""Contrat d'estimation mémoire préalable des tâches du spike S2."""

import pytest
from benchmarks.s2_executions.tasks import MB, TaskEstimate, estimate_task


@pytest.mark.parametrize("kind", ["noop", "blocks", "ignore_cancel", "silent"])
def test_non_allocating_tasks_have_no_incremental_memory_reservation(kind: str) -> None:
    estimate = estimate_task(kind, {})

    assert estimate == TaskEstimate(estimated_bytes=0, heavy=False)


def test_mem_hog_estimate_accounts_for_last_full_chunk() -> None:
    estimate = estimate_task("mem_hog", {"max_mb": 65, "chunk_mb": 32})

    assert estimate.estimated_bytes == 3 * 32 * MB
    assert estimate.heavy is True


def test_mem_spike_estimate_uses_requested_allocation() -> None:
    estimate = estimate_task("mem_spike", {"mb": 128})

    assert estimate.estimated_bytes == 128 * MB
    assert estimate.heavy is True


def test_tree_alloc_estimate_aggregates_all_children() -> None:
    estimate = estimate_task("tree_alloc", {"children": 4, "child_mb": 96})

    assert estimate.estimated_bytes == 4 * 96 * MB
    assert estimate.heavy is True


@pytest.mark.parametrize(
    ("lib", "expected_bytes", "heavy"),
    [
        ("python", 64 * MB, True),
        ("numpy", 64 * MB, True),
        ("duckdb", 128 * MB, True),
        ("unknown", 0, False),
    ],
)
def test_probe_alloc_estimate_depends_on_library(
    lib: str, expected_bytes: int, heavy: bool
) -> None:
    estimate = estimate_task("probe_alloc", {"lib": lib, "mb": 64})

    assert estimate.estimated_bytes == expected_bytes
    assert estimate.heavy is heavy


def test_duckdb_bounded_uses_its_declared_memory_limit() -> None:
    estimate = estimate_task(
        "duckdb_bounded",
        {"rows": 6_000_000, "memory_limit_mb": 256, "temp_dir": "unused-test-directory"},
    )

    assert estimate.estimated_bytes == 256 * MB
    assert estimate.heavy is True


def test_import_probe_requires_an_explicit_estimate_for_modules() -> None:
    with pytest.raises(ValueError, match="estimated_mb"):
        estimate_task("import_probe", {"modules": ["numpy", "duckdb"]})

    estimate = estimate_task(
        "import_probe",
        {"modules": ["numpy", "duckdb"], "estimated_mb": 180},
    )

    assert estimate.estimated_bytes == 180 * MB
    assert estimate.heavy is False


@pytest.mark.parametrize(
    ("estimated_bytes", "heavy"),
    [
        (-1, False),
        (True, False),
        (1.5, False),
        (1, 1),
    ],
)
def test_task_estimate_rejects_invalid_field_values(estimated_bytes: object, heavy: object) -> None:
    with pytest.raises(ValueError, match=r"(entier|négatif|booléen)"):
        TaskEstimate(estimated_bytes=estimated_bytes, heavy=heavy)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("kind", "params"),
    [
        ("mem_hog", {"max_mb": 0}),
        ("mem_hog", {"max_mb": 32, "chunk_mb": 0}),
        ("mem_spike", {"mb": -1}),
        ("tree_alloc", {"children": 0, "child_mb": 1}),
        ("tree_alloc", {"children": 1, "child_mb": 0}),
        ("probe_alloc", {"lib": "python", "mb": 0}),
        ("duckdb_bounded", {"rows": 0, "memory_limit_mb": 1}),
        ("duckdb_bounded", {"rows": 1, "memory_limit_mb": 0}),
        ("import_probe", {"modules": ["numpy"], "estimated_mb": 0}),
    ],
)
def test_invalid_allocation_parameters_are_rejected(kind: str, params: dict[str, object]) -> None:
    with pytest.raises(ValueError, match="strictement positif"):
        estimate_task(kind, params)


def test_unknown_task_kind_is_rejected() -> None:
    with pytest.raises(ValueError, match="inconnue"):
        estimate_task("not-a-task", {})


def test_all_registered_tasks_are_non_resumable_by_default() -> None:
    from benchmarks.s2_executions.tasks import TASKS, TASK_RESUMABILITY, is_task_resumable

    assert set(TASK_RESUMABILITY) == set(TASKS)
    assert all(value is False for value in TASK_RESUMABILITY.values())
    assert all(not is_task_resumable(kind) for kind in TASKS)
    assert not is_task_resumable("unknown-task")
