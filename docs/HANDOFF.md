# Note de passation — T-008 S2

## État
- Branche : spike/t-008-s2-v2-review.
- Dernier commit de référence : 4bfdc1fce480db081753e008e1aca1ac05986e3d.
- CI READINESS-05 : run 49393042777; PostgreSQL et diagnostic Linux réussis; Windows et Ubuntu échouent uniquement à l'étape `uv run ruff format --check`.
- Cause identifiée dans les deux logs : condition de validation de `message.worker_pid` dans `benchmarks/s2_executions/readiness.py`, ligne 44.
- Correctif appliqué dans le commit de suivi : condition mise en forme selon Ruff. Attendre la CI du nouveau commit avant de déclarer le lot validé.
- Aucun raccordement à Supervisor.spawn(); aucune socket créée.
- Ne pas fusionner vers main avant la clôture des gates.

## READINESS-05
Module `benchmarks/s2_executions/readiness.py` et tests `benchmarks/s2_executions/tests/test_readiness.py`.
Le codec vérifie schéma exact, version, limites de taille, champs, PID, scope, instance et jeton. Il ne prouve pas l'identité du pair, l'existence du PID, l'appartenance cgroup ou la readiness réelle.

## Risques toujours ouverts
1. Séparer PID launcher, PID worker et unité scope.
2. Prouver la chaîne complète superviseur → launcher → systemd scope → bootstrap → worker.
3. Prouver le nettoyage à la mort du superviseur et du launcher (gates bloquants).
4. Vérifier cgroup et MemoryMax; watchdog basé sur memory.current.
5. Conserver intégralement le chemin Windows Job Object.

## Prochaine étape
Vérifier la CI du commit de correction de formatage. Si elle est verte, ajouter le transport socket Unix dans un lot isolé, avec permissions, credentials du pair, timeout et tests à usage unique. Ne pas intégrer encore au superviseur.
