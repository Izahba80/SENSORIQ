# Reproduire les résultats Linux

## Environnement de référence

Voir `environment.txt` : Linux x86_64, Python 3.12.3, uv 0.11.32, **1 cœur**, ~4 Go de RAM, SQLite 3.45.1. C'est un environnement modeste et virtualisé : ses **temps** ne représentent pas ta machine ; ses **constats pass/fail** sont ce qui est reproductible.

Base de la vérification : copie propre du dépôt T-001 (50 fichiers suivis), puis le zip décompressé dans `benchmarks/s2_executions/`, sans modifier `pyproject.toml` ni `uv.lock`. Les empreintes SHA-256 des fichiers de code vérifiés sont dans `code-sha256.txt`.

## Commandes et journaux correspondants

| Journal | Commande (depuis la racine du dépôt) |
|---|---|
| `pytest-collect.txt` | `uv run --with psutil pytest benchmarks/s2_executions/tests --collect-only -q` |
| `pytest-run.txt` | `uv run --with psutil pytest benchmarks/s2_executions/tests -v -rs --durations=5` |
| `ruff.txt` | `uv run ruff check benchmarks/s2_executions` puis `uv run ruff format --check benchmarks/s2_executions` |
| `mypy.txt` | `uv run --with psutil --with types-psutil mypy --explicit-package-bases benchmarks/s2_executions` |
| `s2-quick-linux-run{1,2,3}.json` | `uv run --with psutil python -m benchmarks.s2_executions --quick --out ...` (NumPy et DuckDB absents) |
| `s2-full-linux.json`, `s2-full-linux-run2.json` | `uv run --with psutil --with numpy --with duckdb python -m benchmarks.s2_executions --out ...` |
| `mutation-checks.txt` | 5 régressions volontaires (une ligne modifiée, tests visés lancés, fichier restauré) |
| `zero-modification-check.txt` | `git status --short` et `git diff --stat` après installation |
| `repeatability.txt` | comparaison des statuts entre runs |

Les fichiers `*.console.txt` sont les sorties de terminal des runs.

## Ce qui est reproductible, et ce qui varie

- **Reproductible** : le nombre de tests (45 collectés ; 43 réussis, 2 ignorés), tous les statuts pass/fail (identiques sur 3 runs rapides et 2 runs complets), les messages d'échec sous mutation.
- **Variable** : tout ce qui est temps ou mémoire mesurés (jobs/s, p95, dépassements du garde-fou, latences de démarrage), qui dépend de la machine et de sa charge.
