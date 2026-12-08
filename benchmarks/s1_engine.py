from __future__ import annotations

import hashlib
import os
import platform
import shutil
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TypedDict, TypeVar

import duckdb
import psutil

T = TypeVar("T")

ROW_COUNTS = (1_000_000, 10_000_000)
COLUMN_COUNTS = (5, 10, 20, 100)
MATRIX_COLUMN_COUNTS = (5, 20, 100)
MISSING_PERCENTAGES = (0, 5, 30)
MINIMUM_FREE_BYTES = 5 * 1024**3
ROW_GROUP_SIZE = 100_000


@dataclass(frozen=True)
class Case:
    rows: int
    columns: int
    missing_percent: int
    seed: int


class SchemaColumn(TypedDict):
    physical_id: str
    data_type: str


class ValidationReport(TypedDict):
    row_count: int
    measurement_columns: int
    null_count_per_measurement_column: int
    missing_percent: int
    physical_column_ids: list[str]


class RepeatReport(TypedDict):
    csv_scan_seconds: float
    csv_scan_peak_rss_bytes: int
    parquet_write_seconds: float
    parquet_write_peak_rss_bytes: int
    summarize_seconds: float
    summarize_peak_rss_bytes: int
    time_aggregation_seconds: float
    time_aggregation_peak_rss_bytes: int
    parquet_size_bytes: int
    parquet_sha256: str
    schema: list[SchemaColumn]
    metadata_rename_preserves_parquet_sha256: bool
    validation: ValidationReport
    performance_targets: dict[str, bool] | None
    repeat: int


class CaseReport(TypedDict):
    rows: int
    columns: int
    missing_percent: int
    seed: int
    source_csv_size_bytes: int
    generation_seconds: float
    generation_peak_rss_bytes: int
    repetitions: list[RepeatReport]


class PeakRss:
    def __init__(self) -> None:
        self._process = psutil.Process()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._sample_until_stopped, daemon=True)
        self.peak_bytes = self._process.memory_info().rss

    def __enter__(self) -> PeakRss:
        self._thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._stop.set()
        self._thread.join()
        self._sample()

    def _sample_until_stopped(self) -> None:
        while not self._stop.wait(0.02):
            self._sample()

    def _sample(self) -> None:
        self.peak_bytes = max(self.peak_bytes, self._process.memory_info().rss)


def _measure[T](operation: Callable[[], T]) -> tuple[T, float, int]:
    monitor = PeakRss()
    with monitor:
        started = time.perf_counter()
        result = operation()
        elapsed = time.perf_counter() - started
    return result, elapsed, monitor.peak_bytes


def _sql_literal(value: str | Path) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def _column_types(columns: int) -> dict[str, str]:
    types = {"c001": "BIGINT", "c002": "TIMESTAMP"}
    type_cycle = ("DOUBLE", "VARCHAR", "BOOLEAN", "DATE")
    for index in range(3, columns + 1):
        types[f"c{index:03d}"] = type_cycle[(index - 3) % len(type_cycle)]
    return types


def _column_expressions(case: Case) -> list[str]:
    row_id = "row_id"
    expressions = [
        f"CAST({row_id} AS BIGINT) AS c001",
        f"(TIMESTAMP '2020-01-01 00:00:00' + {row_id} * INTERVAL '1 second') AS c002",
    ]
    for index, (column, data_type) in enumerate(_column_types(case.columns).items(), start=1):
        if column in {"c001", "c002"}:
            continue
        missing = f"(({row_id} + {case.seed} + {index}) % 100) < {case.missing_percent}"
        if data_type == "DOUBLE":
            value = f"CAST((({row_id} * {index * 17} + {case.seed}) % 1000000) AS DOUBLE) / 100.0"
        elif data_type == "VARCHAR":
            value = f"concat('v', CAST(({row_id} + {case.seed} + {index}) % 1000 AS VARCHAR))"
        elif data_type == "BOOLEAN":
            value = f"(({row_id} + {case.seed} + {index}) % 2) = 0"
        else:
            value = (
                f"DATE '2000-01-01' + CAST(({row_id} + {case.seed} + {index}) % 10000 AS INTEGER)"
            )
        expressions.append(f"CASE WHEN {missing} THEN NULL ELSE {value} END AS {column}")
    return expressions


def _connection_config(scratch: Path, memory_limit_mib: int, threads: int) -> dict[str, str]:
    return {
        "autoinstall_known_extensions": "false",
        "autoload_known_extensions": "false",
        "memory_limit": f"{memory_limit_mib}MiB",
        "temp_directory": str(scratch),
        "threads": str(threads),
    }


