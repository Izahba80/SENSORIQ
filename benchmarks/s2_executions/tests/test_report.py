# ruff: noqa: S101  (assert est l'idiome des tests pytest)
"""Les constats automatiques détectent bien les anomalies (et pas seulement le cas nominal)."""

from typing import Any

from benchmarks.s2_executions.report import evaluate
from benchmarks.s2_executions.scenarios import QUICK


def _status(findings: list[dict[str, Any]], finding_id: str) -> str:
    return str(next(f["status"] for f in findings if f["id"] == finding_id))


def _claim(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "jobs": 10,
        "states": {"succeeded": 10},
        "double_claims": 0,
        "never_claimed": 0,
        "run_log_rows": 10,
        "claim_ms": {"p95": 1.0},
        "jobs_per_s": 100.0,
        "busy_errors": 0,
    }
    return {**base, **overrides}


def _orphans(**zombie: Any) -> dict[str, Any]:
    base_zombie: dict[str, Any] = {
        "requeued": True,
        "zombie_was_asleep_when_attempt2_finished": True,
        "zombie_outcomes": {"lost_ownership": 1},
        "final_state": "succeeded",
        "claim_count": 2,
        "finished_by": "w-z2",
        "result_of_attempt2": {"attempt": 2},
        "final_result": {"attempt": 2},
        "result_intact": True,
        "objects_in_store": 1,
        "scratch_files_left": 0,
    }
    return {
        "heartbeat_only": {
            "detect_s": 1.2,
            "threshold_s": 1.0,
            "sweep_s": 0.2,
            "heartbeat_s": 0.25,
            "final_state": "failed",
            "error": "{}",
        },
        "process_exit_watch": {"detect_s": 0.05, "final_state": "failed", "error": "{}"},
        "requeue_and_resume": {
            "requeued": True,
            "final_state": "succeeded",
            "claim_count": 2,
            "finished_by": "w-c2",
        },
        "zombie_fencing": {**base_zombie, **zombie},
    }


def test_nominal_claim_and_zombie_results_pass() -> None:
    findings = evaluate(
        {"claim_contention": {"by_sync": {"NORMAL": _claim()}}, "orphans": _orphans()}, QUICK
    )
    assert _status(findings, "claim.exactly_once[NORMAL]") == "pass"
    assert _status(findings, "orphan.zombie_fencing") == "pass"
    assert _status(findings, "orphan.zombie_cannot_replace_result") == "pass"


def test_double_claim_is_a_failure() -> None:
    findings = evaluate(
        {"claim_contention": {"by_sync": {"NORMAL": _claim(double_claims=1)}}}, QUICK
    )
    assert _status(findings, "claim.exactly_once[NORMAL]") == "fail"


def test_zombie_overwriting_the_result_is_a_failure() -> None:
    findings = evaluate(
        {"orphans": _orphans(final_result={"attempt": 1}, result_intact=False)}, QUICK
    )
    assert _status(findings, "orphan.zombie_cannot_replace_result") == "fail"


def test_zombie_that_published_an_object_is_a_failure() -> None:
    findings = evaluate({"orphans": _orphans(objects_in_store=2)}, QUICK)
    assert _status(findings, "orphan.zombie_cannot_replace_result") == "fail"


def _semantics(mechanism: str, tree_bounded: bool) -> dict[str, Any]:
    return {"runs": [{"mechanism": mechanism, "tree_bounded": tree_bounded}]}


def test_a_per_process_limit_that_bounds_the_tree_contradicts_its_declaration() -> None:
    findings = evaluate({"memory_limit_semantics": _semantics("rlimit_as", True)}, QUICK)
    assert _status(findings, "memory.semantics[rlimit_as]") == "fail"


def test_a_per_process_limit_that_lets_the_tree_pass_matches_its_declaration() -> None:
    findings = evaluate({"memory_limit_semantics": _semantics("rlimit_as", False)}, QUICK)
    assert _status(findings, "memory.semantics[rlimit_as]") == "pass"


def test_a_watchdog_that_fails_to_bound_the_tree_is_a_failure() -> None:
    findings = evaluate({"memory_limit_semantics": _semantics("rss_watchdog", False)}, QUICK)
    assert _status(findings, "memory.semantics[rss_watchdog]") == "fail"


def test_a_crashed_scenario_is_reported_and_others_are_marked_skipped() -> None:
    findings = evaluate({"cancellation": {"error": "RuntimeError: boom"}}, QUICK)
    assert _status(findings, "cancellation.error") == "fail"
    assert _status(findings, "orphans") == "skipped"
