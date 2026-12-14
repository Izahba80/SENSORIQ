# Registre de revue qualité — T-008 S2

## Référence
- Branche : spike/t-008-s2-v2-review.
- CI documentaire précédente : run 49391083325, 4/4 jobs réussis.
- Lot READINESS-05 : codec strict isolé; aucune socket ni intégration Supervisor.spawn().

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

## READINESS-05 — codec isolé
- Revue statique après push : correction de l'expression régulière du nom de scope avant validation CI.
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
