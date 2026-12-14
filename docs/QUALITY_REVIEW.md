# Registre de revue qualité — T-008 S2

## Référence
- Branche : spike/t-008-s2-v2-review.
- HEAD avant correction : addf3d29f01a744251b7ba82ed4087b3041fa542.
- CI du HEAD avant correction : run 49394041781 — PostgreSQL et diagnostic Linux réussis; Windows et Ubuntu échouent à Ruff check.
- Cause exacte restante : S106 dans `benchmarks/s2_executions/tests/test_readiness.py`, ligne de l'argument `expected_token="test-token-value"`. Ruff interprète la chaîne littérale comme un secret potentiel.
- Les erreurs précédentes I001 et S101 sont corrigées; Ruff format, audit/lint/build frontend passent.
- Correctif en cours : réutiliser le jeton du message de test via `_message().token` au lieu de passer une chaîne littérale à l'argument `expected_token`. Aucune règle Ruff désactivée.
- Validation CI de ce correctif à confirmer.

## Registre des constats
| ID | Priorité | Constat | Action | Statut |
|---|---|---|---|---|
| AUD-01 | P1 | WorkerHandle et consommateurs confondent potentiellement launcher et worker. | Distinguer identités. | Ouvert |
| AUD-02 | P1 | Supervisor.spawn() démarre directement le worker; bootstrap non intégré. | Intégrer après preuve end-to-end. | Ouvert |
| AUD-03 | P1 | Watchdog RSS psutil, pas mémoire cgroup. | Lire memory.current. | Ouvert |
| AUD-04 | P1 | Probe ne prouve pas la chaîne complète. | Tests systemd réels. | Ouvert |
| AUD-05 | P1 | Propriété du scope à la mort superviseur/launcher non démontrée. | Gates C9/C10. | Ouvert |
| AUD-06 | P1 | confine.launch_confined() valide popen.pid. | Contrôleur dédié. | Ouvert |
| DOC-01 | P2 | Registre initialement absent. | Maintenir. | Corrigé |
| DOC-02 | P2 | Passation initialement obsolète. | Actualiser. | Corrigé |
| FORMAT-06 | P2 | readiness.py avait une condition non conforme à Ruff format. | Reformater. | Corrigé |
| LINT-07 | P2 | test_readiness.py échouait à Ruff check (I001, S106, S101), puis S106 persistait seul. | Réutiliser le jeton du message de test plutôt qu'une chaîne littérale dans expected_token. | Correctif publié; CI à confirmer |

## READINESS-05 — codec isolé
- Module : benchmarks/s2_executions/readiness.py.
- Tests : benchmarks/s2_executions/tests/test_readiness.py.
- Contrat : JSON UTF-8 borné à 4096 octets, schéma exact, version explicite, champs bornés, PID strictement entier, nom de scope validé, comparaison constante du jeton et des identifiants.
- Tests : round-trip, mauvais jeton/instance/scope, PID invalide, schéma/version incorrects, clés dupliquées, JSON malformé et dépassement de taille.
- Limite : aucune socket, aucun contrôle des credentials Unix du pair, aucune vérification PID/cgroup et aucune readiness réelle.
- Transport et authentification du pair restent à implémenter avant raccordement au superviseur.

## Décision
ADR : docs/adr/0010-systemd-worker-lifecycle.md.
Plan : docs/design/T-008-S2-systemd-test-plan.md.
Les gates de propriété du scope à la mort du superviseur/launcher restent bloquants. Windows Job Object inchangé. Pas de fusion vers main.
