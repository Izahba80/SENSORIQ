# Note de passation

À lire au début de chaque séance et à actualiser après chaque lot de correction.

## État du dépôt

- **Branche de travail** : `spike/t-008-s2-v2-review`.
- **Dernier commit documentaire de référence** : `d3704969440ec6b08591cd4ee6530e2cc945a8a1`; le lot d'audit AUD-02 ajoute uniquement des constats et tests à planifier.
- **CI vérifiée sur d370496** : run `49389921237`, succès Windows, Ubuntu, PostgreSQL et diagnostic Linux systemd.
- **Validation locale Linux rapportée sur f6d95b5** : probe systemd lifecycle `AVAILABLE`; Ruff format/check réussis; tests ciblés 27 passés; suite pytest 42 passés et 3 ignorés (bundle web absent et PostgreSQL local non configuré).
- **Attention** : ces résultats ne valent que pour les commits indiqués. Toute modification ultérieure doit être retestée et sa CI vérifiée.
- **Branche principale** : ne pas modifier ni fusionner avant clôture de l'audit et validation explicite.

## T-008 S2 — état réel

Le spike S2 est largement implémenté et testé : file persistante, workers séparés, confinement POSIX/Windows, annulation, surveillance, gouverneur mémoire, stockage des résultats et tests de processus. L'intégration réelle du bootstrap systemd dans le superviseur reste à concevoir et à prouver.

## Constats techniques ouverts

1. `Supervisor.spawn()` démarre directement le worker; le bootstrap systemd n'est pas intégré.
2. `WorkerHandle` conserve un seul `Popen`. Plusieurs scénarios lisent directement `handle.popen.poll()`, `wait()` et `returncode`; la compatibilité doit être traitée.
3. `confine.launch_confined()` attache et vérifie `popen.pid`. Le chemin systemd doit prouver l'appartenance du worker réel, pas seulement celle d'un éventuel launcher.
4. Le watchdog utilise `tree_rss_mb(popen.pid)`; il ne mesure pas la mémoire totale du cgroup et peut manquer des descendants détachés.
5. Le probe systemd valide le cycle de vie scope/parent-death/descendant détaché/`MemoryMax`, mais ne teste pas la chaîne réelle superviseur → launcher → bootstrap → worker.
6. Le contrat de `die_with_parent` et la propriété du scope doivent être précisés pour éviter les orphelins.

## Documents de suivi

- `docs/QUALITY_REVIEW.md` : registre central des constats, risques, preuves, corrections et statuts.
- `docs/HANDOFF.md` : état opérationnel à reprendre à chaque séance.
- `docs/tasks/T-008.md` : spécification de référence du spike.
- `CHANGELOG-T008.md` : historique des changements du spike.

## Prochaine séquence

1. Écrire le contrat de cycle de vie : propriétaire du scope, identités launcher/worker/scope, handshake de readiness, timeout et nettoyage sur tous les échecs.
2. Définir une interface de confinement systemd distincte de `launch_confined` si nécessaire; ne pas affaiblir le protocole Windows Job Object.
3. Ajouter les tests d'intégration réels et tests de non-régression avant de changer `Supervisor`.
4. Inventorier et migrer les consommateurs directs de `handle.popen`.
5. Implémenter en petits lots, mettre à jour `QUALITY_REVIEW.md` et ce fichier à chaque lot.
6. Exécuter les tests ciblés, la suite complète et CI Windows/Ubuntu/PostgreSQL.
7. Revoir le diff complet et seulement ensuite préparer la fusion vers `main`.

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
