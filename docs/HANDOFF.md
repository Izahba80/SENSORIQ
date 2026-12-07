# Note de passation

À lire au début de chaque séance, à réécrire à la fin.

## État

- **Fait** : T-001 à T-005 terminées ; T-005 poussée sur `main` (`f0c06a8`). ADR-004 acceptée.
- **Validé** : CI verte sur Windows, Ubuntu et PostgreSQL (run 10) ; localement 37 tests réussis, 1 test PostgreSQL ignoré sans URL, Ruff, mypy strict, import-linter et verrou de dépendances réussis.
- **Prochaine tâche** : cadrer T-006, squelette SPA et branchement du cookie navigateur ; trancher ADR-009 avant l'implémentation.
- **Décisions/pièges** : bootstrap du cookie navigateur reporté à T-006 ; l'API reste liée à `127.0.0.1` ; aucun secret dans les journaux ; configuration utilisateur via platformdirs ; `just` absent ici, utiliser les commandes `uv run`.
- **Commandes** : `uv sync` · `uv run ruff format --check` · `uv run ruff check` · `uv run mypy` · `uv run lint-imports` · `uv run pytest`.
