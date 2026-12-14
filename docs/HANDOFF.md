# Note de passation — T-008 S2

## État confirmé
- Branche : spike/t-008-s2-v2-review.
- HEAD de référence : 44328f983ce10ee1b6b4f3f10d9941ff9ddaef20.
- CI run 49395613205 : 4/4 jobs principaux réussis (Windows, Ubuntu, PostgreSQL, diagnostic Linux systemd).
- Diagnostic strict séparé run 49395613231 : réussi.
- Validation locale Windows sur 44328f9 : 20/20 tests READINESS; `just check` réussi; suite pytest 42 passés, 3 ignorés.
- Validation locale Ubuntu sur 44328f9 : 20/20 tests READINESS; Ruff format (120 fichiers), Ruff check, mypy (39 fichiers), import-linter (4 contrats) réussis; pytest 42 passés, 3 ignorés.
- Sur Ubuntu, `just` n'est pas installé. Les cinq commandes correspondant exactement aux dépendances de la recette `check` du `justfile` ont été lancées manuellement et ont réussi.
- Les trois tests ignorés localement concernent le bundle web absent (1) et la variable `SENSORIQ_TEST_POSTGRES_URL` absente (2). Le job PostgreSQL CI dédié est vert.
- READINESS-05 est validé localement sur les deux systèmes.
- Aucun raccordement à Supervisor.spawn(); aucune socket créée.
- Ne pas fusionner vers main avant clôture des gates et accord explicite.

## READINESS-05
Module `benchmarks/s2_executions/readiness.py` et tests `benchmarks/s2_executions/tests/test_readiness.py`.
Le codec vérifie schéma exact, version, limites de taille, champs, PID, scope, instance et jeton. Il ne prouve pas l'identité du pair, l'existence du PID, l'appartenance cgroup ou la readiness réelle.

## Risques toujours ouverts
1. Séparer PID launcher, PID worker et unité scope.
2. Prouver la chaîne complète superviseur → launcher → scope → bootstrap → worker.
3. Prouver le nettoyage à la mort du superviseur et du launcher (gates bloquants C9/C10).
4. Vérifier cgroup et MemoryMax; watchdog basé sur memory.current.
5. Conserver intégralement le chemin Windows Job Object.

## Prochaine étape : READINESS-06
Étudier le contrat socket Unix, puis créer un transport isolé : répertoire 0700, socket 0600, jeton aléatoire par tentative et usage unique, credentials du pair, validation PID/scope, limite 4 Kio, timeout monotone et nettoyage garanti.
Ordre : tests unitaires déterministes, tests du transport, contrôleur simulé, puis tests réels Linux/systemd. Ne pas raccorder à Supervisor.spawn() tant que les contrôles d'identité, d'ownership et de nettoyage ne sont pas prouvés.
Les tests réels C9/C10 doivent démontrer la disparition du scope et de tous les descendants après mort du superviseur et du launcher. Un PDEATHSIG seul ne constitue pas une preuve. Windows Job Object reste inchangé.
