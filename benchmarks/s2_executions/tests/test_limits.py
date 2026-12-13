# ruff: noqa: S101  (assert est l'idiome des tests pytest)
"""Limites mémoire : la différence par processus / agrégée / échantillonnée est explicite."""

from benchmarks.s2_executions import limits


def test_per_process_limit_sets_only_the_per_process_flag() -> None:
    result = limits.job_limits(process_memory_limit_mb=100)
    assert result.flags & limits.JOB_OBJECT_LIMIT_PROCESS_MEMORY
    assert not result.flags & limits.JOB_OBJECT_LIMIT_JOB_MEMORY
    assert result.process_memory_bytes == 100 * limits.MB
    assert result.job_memory_bytes == 0


def test_aggregate_limit_sets_only_the_aggregate_flag() -> None:
    result = limits.job_limits(aggregate_memory_limit_mb=300)
    assert result.flags & limits.JOB_OBJECT_LIMIT_JOB_MEMORY
    assert not result.flags & limits.JOB_OBJECT_LIMIT_PROCESS_MEMORY
    assert result.job_memory_bytes == 300 * limits.MB
    assert result.process_memory_bytes == 0


def test_both_limits_are_independent_and_can_be_combined() -> None:
    result = limits.job_limits(process_memory_limit_mb=100, aggregate_memory_limit_mb=300)
    assert result.flags & limits.JOB_OBJECT_LIMIT_PROCESS_MEMORY
    assert result.flags & limits.JOB_OBJECT_LIMIT_JOB_MEMORY
    assert (result.process_memory_bytes, result.job_memory_bytes) == (
        100 * limits.MB,
        300 * limits.MB,
    )


def test_no_limit_still_guarantees_cleanup_and_no_error_dialog() -> None:
    result = limits.job_limits()
    assert result.flags & limits.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    assert result.flags & limits.JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION
    assert not result.flags & (
        limits.JOB_OBJECT_LIMIT_PROCESS_MEMORY | limits.JOB_OBJECT_LIMIT_JOB_MEMORY
    )


def test_no_per_process_mechanism_claims_to_bound_the_process_tree() -> None:
    for name, mechanism in limits.MECHANISMS.items():
        if mechanism["scope"] == "per_process":
            assert mechanism["bounds_process_tree"] is False, name


def test_aggregate_and_sampled_mechanisms_are_the_ones_that_bound_the_tree() -> None:
    bounded = {n for n, m in limits.MECHANISMS.items() if m["bounds_process_tree"]}
    assert bounded == {"job_aggregate_memory", "rss_watchdog", "cgroup_v2_memory_max"}


def test_every_mechanism_documents_scope_measure_and_enforcement() -> None:
    for name, mechanism in limits.MECHANISMS.items():
        for key in ("platform", "scope", "measures", "enforcement", "bounds_process_tree"):
            assert key in mechanism, f"{name}: « {key} » manquant"
