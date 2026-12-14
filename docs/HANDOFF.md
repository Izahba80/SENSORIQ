# Note de passation — T-008 S2

## État
- Branche : spike/t-008-s2-v2-review.
- HEAD avant correction : addf3d29f01a744251b7ba82ed4087b3041fa542.
- CI du HEAD : run 49394041781. PostgreSQL et diagnostic Linux réussis; Windows et Ubuntu échouent à Ruff check sur S106 uniquement.
- Erreur exacte : `expected_token="test-token-value"` dans `benchmarks/s2_executions/tests/test_readiness.py`, détectée comme secret potentiel.
- I001 et S101 des runs précédents ont été corrigées. Format Ruff, audit/lint/build frontend passent.
- Correctif publié dans le commit suivant : `expected_token=_message().token`, afin de réutiliser la valeur du message de test sans littéral directement affecté à l'argument sensible. La règle S106 reste active.
- CI du correctif à vérifier.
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
Attendre et vérifier la CI du correctif S106. Si elle est verte, ajouter le transport socket Unix dans un lot isolé, avec permissions, credentials du pair, timeout et tests à usage unique. Ne pas intégrer encore au superviseur.