def _new_connection(
    scratch: Path, memory_limit_mib: int, threads: int
) -> duckdb.DuckDBPyConnection:
    return duckdb.connect(
        database=":memory:",
        config=_connection_config(scratch, memory_limit_mib, threads),
    )


def _write_source_csv(connection: duckdb.DuckDBPyConnection, case: Case, path: Path) -> None:
    select_columns = ", ".join(_column_expressions(case))
    # SQL fragments use validated dimensions and generated IDs; file paths bind separately.
    query = (
        f"COPY (SELECT {select_columns} FROM range(0, {case.rows}) AS source(row_id)) "  # noqa: S608
        "TO ? (FORMAT CSV, HEADER TRUE, DELIMITER ',')"
    )
    connection.execute(query, [str(path)])


def _read_csv_sql(column_types: dict[str, str]) -> str:
    columns = ", ".join(
        f"{_sql_literal(name)}: {_sql_literal(kind)}" for name, kind in column_types.items()
    )
    return f"read_csv(?, header = true, columns = {{{columns}}})"


def _parquet_schema(connection: duckdb.DuckDBPyConnection, path: Path) -> list[SchemaColumn]:
    rows = connection.execute("DESCRIBE SELECT * FROM read_parquet(?)", [str(path)]).fetchall()
    return [{"physical_id": str(row[0]), "data_type": str(row[1])} for row in rows]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _verify_data(
    connection: duckdb.DuckDBPyConnection,
    case: Case,
    path: Path,
    column_types: dict[str, str],
) -> ValidationReport:
    row_count = int(
        connection.execute("SELECT count(*) FROM read_parquet(?)", [str(path)]).fetchone()[0]
    )
    measurements = [column for column in column_types if column not in {"c001", "c002"}]
    null_expressions = ", ".join(
        f"count(*) FILTER (WHERE {column} IS NULL)" for column in measurements
    )
    null_counts = connection.execute(
        f"SELECT {null_expressions} FROM read_parquet(?)",  # noqa: S608
        [str(path)],
    ).fetchone()
    expected_nulls = case.rows * case.missing_percent // 100
    valid = row_count == case.rows and all(int(value) == expected_nulls for value in null_counts)
    if not valid:
        raise RuntimeError(
            f"Validation des données échouée : {row_count} lignes, "
            f"{expected_nulls} valeurs manquantes attendues par mesure."
        )
    return {
        "row_count": row_count,
        "measurement_columns": len(measurements),
        "null_count_per_measurement_column": expected_nulls,
        "missing_percent": case.missing_percent,
        "physical_column_ids": list(column_types),
    }


