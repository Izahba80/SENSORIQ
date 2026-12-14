# Registre de revue qualité — T-008 S2

## Référence
- Branche : spike/t-008-s2-v2-review.
- Dernier commit examiné : 4bfdc1fce480db081753e008e1aca1ac05986e3d.
- CI READINESS-05 : run 49393042777 — PostgreSQL et diagnostic Linux réussis; jobs Windows et Ubuntu bloqués à l'étape Ruff format.
- Cause précise : une condition de validation du PID dans readiness.py n'était pas formatée selon Ruff 0.17.6.
- Correctif FORMAT-06 : appliquer la mise en forme Ruff à cette condition avant de relancer la CI.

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
| FORMAT-06 | P2 | readiness.py échoue à Ruff format sur Windows et Ubuntu. | Reformater la condition PID et relancer CI. | Corrigé dans le commit de suivi; CI à confirmer |

## READINESS-05 — codec isolé
- Nouveau module : benchmarks/s2_executions/readiness.py.
- Nouveau jeu de tests : benchmarks/s2_executions/tests/test_readiness.py.
- Contrat : JSON UTF-8 borné à 4096 octets, schéma exact, version explicite, champs bornés, PID strictement entier, nom de scope validé, comparaison constante du jeton et des identifiants.
- Tests : round-trip, mauvais jeton/instance/scope, PID invalide, schéma/version incorrects, clés dupliquées, JSON malformé et dépassement de taille.
- Limite explicite : ce lot ne crée pas de socket, ne vérifie pas les credentials Unix du pair, ne vérifie pas le PID/cgroup et ne rend pas le worker prêt.
- Les étapes de transport et validation du pair restent à implémenter/tester avant raccordement au superviseur.

## Décision
ADR : docs/adr/0010-systemd-worker-lifecycle.md.
Plan : docs/design/T-008-S2-systemd-test-plan.md.
Les gates de propriété du scope à la mort du superviseur/launcher restent bloquants. Windows Job Object inchangé. Pas de fusion vers main.
