# ruff: noqa: S101  (assert est l'idiome des tests pytest)
"""Bout en bout avec de vrais processus workers : prise atomique sous contention."""

from pathlib import Path

from benchmarks.s2_executions.scenarios import Run, Sizing, claim_contention

SMALL = Sizing("test", 40, 2, ("NORMAL",), 0.25, 1.0, 0.2, 1, 0.5, 100, 200, (100,), 300, 1)


def test_claim_contention_with_real_worker_processes(tmp_path: Path) -> None:
    result = claim_contention(Run(tmp_path, SMALL))["by_sync"]["NORMAL"]
    assert result["jobs"] == 40
    assert result["states"] == {"succeeded": 40}
    assert result["double_claims"] == 0
    assert result["never_claimed"] == 0
    assert result["run_log_rows"] == 40
    assert result["workers_exit_codes"] == [0, 0]
    assert sum(result["per_worker_jobs"].values()) == 40
    assert result["reservations_after_cleanup"] == 0
    assert result["heavy_after_cleanup"] == 0


def test_claim_contention_replaces_one_task_workers_until_queue_is_empty(
    tmp_path: Path,
) -> None:
    result = claim_contention(Run(tmp_path, SMALL))["by_sync"]["NORMAL"]

    assert result["jobs"] == 40
    assert result["states"] == {"succeeded": 40}
    assert result["workers_finished"] is True
    assert result["workers_exit_codes"] == [0, 0]
    assert sum(result["per_worker_jobs"].values()) == 40