def _run_repeat(
    connection: duckdb.DuckDBPyConnection,
    case: Case,
    csv_path: Path,
    parquet_path: Path,
    column_types: dict[str, str],
) -> RepeatReport:
    csv_relation = _read_csv_sql(column_types)
    csv_parameters = [str(csv_path)]
    row_count, csv_scan_seconds, csv_scan_peak = _measure(
        lambda: int(
            connection.execute(
                f"SELECT count(*) FROM {csv_relation}",  # noqa: S608
                csv_parameters,
            ).fetchone()[0]
        )
    )
    if row_count != case.rows:
        raise RuntimeError(f"Lecture CSV incomplète : {row_count} lignes au lieu de {case.rows}.")

    copy_query = (
        f"COPY (SELECT * FROM {csv_relation}) TO ? "  # noqa: S608
        f"(FORMAT PARQUET, COMPRESSION ZSTD, ROW_GROUP_SIZE {ROW_GROUP_SIZE})"
    )
    _, parquet_write_seconds, parquet_write_peak = _measure(
        lambda: connection.execute(copy_query, [*csv_parameters, str(parquet_path)])
    )

    summary, summarize_seconds, summarize_peak = _measure(
        lambda: connection.execute(
            "SUMMARIZE SELECT * FROM read_parquet(?)", [str(parquet_path)]
        ).fetchall()
    )
    if len(summary) != case.columns:
        raise RuntimeError(
            f"SUMMARIZE a retourné {len(summary)} colonnes au lieu de {case.columns}."
        )

    aggregation, aggregation_seconds, aggregation_peak = _measure(
        lambda: connection.execute(
            "SELECT time_bucket(INTERVAL '1 hour', c002) AS bucket, avg(c003) "
            "FROM read_parquet(?) GROUP BY bucket ORDER BY bucket",
            [str(parquet_path)],
        ).fetchall()
    )
    if not aggregation:
        raise RuntimeError("L'agrégation temporelle n'a retourné aucun résultat.")

    validation = _verify_data(connection, case, parquet_path, column_types)
    digest_before = _sha256(parquet_path)
    metadata = {column: {"display_name": column} for column in column_types}
    if "c003" in metadata:
        metadata["c003"]["display_name"] = "Nom affiché modifié"
    digest_after = _sha256(parquet_path)
    if digest_before != digest_after:
        raise RuntimeError("Le changement de métadonnée a modifié l'empreinte Parquet.")
    schema = _parquet_schema(connection, parquet_path)
    expected_schema = [
        {"physical_id": column, "data_type": data_type}
        for column, data_type in column_types.items()
    ]
    if schema != expected_schema:
        raise RuntimeError(
            "Le schéma Parquet relu ne correspond pas au schéma synthétique attendu."
        )
    performance_targets = None
    if case.rows == 10_000_000 and case.columns == 10 and case.missing_percent == 0:
        performance_targets = {
            "csv_to_parquet_under_180_seconds": parquet_write_seconds < 180,
            "summarize_under_30_seconds": summarize_seconds < 30,
            "import_peak_rss_under_1_5_gib": parquet_write_peak < 1.5 * 1024**3,
        }

    return {
        "csv_scan_seconds": csv_scan_seconds,
        "csv_scan_peak_rss_bytes": csv_scan_peak,
        "parquet_write_seconds": parquet_write_seconds,
        "parquet_write_peak_rss_bytes": parquet_write_peak,
        "summarize_seconds": summarize_seconds,
        "summarize_peak_rss_bytes": summarize_peak,
        "time_aggregation_seconds": aggregation_seconds,
        "time_aggregation_peak_rss_bytes": aggregation_peak,
        "parquet_size_bytes": parquet_path.stat().st_size,
        "parquet_sha256": digest_before,
        "schema": schema,
        "metadata_rename_preserves_parquet_sha256": digest_before == digest_after,
        "validation": validation,
        "performance_targets": performance_targets,
    }


def _profile(threads: int, memory_limit_mib: int) -> dict[str, object]:
    memory = psutil.virtual_memory()
    return {
        "os": platform.platform(),
        "python": platform.python_version(),
        "duckdb": duckdb.__version__,
        "psutil": psutil.__version__,
        "processor": platform.processor(),
        "physical_cpu_count": psutil.cpu_count(logical=False),
        "logical_cpu_count": os.cpu_count(),
        "total_ram_bytes": memory.total,
        "available_ram_at_start_bytes": memory.available,
        "duckdb_threads": threads,
        "duckdb_memory_limit_mib": memory_limit_mib,
        "rss_measurement": "psutil RSS du processus principal, échantillonné toutes les 20 ms",
    }


def _run_case(
    case: Case,
    workspace: Path,
    repeats: int,
    threads: int,
    memory_limit_mib: int,
) -> CaseReport:
    free_bytes = shutil.disk_usage(workspace).free
    if free_bytes < MINIMUM_FREE_BYTES:
        raise RuntimeError(
            f"Espace libre insuffisant dans {workspace}: {free_bytes} octets; "
            f"seuil de sécurité {MINIMUM_FREE_BYTES} octets."
        )

    with tempfile.TemporaryDirectory(prefix="sensoriq-s1-", dir=workspace) as temp_dir:
        scratch = Path(temp_dir)
        csv_path = scratch / "source.csv"
        connection = _new_connection(scratch, memory_limit_mib, threads)
        try:
            _, generation_seconds, generation_peak = _measure(
                lambda: _write_source_csv(connection, case, csv_path)
            )
            source_csv_size = csv_path.stat().st_size
            column_types = _column_types(case.columns)
            results: list[RepeatReport] = []
            for repeat in range(1, repeats + 1):
                parquet_path = scratch / f"result-{repeat}.parquet"
                result = _run_repeat(connection, case, csv_path, parquet_path, column_types)
                result["repeat"] = repeat
                results.append(result)
                parquet_path.unlink()
                if shutil.disk_usage(workspace).free < MINIMUM_FREE_BYTES:
                    raise RuntimeError(
                        "Le seuil d'espace disque libre a été franchi pendant le benchmark."
                    )
        finally:
            connection.close()

    return {
        "rows": case.rows,
        "columns": case.columns,
        "missing_percent": case.missing_percent,
        "seed": case.seed,
        "source_csv_size_bytes": source_csv_size,
        "generation_seconds": generation_seconds,
        "generation_peak_rss_bytes": generation_peak,
        "repetitions": results,
    }
