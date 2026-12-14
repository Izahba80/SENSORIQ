# Note de passation — T-008 S2

## État de référence
- Branche : spike/t-008-s2-v2-review.
- HEAD avant READINESS-06A : a957e3873bc6e0f65d7480b267e3234517260f3a.
- CI a957e38 : run 49397744792, Windows, Ubuntu, PostgreSQL et diagnostic Linux parent-death tous réussis.
- READINESS-05 validé localement Windows et Ubuntu : 20/20 tests ciblés sur chaque OS; suites complètes 42 passés, 3 ignorés.

## READINESS-06A — transport isolé ajouté
Nouveaux fichiers :
- benchmarks/s2_executions/readiness_transport.py
- benchmarks/s2_executions/tests/test_readiness_transport.py

Fonctionnement :
- serveur AF_UNIX/SOCK_STREAM à usage unique;
- répertoire temporaire privé et socket POSIX 0700/0600;
- framing : entier réseau non signé 4 octets, puis payload;
- taille contrôlée avant lecture du corps (1..4096 octets);
- réception exacte malgré les fragments;
- timeout fondé sur time.monotonic();
- nettoyage du socket uniquement si son inode correspond à celui créé par le serveur;
- client send_readiness() avec payload borné.

Limites délibérées de 06A :
- aucune validation JSON/jeton dans le transport;
- aucun contrôle SO_PEERCRED, PID ou cgroup;
- aucune intégration worker, bootstrap ou Supervisor.spawn();
- aucun changement Windows Job Object.

## Validation en attente
Le code vient d'être ajouté à GitHub. Il n'est pas encore déclaré validé :
1. attendre la CI du commit;
2. sur Windows, tirer la branche puis lancer les tests ciblés et just check;
3. sur Ubuntu, tirer la branche puis lancer les mêmes contrôles (ou commandes équivalentes si just absent);
4. corriger les échecs avant 06B.

## Risques bloquants
AUD-01 à AUD-06 ouverts. Les tests réels C9/C10 doivent démontrer la disparition du scope et des descendants après mort du superviseur/launcher. PDEATHSIG seul n'est pas une preuve. Aucun merge vers main sans validation et accord explicite.
