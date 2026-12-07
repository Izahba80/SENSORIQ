set windows-shell := ["powershell.exe", "-NoLogo", "-Command"]

# Liste des commandes
default:
    @just --list

# Vérification complète et rapide : à lancer avant et après chaque tâche
check: fmt-check lint types arch test

# Formate le code
fmt:
    uv run ruff format

# Vérifie le format sans modifier
fmt-check:
    uv run ruff format --check

# Analyse statique (ruff)
lint:
    uv run ruff check

# Vérification des types (mypy strict)
types:
    uv run mypy

# Contrats d'architecture (import-linter, ADR-001)
arch:
    uv run lint-imports

# Tests
test:
    uv run pytest
