# Note de passation

À lire au début de chaque séance, à réécrire à la fin.

## État

- **Fait** : T-001 à T-003 terminées ; T-003 est poussée sur `main` (`dd45922`), ADR-004 acceptée.
- **Validé** : CI verte sur Ubuntu, Windows et PostgreSQL ; localement 29 tests réussis, PostgreSQL ignoré sans URL locale.
- **Prochaine tâche** : cadrer T-004, API minimale (`/health`, `/workspaces`, RFC 9457, OpenAPI), selon l'architecture v2.0.
- **Décisions/pièges** : configuration utilisateur via platformdirs ; `serve` à T-004 ; architecture dans `docs/architecture/` ; `just` absent ici, utiliser les commandes `uv run`.
- **Commandes** : `uv sync` · `uv run ruff format --check` · `uv run ruff check` · `uv run mypy` · `uv run lint-imports` · `uv run pytest`.
