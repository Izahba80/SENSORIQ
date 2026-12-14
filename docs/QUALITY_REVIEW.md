# Registre de revue qualité — T-008 S2

## Référence
- Branche : spike/t-008-s2-v2-review.
- HEAD de référence : 44328f983ce10ee1b6b4f3f10d9941ff9ddaef20.
- CI du commit : run 49395613205 (4/4 jobs principaux réussis : Windows, Ubuntu, PostgreSQL, diagnostic Linux systemd); diagnostic strict séparé 49395613231 réussi.
- Validation locale Windows : commit 44328f9; tests READINESS 20/20; `just check` réussi, suite pytest 42 passés et 3 ignorés.
- Validation locale Ubuntu : commit 44328f9; tests READINESS 20/20; Ruff format (120 fichiers), Ruff check, mypy (39 fichiers), import-linter (4 contrats) réussis; pytest 42 passés et 3 ignorés.
- Ubuntu ne dispose pas de la commande `just`. Les cinq commandes composant exactement la recette `check` du fichier `justfile` ont été exécutées manuellement et ont toutes réussi.
- Les 3 tests ignorés localement : bundle web non construit (1) et configuration `SENSORIQ_TEST_POSTGRES_URL` absente (2). Les tests PostgreSQL sont couverts par le job CI dédié, qui est vert.
- Correctif TEST-08 : le test encode d'abord un message valide, réduit temporairement `MAX_MESSAGE_BYTES` à `len(payload) - 1` avec monkeypatch, puis vérifie le rejet. Le protocole de production reste inchangé.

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
| LINT-07 | P2 | test_readiness.py avait échoué à Ruff check (I001, S106, S101). | Imports, assertion et réutilisation du jeton corrigés. | Corrigé |
| TEST-08 | P2 | Test de dépassement encode échouait avant le garde-fou global car instance_id dépassait sa limite propre. | Isoler le garde-fou avec monkeypatch sans modifier le protocole. | Corrigé; CI et validations locales Windows/Ubuntu réussies |

## READINESS-05 — codec isolé
- Module : benchmarks/s2_executions/readiness.py.
- Tests : benchmarks/s2_executions/tests/test_readiness.py.
- Contrat : JSON UTF-8 borné à 4096 octets, schéma exact, version explicite, champs bornés, PID strictement entier, nom de scope validé, comparaison constante du jeton et des identifiants.
- Tests : round-trip, mauvais jeton/instance/scope, PID invalide, schéma/version incorrects, clés dupliquées, JSON malformé et dépassement de taille.
- Résultats : 20/20 tests ciblés sur Windows et Ubuntu; contrôles statiques et tests complets réussis sur les deux plateformes.
- Limite : aucune socket, aucun contrôle des credentials Unix du pair, aucune vérification PID/cgroup et aucune readiness réelle.

## Prochaine étape — READINESS-06
Étudier et implémenter le transport socket Unix isolé, sans raccordement à Supervisor.spawn() :
- répertoire privé 0700, socket 0600;
- jeton aléatoire par tentative et usage unique;
- JSON borné à 4 Kio et timeout monotone;
- authentification du pair (SO_PEERCRED si disponible), PID worker et identité du scope;
- tests de rejet, permissions, doublons, timeout et nettoyage;
- tests unitaires déterministes puis contrôleur simulé.

Les gates C9/C10 restent bloquants : démontrer que la mort du superviseur et du launcher retire le scope et tous ses descendants. Un PDEATHSIG seul ne suffit pas. Les tests systemd réels ne doivent pas être remplacés par des mocks. Windows Job Object inchangé. Pas de fusion vers main.
