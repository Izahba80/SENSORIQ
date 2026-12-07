# Note de passation

À lire au début de chaque séance, à réécrire à la fin.

## État

- **Fait** : T-001 à T-004 terminées ; T-004 poussée sur `main` (`c07d832`). ADR-004 acceptée.
- **En cours** : T-005, sécurité locale (jeton par lancement, propriétaire local persistant, contrôles Host/Origin et en-têtes). Le bootstrap du cookie navigateur est reporté à T-006.
- **Validé localement** : T-005, 37 tests réussis et 1 test PostgreSQL ignoré sans URL ; Ruff, mypy strict, import-linter et verrou de dépendances réussis. CI T-005 à vérifier.
- **Prochaine tâche** : terminer la vérification CI de T-005, puis préparer T-006, squelette SPA et branchement du cookie navigateur.
- **Décisions/pièges** : l'API reste liée à `127.0.0.1` ; pas de secret dans les journaux ; configuration utilisateur via platformdirs ; `just` absent ici, utiliser les commandes `uv run`.
- **Commandes** : `uv sync` · `uv run ruff format --check` · `uv run ruff check` · `uv run mypy` · `uv run lint-imports` · `uv run pytest`.
