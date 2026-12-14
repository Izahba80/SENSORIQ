# Note de passation — T-008 S2

## État
- Branche : spike/t-008-s2-v2-review.
- HEAD examiné : a2fa3793dcaa4b965e17cde0fd85de2d6a1d0628.
- CI : run 49394980259. PostgreSQL et diagnostic Linux réussis; Windows et Ubuntu échouent sur `test_encode_rejects_oversized_message`.
- Cause : le test utilisait `instance_id="x" * 4090`, alors que la validation du champ limite sa longueur à 256. Le test échouait donc avant le contrôle de taille global.
- Correctif préparé : encoder un message valide, réduire temporairement `MAX_MESSAGE_BYTES` à `len(payload) - 1` avec `monkeypatch`, puis vérifier le rejet. Le contrat de production de 4096 octets n'est pas modifié.
- CI du correctif à vérifier. Aucun test local n'a été exécuté dans cet environnement.
- Aucun raccordement à Supervisor.spawn(); aucune socket créée.
- Ne pas fusionner vers main avant clôture des gates.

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
Vérifier la CI du correctif TEST-08. Si elle est verte, commencer le transport socket Unix dans un lot isolé, avec permissions, credentials du pair, timeout et tests à usage unique. Ne pas intégrer encore au superviseur.
