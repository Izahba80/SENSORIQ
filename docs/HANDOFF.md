# Note de passation

À lire au début de chaque séance, à réécrire à la fin.

## État

- **Fait** : T-001 à T-007 implémentées ; ADR-004, ADR-005, ADR-006 et ADR-009 acceptées.
- **Validé localement sous Windows** : `uv sync --locked`, format Ruff, Ruff, mypy strict,
  import-linter ; 43 tests réussis et 1 test PostgreSQL ignoré faute d'URL locale. Le smoke test
  de la CLI S1 a également produit et validé son rapport JSON. Interface : `npm ci`, lint, build et
  `npm audit` réussis ; roue Python vérifiée avec le bundle inclus.
- **Validé en CI** : T-006, run 13, et T-007, run 14, verts sur Windows, Ubuntu et PostgreSQL.
- **Publication** : T-007 est sur `main`, commit `831f44e`.
- **Prochaine tâche** : T-008, spike S2 (file d'exécutions, annulation, orphelins et limites mémoire
  Windows/Linux, ADR-007).
- **Décisions/pièges** : React + TypeScript + Vite confirmé par le propriétaire ; Vite 7.3.7 est
  verrouillé pour respecter la politique de licences et l'audit sécurité. Parquet + DuckDB sont
  retenus pour les tables ; les temps S1 sont propres au poste mesuré et ne sont pas des garanties.
  Le bundle compilé est dans `src/sensoriq/_web/` (ignoré par Git, inclus dans la roue). Dans
  PowerShell, utiliser `npm.cmd`. Aucun serveur utilisateur n'a été arrêté.
- **Commandes** : `uv sync --locked` · `uv run ruff format --check` · `uv run ruff check`
  · `uv run mypy` · `uv run lint-imports` · `uv run pytest` · `cd web; npm ci; npm run lint;
  npm run build; npm audit`.
