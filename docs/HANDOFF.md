# Note de passation — T-008 S2

## État
- Branche : spike/t-008-s2-v2-review.
- Dernier commit : e357e4fbfc82fb387b471905514b7173431cb146.
- CI du commit précédent 28aad9a : run 49393512115; diagnostic Linux et PostgreSQL réussis; Windows et Ubuntu échouent à Ruff check.
- Échec exact : test_readiness.py déclenche I001 (imports), S106 (jeton de test détecté comme secret) et S101 (assert interdit). Le formatage Ruff, lint frontend et build frontend passent sur les deux plateformes.
- Correctif publié dans e357e4f : imports rapprochés, chaîne de jeton de test remplacée par une valeur non sensible, assertion explicite remplacée par pytest.fail.
- CI de e357e4f à vérifier avant validation du lot.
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
Vérifier la CI du commit e357e4f. Si elle est verte, ajouter le transport socket Unix dans un lot isolé, avec permissions, credentials du pair, timeout et tests à usage unique. Ne pas intégrer encore au superviseur.
