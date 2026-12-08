from __future__ import annotations

import argparse
import json
import os
import shutil
import tempfile
from collections.abc import Sequence
from pathlib import Path

import psutil

from .s1_engine import (
    COLUMN_COUNTS,
    MATRIX_COLUMN_COUNTS,
    MINIMUM_FREE_BYTES,
    MISSING_PERCENTAGES,
    ROW_COUNTS,
    Case,
    _profile,
    _run_case,
)


def _write_report(path: Path, report: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=".s1-report-",
            suffix=".tmp",
            delete=False,
        ) as target:
            temporary_path = Path(target.name)
            json.dump(report, target, indent=2, ensure_ascii=False)
            target.write("\n")
        os.replace(temporary_path, path)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


def _matrix(seed: int) -> list[Case]:
    cases = [
        Case(rows, columns, missing_percent, seed)
        for rows in ROW_COUNTS
        for columns in MATRIX_COLUMN_COUNTS
        for missing_percent in MISSING_PERCENTAGES
    ]
    cases.append(Case(10_000_000, 10, 0, seed))
    return cases


def _parse_args(arguments: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Spike S1 : benchmark Parquet et DuckDB.")
    parser.add_argument(
        "--workspace", type=Path, required=True, help="Dossier temporaire hors dépôt."
    )
    parser.add_argument(
        "--report", type=Path, help="Fichier JSON de rapport situé dans --workspace."
    )
    parser.add_argument(
        "--matrix",
        action="store_true",
        help="Exécute les 18 combinaisons S1 et le cas objectif de 10 M x 10.",
    )
    parser.add_argument("--rows", type=int, default=1_000_000)
    parser.add_argument("--columns", type=int, choices=COLUMN_COUNTS, default=5)
    parser.add_argument("--missing-percent", type=int, choices=MISSING_PERCENTAGES, default=0)
    parser.add_argument("--seed", type=int, default=20261208)
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--threads", type=int, default=max(1, min(4, os.cpu_count() or 1)))
    parser.add_argument("--memory-limit-mib", type=int)
    parsed = parser.parse_args(arguments)

    if parsed.rows < 100 or parsed.rows > 10_000_000 or parsed.rows % 100:
        parser.error("--rows doit être un multiple de 100 entre 100 et 10 000 000.")
    if parsed.repeats < 1:
        parser.error("--repeats doit être supérieur ou égal à 1.")
    if parsed.threads < 1:
        parser.error("--threads doit être supérieur ou égal à 1.")
    if parsed.memory_limit_mib is not None and parsed.memory_limit_mib < 128:
        parser.error("--memory-limit-mib doit être supérieur ou égal à 128.")
    if parsed.matrix and (
        parsed.rows != 1_000_000 or parsed.columns != 5 or parsed.missing_percent != 0
    ):
        parser.error(
            "--matrix ne peut pas être combiné avec --rows, --columns ou --missing-percent."
        )
    return parsed


def main(arguments: Sequence[str] | None = None) -> int:
    args = _parse_args(arguments)
    workspace = args.workspace.expanduser().resolve()
    if not workspace.is_dir():
        raise NotADirectoryError(f"Le dossier temporaire n'existe pas : {workspace}")

    free_bytes = shutil.disk_usage(workspace).free
    required_initial_free = 20 * 1024**3 if args.matrix else MINIMUM_FREE_BYTES
    if free_bytes < required_initial_free:
        raise RuntimeError(
            f"Espace libre insuffisant dans {workspace}: {free_bytes} octets; "
            f"{required_initial_free} octets requis."
        )

    memory_limit = (
        args.memory_limit_mib
        if args.memory_limit_mib is not None
        else max(128, int(psutil.virtual_memory().available * 0.6 / (1024**2)))
    )
    cases = (
        _matrix(args.seed)
        if args.matrix
        else [Case(args.rows, args.columns, args.missing_percent, args.seed)]
    )
    report_path = args.report or workspace / "s1-report.json"
    if not report_path.is_absolute():
        report_path = workspace / report_path
    report_path = report_path.resolve()
    if not report_path.is_relative_to(workspace):
        raise ValueError("Le rapport doit être écrit dans le dossier --workspace.")
    if report_path.exists():
        raise FileExistsError(f"Le rapport existe déjà : {report_path}")

    report: dict[str, object] = {
        "benchmark": "SensorIQ T-007 S1",
        "profile": _profile(args.threads, memory_limit),
        "seed": args.seed,
        "repeats": args.repeats,
        "cases": [],
    }
    results = report["cases"]
    if not isinstance(results, list):
        raise RuntimeError("Structure de rapport inattendue.")
    for index, case in enumerate(cases, start=1):
        print(
            f"Cas {index}/{len(cases)}: {case.rows} lignes, {case.columns} colonnes, "
            f"{case.missing_percent}% manquants",
            flush=True,
        )
        results.append(_run_case(case, workspace, args.repeats, args.threads, memory_limit))
        _write_report(report_path, report)

    print(f"Rapport écrit : {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
