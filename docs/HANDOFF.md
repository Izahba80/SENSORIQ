# Note de passation

À lire au début de chaque séance, à réécrire à la fin.

## État

- **Fait** : T-001 à T-006 implémentées ; T-005 avait été poussée sur `main` (`f0c06a8`).
  ADR-004 et ADR-009 acceptées.
- **Validé localement sous Windows** : `uv sync --locked`, format Ruff, Ruff, mypy strict,
  import-linter ; 40 tests réussis et 1 test PostgreSQL ignoré faute d'URL locale. Interface :
  `npm ci`, lint, build et `npm audit` réussis ; roue Python vérifiée avec le bundle inclus.
- **À confirmer** : CI GitHub Windows/Linux/PostgreSQL après le push T-006 ; le dépôt local est
  relié à `origin/main`.
- **Prochaine étape** : publier les changements T-006 et vérifier la CI ; ensuite démarrer T-007,
  spike S1 (Parquet + DuckDB, benchmark 1 M et 10 M, ADR-005 et ADR-006).
- **Décisions/pièges** : React + TypeScript + Vite confirmé par le propriétaire ; Vite 7.3.7 est
  verrouillé pour respecter la politique de licences et l'audit sécurité. Le bundle compilé est
  dans `src/sensoriq/_web/` (ignoré par Git, inclus dans la roue). Dans PowerShell, utiliser
  `npm.cmd`. Le port local 8000 était occupé pendant la séance ; aucun serveur utilisateur n'a
  été arrêté.
- **Commandes** : `uv sync --locked` · `uv run ruff format --check` · `uv run ruff check`
  · `uv run mypy` · `uv run lint-imports` · `uv run pytest` · `cd web; npm ci; npm run lint;
  npm run build; npm audit`.
