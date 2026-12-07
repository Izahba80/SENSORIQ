# Note de passation

À lire au début de chaque séance, à réécrire à la fin.

## État

- **Fait** : T-001 à T-004 terminées ; T-004 poussée sur `main` (`c07d832`). ADR-004 acceptée.
- **Validé** : CI verte sur Windows, Ubuntu et PostgreSQL (run 8) ; localement 35 tests réussis, 1 test PostgreSQL ignoré sans URL, Ruff, mypy strict, import-linter et verrou de dépendances réussis.
- **Prochaine tâche** : cadrer T-005, authentification locale et jeton de lancement, en cohérence avec l'architecture v2.0 et l'ADR-011 proposée.
- **Décisions/pièges** : routes espaces fermées par défaut (401) jusqu'à l'authentification T-005 ; `serve` écoute uniquement sur `127.0.0.1` ; configuration utilisateur via platformdirs ; `just` absent ici, utiliser les commandes `uv run`.
- **Commandes** : `uv sync` · `uv run ruff format --check` · `uv run ruff check` · `uv run mypy` · `uv run lint-imports` · `uv run pytest`.
