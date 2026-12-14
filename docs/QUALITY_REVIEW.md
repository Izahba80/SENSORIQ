# Registre de revue qualité — T-008 S2

## Référence
- Branche : spike/t-008-s2-v2-review.
- Dernier commit : e357e4fbfc82fb387b471905514b7173431cb146.
- CI du commit 28aad9a : run 49393512115 — PostgreSQL et diagnostic Linux réussis; Windows et Ubuntu échouent à l'étape Ruff check (pas Ruff format).
- Cause exacte dans les deux plateformes : test_readiness.py déclenchait I001 (ordre des imports), S106 (valeur de jeton de test interprétée comme secret) et S101 (assert interdit par la configuration).
- Correctif appliqué dans e357e4f : imports réorganisés, jeton de test neutralisé, assertion remplacée par pytest.fail. CI de ce commit à confirmer.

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
| LINT-07 | P2 | test_readiness.py échouait à Ruff check (I001, S106, S101). | Corriger imports, faux secret et assert. | Corrigé dans e357e4f; CI à confirmer |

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
