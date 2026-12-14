# Note de passation — T-008 S2

## État de référence
- Branche : spike/t-008-s2-v2-review.
- READINESS-05 : validé localement Windows et Ubuntu, 20/20 tests ciblés sur chaque OS.
- READINESS-06A : validé selon la confirmation explicite de l'utilisateur après les contrôles locaux et la CI.
- Dernier HEAD de code READINESS-06B : ad2dc2a5e1c1ccffae7e1c2a408f872029d59d98.

## READINESS-06A — transport isolé
Fichiers :
- benchmarks/s2_executions/readiness_transport.py
- benchmarks/s2_executions/tests/test_readiness_transport.py

Contrat validé :
- serveur AF_UNIX/SOCK_STREAM à usage unique;
- répertoire temporaire privé et socket POSIX 0700/0600;
- framing : entier réseau non signé 4 octets, puis payload;
- taille contrôlée avant lecture du corps (1..4096 octets);
- réception exacte malgré les fragments;
- timeout fondé sur time.monotonic();
- nettoyage du socket uniquement si son inode correspond à celui créé par le serveur;
- client send_readiness() avec payload borné.

## READINESS-06B — authentification du pair en cours
La sonde exécutée par l'utilisateur dans Ubuntu WSL2 a confirmé :
- AF_UNIX et SO_PEERCRED disponibles;
- credentials du noyau concordants avec le processus courant : PID 3048, UID 1000, GID 1000;
- résultat de la sonde : SO_PEERCRED VALIDE.

Implémentation poussée sur la branche :
- 344a164 : le transport retourne désormais ReadinessFrame(payload, peer), avec PeerCredentials(pid, uid, gid). Il lit SO_PEERCRED juste après accept(); il échoue fermé si l'API manque, si la lecture échoue, si les credentials sont mal formés ou si l'UID diffère de l'UID effectif du superviseur.
- 20b65c4 : readiness.decode_message_from_peer() décode le message puis impose worker_pid == peer_pid.
- ff178f8 : nouveaux tests pour credentials réels, UID discordant, SO_PEERCRED absent, PID déclaré discordant et PID du pair invalide.
- cb47dc6 : correction de la regex du nom de scope après vérification du fichier.
- f939b00 : correction Ruff du paramètre inutilisé dans le test UID discordant.
- 26d11a2 et b1c4686 : correction des deux lignes Ruff format signalées par la CI Ubuntu.
- ad2dc2a : centralisation de la valeur de fixture dans _SAMPLE_CREDENTIAL après échec Ruff S106 sur trois appels expected_token.

Contrat d'utilisation futur :
1. Le serveur reçoit un ReadinessFrame.
2. Le superviseur passe frame.payload et frame.peer.pid à decode_message_from_peer(), avec l'instance, le jeton et le scope attendus.
3. Le superviseur vérifie ensuite séparément l'existence du worker, son cgroup exact et memory.max.
4. Toute erreur doit faire échouer la readiness et déclencher le nettoyage du scope; aucune intégration n'est encore faite.

Limites :
- Le GID est rapporté mais non imposé; la politique de groupe reste à définir.
- SO_PEERCRED authentifie l'identité noyau du pair, pas son appartenance au cgroup.
- La sonde WSL2 ne prouve pas le support sur tous les hôtes Linux.
- Aucun changement à worker.py, systemd_scope_bootstrap.py, supervisor.py ou au chemin Windows Job Object.

## Validation restante immédiate
CI run 49406173364 avait signalé deux lignes non formatées, corrigées dans 26d11a2 et b1c4686. CI run 49406425581 a ensuite échoué sur Ruff S106 dans trois appels expected_token, sur Windows et Ubuntu; PostgreSQL et le diagnostic Linux sont réussis. ad2dc2a centralise la fixture pour supprimer ces faux positifs. Les contrôles doivent être relancés. Sur Ubuntu :
1. synchroniser la branche;
2. lancer les tests ciblés readiness codec et transport;
3. lancer Ruff format/check, mypy et lint-imports;
4. lancer la suite pytest;
5. examiner chaque échec et corriger avant CI.
Ensuite seulement, valider Windows et la CI complète.

## Risques bloquants non résolus
AUD-01 à AUD-06 restent ouverts. C9/C10 doivent prouver que la mort du superviseur et du launcher supprime le scope et tous les descendants. PDEATHSIG seul ne constitue pas une preuve. Le watchdog doit lire memory.current du cgroup validé, pas substituer tree_rss_mb(launcher_pid). Aucun raccordement à Supervisor.spawn() et aucun merge vers main avant preuve end-to-end et accord explicite.


## Correctif Ruff complémentaire — 091c7f5
Le contrôle statique Ubuntu après ad2dc2a a révélé trois erreurs résiduelles dans `test_readiness_transport.py` : directive `noqa` I001 inutilisée (RUF100) et deux chaînes littérales encore passées à `expected_token` (S106). Le commit 091c7f5 réduit la directive à `S101` et remplace les deux littéraux par `_SAMPLE_CREDENTIAL`. À vérifier : Ruff complet, tests readiness ciblés, puis CI Windows/Ubuntu/PostgreSQL et diagnostic Linux. Les résultats précédents restent non concluants pour cette révision.
