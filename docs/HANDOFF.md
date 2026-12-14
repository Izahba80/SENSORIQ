# Note de passation

À lire au début de chaque séance et à actualiser après chaque lot de correction.

## État du dépôt

- **Branche de travail** : `spike/t-008-s2-v2-review`.
- **Dernier commit de référence avant ce lot documentaire** : `f6d95b562aec18e07c242aca06bd05d476a6964a`.
- **CI vérifiée sur ce commit** : workflow CI `49381837253` et diagnostic Linux systemd `49381837577`, tous deux réussis.
- **Validation locale Linux rapportée** : probe systemd lifecycle `AVAILABLE`; Ruff format/check réussis; tests ciblés 27 passés; suite pytest 42 passés et 3 ignorés (bundle web absent et PostgreSQL local non configuré).
- **Attention** : ces résultats ne valent que pour le commit ci-dessus. Toute modification ultérieure doit être retestée et sa CI vérifiée.
- **Branche principale** : ne pas modifier ni fusionner avant clôture de l'audit et validation explicite.

## T-008 S2 — état réel

Le spike S2 est largement implémenté et testé : file persistante, workers séparés, confinement POSIX/Windows, annulation, surveillance, gouverneur mémoire, stockage des résultats et tests de processus. Le travail restant porte notamment sur la robustesse de l'intégration et la preuve de cycle de vie systemd sur Linux.

### Constats techniques à résoudre / qualifier

1. `Supervisor.spawn()` lance directement `benchmarks.s2_executions.worker`; le bootstrap systemd n'est pas intégré au chemin de démarrage du superviseur.
2. `WorkerHandle.popen` représente actuellement le processus lancé et son PID sert à l'identité, l'attente, la surveillance et la mesure RSS. Une future couche launcher/systemd impose de distinguer le PID du launcher du PID réel du worker.
3. Le watchdog RSS utilise `tree_rss_mb(handle.popen.pid)`, qui parcourt l'arbre psutil. Il ne constitue pas une mesure fiable d'un cgroup systemd et ne voit pas nécessairement les descendants qui se détachent.
4. Le probe systemd valide le cycle de vie scope/parent-death/descendant détaché/`MemoryMax`, mais son worker de test est lancé directement dans le scope : il ne démontre pas encore la chaîne complète `Supervisor → launcher → systemd scope → systemd_scope_bootstrap → worker`.
5. Le chemin Windows Job Object doit rester inchangé et faire l'objet de tests de non-régression si l'architecture POSIX évolue.

## Documents de suivi

- `docs/QUALITY_REVIEW.md` : registre central des constats, risques, preuves, corrections et statuts.
- `docs/HANDOFF.md` : état opérationnel à reprendre à chaque séance.
- `docs/tasks/T-008.md` : spécification de référence du spike.
- `CHANGELOG-T008.md` : historique des changements du spike.

## Prochaine séquence

1. Terminer l'inspection des contrats `WorkerHandle`, `Supervisor.kill/wait_all/close`, surveillance RSS et scénarios.
2. Établir les tests d'intégration avant de modifier l'architecture systemd.
3. Définir explicitement les identités launcher/worker/scope, le handshake de readiness, le nettoyage en cas d'échec et la mesure mémoire par cgroup.
4. Implémenter en petits lots, mettre à jour `QUALITY_REVIEW.md` et ce fichier à chaque lot.
5. Exécuter les tests ciblés, la suite complète et CI Windows/Ubuntu/PostgreSQL.
6. Revoir le diff complet et seulement ensuite préparer la fusion vers `main`.

## Commandes de contrôle

```bash
uv run ruff format --check benchmarks/s2_executions
uv run ruff check benchmarks/s2_executions
uv run mypy
uv run lint-imports
uv run pytest
just check
```

Pour PostgreSQL local, configurer `SENSORIQ_TEST_POSTGRES_URL` avant de conclure sur les tests qui en dépendent.
