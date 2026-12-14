# Note de passation — T-008 S2

## État
- Branche : spike/t-008-s2-v2-review.
- Dernier commit de référence avant READINESS-05 : 4b0d0c795be698203f303e33d2c5a2411339b991.
- CI précédente connue : run 49391083325, 4/4 jobs réussis sur d14c340.
- READINESS-05 ajoute un codec pur; sa CI doit encore être observée.
- Aucun raccordement à Supervisor.spawn(); aucune socket créée.
- Ne pas fusionner vers main avant la clôture des gates.

## READINESS-05
Revue statique : expression régulière de validation du suffixe `.scope` corrigée dans le commit de suivi.
Module benchmarks/s2_executions/readiness.py et tests/test_readiness.py.
Le codec vérifie schéma exact, version, limites de taille, champs, PID, scope, instance et jeton. Il ne prouve pas l'identité du pair, l'existence du PID, l'appartenance cgroup ou la readiness réelle.

## Risques toujours ouverts
1. Séparer PID launcher, PID worker et unité scope.
2. Prouver la chaîne complète superviseur → launcher → systemd scope → bootstrap → worker.
3. Prouver le nettoyage à la mort du superviseur et du launcher (gates bloquants).
4. Vérifier cgroup et MemoryMax; watchdog basé sur memory.current.
5. Conserver intégralement le chemin Windows Job Object.

## Prochaine étape
Exécuter Ruff et pytest ciblé sur readiness. Corriger tout échec avant d'ajouter le transport socket Unix et ses tests de permissions/credentials/timeout. Ensuite seulement, construire le contrôleur launcher.
