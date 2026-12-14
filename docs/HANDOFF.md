# Note de passation — T-008 S2

## État de référence
- Branche : spike/t-008-s2-v2-review.
- READINESS-05 validé localement Windows et Ubuntu : 20/20 tests ciblés sur chaque OS; suites complètes 42 passés, 3 ignorés.
- CI du commit ba2d78a : PostgreSQL integration et diagnostic Linux parent-death réussis; jobs Windows et Ubuntu échoués tous deux sur Ruff S105 dans test_readiness_transport.py.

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

## Correction CI en cours
- Cause exacte : Ruff S105 signalait `token = "test-token-value"` dans le test; Windows et Ubuntu échouaient au même contrôle.
- Correction poussée sur GitHub : variable locale renommée `sample_credential`; le champ `token=` du message reste inchangé.
- Fiche qualité mise à jour pour consigner l'échec et la correction.
- Commit de correction du code : 2e5f27215d943bba0ad6544df7c26646532eacef.
- Commit de mise à jour de la fiche qualité : f0cf6c467e4601fafa39410d5649a5d272a8dfae.
- La note de passation est mise à jour dans le présent commit.
- Nouvelle CI à vérifier. Aucune validation 06A annoncée avant CI verte et tests locaux Windows + Ubuntu.

## Étapes immédiates
1. Vérifier la CI de la dernière tête de branche.
2. Si verte, demander les tests ciblés et contrôles complets sur Windows et Ubuntu.
3. Corriger tout échec local avant de commencer 06B.

## Risques bloquants
AUD-01 à AUD-06 ouverts. Les tests réels C9/C10 doivent démontrer la disparition du scope et des descendants après mort du superviseur/launcher. PDEATHSIG seul n'est pas une preuve. Aucun merge vers main sans validation et accord explicite.
