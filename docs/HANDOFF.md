# Note de passation

À lire au début de chaque séance et à actualiser après chaque lot.

## État du dépôt

- Branche : `spike/t-008-s2-v2-review`.
- Dernier commit documentaire avant le lot DESIGN-03 : `ab6cffb5485edfd38dc0aeb50152e67a89edff19`.
- CI du commit précédent : run `49390527328`; au dernier contrôle, diagnostic Linux et PostgreSQL réussis, Ubuntu et Windows encore en cours. Recontrôler avant de poursuivre.
- Validation locale Linux rapportée sur `f6d95b5) : probe systemd lifecycle AVAILABLE; Ruff format/check réussis; tests ciblés 27 passés; suite pytest 42 passés et 3 ignorés (bundle web absent et PostgreSQL local non configuré).
- Ces résultats ne s'appliquent qu'aux commits indiqués. Ne pas annoncer une validation pour un commit plus récent sans preuve.
- Ne pas modifier ni fusionner `main` avant clôture de l'audit et validation explicite.

## État T-008 S2

Le spike est largement implémenté. L'intégration du bootstrap systemd dans `Supervisor.spawn()` reste à réaliser et à prouver par un test d'intégration réel.

## Contrats et risques ouverts

1. Distinguer launcher PID, worker PID et scope unit.
2. Ne pas traiter le PID de `Popen` du launcher comme PID du worker.
3. Le worker doit publier une readiness authentifiée par l'instance; le superviseur vérifie PID vivant et appartenance cgroup.
4. Le bootstrap vérifie l'appartenance exacte au scope et `MemoryMax` / `memory.max` avant `exec`.
5. Le nettoyage et l'annulation doivent arrêter le scope entier, y compris les descendants détachés.
6. Le watchdog systemd doit lire `memory.current`; la somme RSS psutil n'est pas équivalente.
7. La réaction au décès anormal du launcher et le comportement du client `systemd-run --scope` restent à prouver.
8. Le chemin Windows Job Object doit rester inchangé.

## Références documentaires

- `docs/QUALITY_REVIEW.md` : registre des constats et validations.
- `docs/adr/0010-systemd-worker-lifecycle.md` : proposition de protocole d'intégration.
- `docs/tasks/T-008.md` : spécification du spike.
- `CHANGELOG-T008.md` : historique des changements.

## Prochaine séquence

1. Vérifier la CI du commit `ab6cffb`.
2. Transformer les exigences de l'ADR-0010 en tests, en commençant par tests de protocole/launcher mockés puis test réel systemd sur Linux.
3. Résoudre et tester le transport readiness et les courses décès/timeout.
4. Implémenter le launcher/bootstrap dans un lot séparé.
5. Adapter `WorkerHandle`, arrêt, attente, watchdog et scénarios sans casser Windows.
6. Exécuter la suite complète et CI Linux/Windows/PostgreSQL.
7. Revoir le diff complet avant toute PR/fusion.

## Contrôles

```bash
uv run ruff format --check benchmarks/s2_executions
uv run ruff check benchmarks/s2_executions
uv run mypy
uv run lint-imports
uv run pytest
just check
```

Configurer `SENSORIQ_TEST_POSTGRES_URL` pour exécuter localement les tests PostgreSQL.
