# Registre de revue qualité — T-008 S2

## Référence
- Branche : spike/t-008-s2-v2-review.
- HEAD avant READINESS-06A : a957e3873bc6e0f65d7480b267e3234517260f3a.
- CI du commit a957e38 : run 49397744792, 4/4 jobs réussis (Windows, Ubuntu, PostgreSQL, diagnostic Linux systemd).
- READINESS-05 : codec validé localement sur Windows et Ubuntu; 20/20 tests ciblés sur chaque plateforme; suites pytest 42 passés et 3 ignorés.
- Les 3 tests ignorés localement : bundle web non construit (1), variable SENSORIQ_TEST_POSTGRES_URL absente (2). Le job PostgreSQL CI dédié est vert.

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
| TEST-08 | P2 | Test de dépassement encode échouait avant le garde-fou global. | Garde-fou isolé par monkeypatch. | Corrigé |
| LINT-09 | P2 | Le test readiness transport affectait une chaîne littérale à une variable nommée token; Ruff S105 échouait sur Windows et Ubuntu. | Renommer la variable locale en sample_credential, sans modifier le champ token du message. | Corrigé, CI à relancer |

## READINESS-05 — codec
- Module : benchmarks/s2_executions/readiness.py.
- Tests : benchmarks/s2_executions/tests/test_readiness.py.
- Contrat : JSON UTF-8 borné à 4096 octets, schéma exact, version, champs bornés, PID strict, scope validé et comparaison du jeton/identifiants.
- Résultats : 20/20 tests ciblés sur Windows et Ubuntu; contrôles statiques et tests complets réussis.

## READINESS-06A — transport socket Unix isolé
- Modules : benchmarks/s2_executions/readiness_transport.py et tests/test_readiness_transport.py.
- Contrat : socket AF_UNIX/SOCK_STREAM, répertoire temporaire privé, permissions POSIX 0700/0600, préfixe réseau de 4 octets, corps limité à MAX_MESSAGE_BYTES avant lecture, lecture exacte, délai monotone, acceptation unique et nettoyage idempotent.
- Le transport transmet un payload brut : il ne décode pas le message, n'authentifie pas les credentials du pair et ne vérifie ni PID ni cgroup.
- Tests ajoutés : aller-retour client/serveur, permissions, seconde réception, longueur nulle/surdimensionnée, trame tronquée, timeout et payload/timeout invalides.
- CI du commit ba2d78a : PostgreSQL et diagnostic Linux réussis; Windows et Ubuntu échoués sur le même lint Ruff S105 (variable token affectée à une chaîne de test).
- Correction poussée après ce run : variable renommée sample_credential dans le test. Nouvelle CI requise; ne pas déclarer 06A validé avant CI verte et résultats locaux Windows/Ubuntu.

## Risques et gates
- AUD-01 à AUD-06 restent ouverts.
- C9/C10 restent bloquants : prouver que la mort du superviseur et du launcher retire le scope et tous ses descendants. PDEATHSIG seul ne suffit pas.
- Windows Job Object inchangé. Aucun raccordement à Supervisor.spawn(). Pas de fusion vers main.

## Prochaine étape
Vérifier la CI du commit de correction, valider 06A sur Windows et Ubuntu, puis 06B : credentials du pair (SO_PEERCRED Linux), PID réel, identité de tentative et scope. Ensuite contrôleur simulé, tests systemd réels et gates C9/C10.
