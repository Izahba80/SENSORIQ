from __future__ import annotations

from pathlib import Path

from benchmarks.s1 import _matrix
from benchmarks.s1_engine import Case, _new_connection, _run_case, _write_source_csv


def test_matrix_covers_s1_dimensions_and_performance_target() -> None:
    cases = _matrix(seed=1234)

    assert len(cases) == 19
    assert {(case.rows, case.columns, case.missing_percent) for case in cases[:18]} == {
        (rows, columns, missing)
        for rows in (1_000_000, 10_000_000)
        for columns in (5, 20, 100)
        for missing in (0, 5, 30)
    }
    assert cases[-1] == Case(rows=10_000_000, columns=10, missing_percent=0, seed=1234)


def test_synthetic_csv_is_repeatable(tmp_path: Path) -> None:
    case = Case(rows=1_000, columns=5, missing_percent=30, seed=1234)
    connection = _new_connection(tmp_path, memory_limit_mib=256, threads=1)
    try:
        first = tmp_path / "first.csv"
        second = tmp_path / "second.csv"
        _write_source_csv(connection, case, first)
        _write_source_csv(connection, case, second)
    finally:
        connection.close()

    assert first.read_bytes() == second.read_bytes()


def test_small_case_round_trips_parquet_and_preserves_physical_schema(tmp_path: Path) -> None:
    result = _run_case(
        Case(rows=1_000, columns=5, missing_percent=30, seed=1234),
        workspace=tmp_path,
        repeats=1,
        threads=1,
        memory_limit_mib=256,
    )

    repetition = result["repetitions"][0]
    validation = repetition["validation"]
    assert result["source_csv_size_bytes"] > 0
    assert validation["row_count"] == 1_000
    assert validation["measurement_columns"] == 3
    assert validation["null_count_per_measurement_column"] == 300
    assert repetition["metadata_rename_preserves_parquet_sha256"] is True
    assert repetition["schema"] == [
        {"physical_id": "c001", "data_type": "BIGINT"},
        {"physical_id": "c002", "data_type": "TIMESTAMP"},
        {"physical_id": "c003", "data_type": "DOUBLE"},
        {"physical_id": "c004", "data_type": "VARCHAR"},
        {"physical_id": "c005", "data_type": "BOOLEAN"},
    ]
    assert list(tmp_path.iterdir()) == []
