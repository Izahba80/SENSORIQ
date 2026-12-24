# Registre de revue qualité — T-008 S2

## Référence
- **Branche de correction :** fix/t008-adr007-controlled-integration; PR #12 vers spike/t-008-s2-v2-review, ouverte, en brouillon et non fusionnée.
- **HEAD de code avant cette mise à jour documentaire :** af6596800c0b41b07e8bee7466d9c85ddb56cd8a; CI run 51433263894, **success 4/4** (Ubuntu, Windows, PostgreSQL integration, Linux parent-death diagnostic).
- **HEAD de code du lot d’extraction :** 5feba02069cbede28039489f7555e09002d268d1, CI 51431508508 success 4/4. Ajustements package-root/benchmark et test de packaging validés ensemble sur 6c716322bc751bb755f5f94efaa1bb8241fe1987, CI 51432592900 success 4/4.
- **AUD-08 :** trois probes WSL2 réussies sur 025cb7e (readiness, contrôleur multi-workers/isolation, SIGKILL worker); clôturé avec portée limitée.
- **AUD-03 :** MemoryMax/OOM WSL2 sur 7c2185a74076ff63fd148dba47172a2dd4830d1d; watchdog applicatif cgroup/RSS testé sur 37db6933e645548720fd5ec3e574ca2223025ca5; clôturé avec portée limitée.
- **AUD-02 : ouvert (P1).** Lot 1 d’extraction runtime vers src/sensoriq/execution publié et CI validée; commande CLI de gestion, persistance/récupération du daemon, lien de soumission API/file et inspection du wheel installé restent à faire.
- **main :** 339f0598287432ad65ba05babea389a684a764b3, inchangée.
- Les sections historiques datées sont conservées; le registre et les mises à jour les plus récentes déterminent le statut courant.

## Registre des constats
| ID | Priorité | Constat | Action | Statut |
|---|---|---|---|---|
| AUD-01 | P1 | WorkerHandle, DTO RPC et unité systemd doivent conserver une identité concordante (génération, worker UUID, MainPID, unit_name, ControlGroup). | Capturer et valider l'identité owner ainsi que la concordance WorkerHandle/DTO/systemd. | Clôturé avec portée limitée |
| AUD-02 | P1 | Runtime extrait dans src/sensoriq/execution; CLI de gestion/récupération, persistance de génération, contrat API/file et vérification du wheel installé restent absents. | Lot 1 livré (runtime/aliases/psutil); lot CLI + reconnexion + contrat de soumission et inspection wheel à réaliser. | Ouvert |
| AUD-03 | P1 | MemoryMax/OOM runtime, source métrique cgroup et déclenchement du watchdog cgroup/RSS doivent être validés séparément. | Sonde MemoryMax/OOM et tests du seuil logiciel pour chaque source. | Clôturé avec portée limitée |
| AUD-04 | P1 | La chaîne runtime du prototype doit être vérifiée jusqu'au vrai worker via daemon/RPC/Supervisor.spawn(). | Sonde WSL2, un worker par génération, arrêt normal et SIGKILL. | Clôturé avec portée limitée |
| AUD-05 | P1 | BindsTo/After et mort du daemon sont prouvés pour un worker; politique de perte du client launcher, récupération de génération et arrêt user-manager restent ouverts. | Définir l'adoption/cleanup et tester manager/session + multi-workers. | Partiel / ouvert |
| AUD-06 | P1 | Le backend systemd ne doit pas être représenté par le PID client Popen; les deux chemins exigent une abstraction lifecycle dédiée. | Séparer PopenWorkerBackend et SystemdWorkerBackend derrière WorkerBackend/WorkerLifecycle. | Clôturé dans le prototype |
| AUD-07 | P1 | L'ancien délai de polling IPC (0,5 s) bornait le handler et l'envoi de réponse; un démarrage worker pouvait réussir sans DTO reçu. | Séparer accept/poll et transaction; délais client/serveur par opération; test handler lent et budgets spawn/kill/wait. | Corrigé avec portée limitée (requêtes individuelles/séquentielles validées; concurrence C9/C10 ouverte) |
| AUD-08 | P2 | Les probes runtime readiness/controller/SIGKILL devaient être alignées sur le contrat actuel du contrôleur et sur le déchargement des unités. | Correction du chargement `LoadState`, probes actualisées, Ruff/tests/CI et trois scénarios WSL2 validés. | Clôturé avec portée limitée |
| DOC-01 | P2 | Registre initialement absent. | Maintenir. | Corrigé |
| DOC-02 | P2 | Passation initialement obsolète. | Actualiser. | Corrigé |
| DOC-03 | P2 | ADR-0010 et contrat T-008 conservaient des statuts pré-implémentation après l'intégration opt-in du backend dans le prototype; distinction prototype/produit distribué insuffisamment visible. | Ajouter un état consolidé daté et aligner les statuts sans supprimer l'historique. | Corrigé |
| FORMAT-06 | P2 | readiness.py avait une condition non conforme à Ruff format. | Reformater. | Corrigé |
| LINT-07 | P2 | test_readiness.py avait échoué à Ruff check (I001, S106, S101). | Imports, assertion et réutilisation du jeton corrigés. | Corrigé |
| TEST-08 | P2 | Test de dépassement encode échouait avant le garde-fou global. | Garde-fou isolé par monkeypatch. | Corrigé |
| LINT-09 | P2 | Le test readiness transport affectait une chaîne littérale à une variable nommée token; Ruff S105 échouait. | Renommer la variable locale en sample_credential. | Corrigé |

## READINESS-05 — codec
- Module : benchmarks/s2_executions/readiness.py.
- Tests : benchmarks/s2_executions/tests/test_readiness.py.
- Contrat : JSON UTF-8 borné à 4096 octets, schéma exact, version, champs bornés, PID strict, scope validé et comparaison du jeton/identifiants.
- Résultats antérieurs : 20/20 tests ciblés sur Windows et Ubuntu; contrôles statiques et tests complets réussis.

## READINESS-06A — transport socket Unix isolé
- Modules : benchmarks/s2_executions/readiness_transport.py et tests/test_readiness_transport.py.
- Contrat : socket AF_UNIX/SOCK_STREAM, répertoire temporaire privé, permissions POSIX 0700/0600, préfixe réseau de 4 octets, corps limité à MAX_MESSAGE_BYTES avant lecture, lecture exacte, délai monotone, acceptation unique et nettoyage idempotent.
- Le transport 06A transmettait un payload brut sans contrôle des credentials du pair, du PID ou du cgroup.
- La correction Ruff S105 (variable sample_credential) a été poussée; l'utilisateur a ensuite confirmé que l'étape 06A et sa CI étaient validées.

## READINESS-06B — authentification du pair Linux
- Sonde utilisateur sous WSL2 Linux : AF_UNIX=True, SO_PEERCRED=True; getsockopt(SOL_SOCKET, SO_PEERCRED) a retourné le PID 3048, UID 1000 et GID 1000 attendus. Résultat confirmé : SO_PEERCRED VALIDE.
- Commit 344a164 : ajout de PeerCredentials et ReadinessFrame; lecture du triplet PID/UID/GID du socket accepté; refus fermé si SO_PEERCRED absent ou illisible; UID du pair comparé à os.geteuid().
- Commit 20b65c4 : ajout de decode_message_from_peer(), qui exige l'égalité entre worker_pid déclaré et PID du noyau.
- Commit ff178f8 : tests transport couvrant credentials réels, UID différent, absence de SO_PEERCRED, PID annoncé falsifié et PID du pair invalide.
- Commit cb47dc6 : correction de l'expression régulière du nom de scope après revue du contenu poussé.
- Commit f939b00 : correction Ruff du paramètre inutilisé dans le test UID discordant.
- CI run 49406173364 : Ubuntu a échoué uniquement à Ruff format sur readiness.py et readiness_transport.py; les jobs Windows et PostgreSQL ont été annulés avant validation. Le diagnostic parent-death 49406173279 est réussi.
- Commits 26d11a2 et b1c4686 : correction des deux lignes Ruff format signalées.
- CI run 49406425581 : Windows et Ubuntu ont échoué à Ruff check uniquement sur trois faux positifs S106 (valeur de fixture fournie directement à expected_token); PostgreSQL et le diagnostic Linux parent-death ont réussi.
- Commit ad2dc2a : la valeur de fixture est maintenant référencée via une constante _SAMPLE_CREDENTIAL afin d'éviter ces faux positifs; la CI doit être relancée.
- À ce stade, ces commits constituent une implémentation en cours, PAS une validation. Les contrôles statiques, tests Windows/Ubuntu et CI restent à valider.
- Le GID est conservé comme donnée de preuve mais n'est pas comparé : aucune politique de groupe distincte n'a été définie.
- Aucun raccordement à worker.py, systemd_scope_bootstrap.py ou Supervisor.spawn(). Le cgroup et le scope restent à vérifier indépendamment.

## Risques et gates
- AUD-01 à AUD-06 restent ouverts.
- C9/C10 restent bloquants : prouver que la mort du superviseur et du launcher retire le scope et tous ses descendants. PDEATHSIG seul ne suffit pas.
- Windows Job Object inchangé. Aucun merge vers main.
- La présence de SO_PEERCRED dans WSL2 prouve le support du noyau de cet environnement; elle ne prouve pas le fonctionnement sur toutes les distributions/hôtes Linux.

## Prochaine étape
1. Exécuter les tests ciblés READINESS-05/06B et les contrôles statiques sur Ubuntu.
2. Corriger chaque échec avant la validation Windows/CI.
3. Vérifier ensuite le comportement Windows (tests Unix correctement ignorés si SO_PEERCRED absent), la CI complète et les preuves cgroup.
4. Garder l'intégration à Supervisor.spawn() bloquée jusqu'aux tests systemd réels et gates C9/C10.

- CI/local follow-up after ad2dc2a: Ubuntu `ruff check` still found RUF100 (unused I001 noqa) and two remaining direct `expected_token="test-token-value"` literals (S106). This shows the earlier fixture replacement was incomplete. Corrected in 091c7f5: noqa narrowed to S101 and both calls now use `_SAMPLE_CREDENTIAL`. Awaiting fresh Ubuntu controls and CI.


## Mise à jour de validation — 14 décembre 2026 (référence a0ebf16)

Cette section remplace les indications de validation provisoires plus anciennes ci-dessus lorsqu'elles se contredisent.

- HEAD de référence vérifié avant cette mise à jour documentaire : `a0ebf16ae1d21b0b355af24256a4196eb194978c`.
- Commit de correction code READINESS-06B : `091c7f5fb01e8b55c1847bf15cb84a28be0b7d6e`; `a0ebf16` est le commit documentaire de passation qui a suivi.
- CI GitHub Actions run **#540**, ID `49406963034`, sur `a0ebf16` : terminé avec succès, **4/4 jobs réussis** (contrôles Windows, contrôles Ubuntu, intégration PostgreSQL et diagnostic Linux parent-death). Résultat vérifié : https://github.com/Izahba80/SENSORIQ/actions/runs/49406963034.
- Ubuntu WSL2 : tests ciblés READINESS-05 + READINESS-06B, **40 pass**; Ruff format/check réussis. Les contrôles mypy (39 fichiers) et lint-imports (4 contrats, 0 cassé) avaient également réussi sur la révision locale documentée.
- Windows : tests ciblés readiness, **20 pass et 20 skip attendus** pour les tests dépendant des primitives socket Unix; Ruff format/check, mypy (39 fichiers) et lint-imports (4 contrats, 0 cassé) réussis.
- READINESS-06B : **implémentation isolée et tests ciblés validés**, mais **intégration système non réalisée**. Aucun raccordement à `Supervisor.spawn()`, `worker.py` ou au bootstrap systemd n'est attesté.
- Les validations locales ciblées et la CI #540 ne constituent pas une preuve end-to-end du cycle de vie systemd ni de l'élimination des descendants.

## État des gates après CI #540

- AUD-01 à AUD-06 : **ouverts**; aucun statut n'est clos par la réussite de la CI.
- C9/C10 : **bloquants**. Il reste à démontrer, par tests Linux systemd réels, que la mort du superviseur et du launcher entraîne la suppression du scope et de tous ses descendants.
- La vérification d'appartenance au cgroup reste distincte de l'authentification SO_PEERCRED.
- Le watchdog doit être évalué sur les métriques cgroup (`memory.current` / `memory.max`), pas seulement sur le RSS psutil.
- Le chemin Windows Job Object doit rester préservé et être revalidé après toute évolution.
- **Aucun merge vers `main` autorisé à ce stade.**

## Prochaine étape d'audit

1. Cartographier en lecture seule les responsabilités et PID de `Supervisor.spawn()`, `WorkerHandle`, `worker.py`, `systemd_scope_bootstrap.py`, `confine.py` et du stockage des résultats.
2. Définir explicitement les identités launcher/worker et le propriétaire du scope avant de concevoir le raccordement READINESS-06B.
3. Construire les tests systemd réels et les preuves C9/C10 avant toute intégration qui modifierait le cycle de vie.
4. Traiter AUD-01 à AUD-06 un par un, avec tests de régression Windows et Linux, puis CI complète.


## Cartographie du cycle de lancement — revue en lecture seule, 14 décembre 2026

Fichiers examinés sur le HEAD documentaire `5d5b45586f4e7589ff563f1e99f3449af8f613df` :

- `supervisor.py` : `Supervisor.spawn()` construit directement la commande `python -m benchmarks.s2_executions.worker`, appelle `platform_ops.spawn()` via `confine.launch_confined()`, puis place le `Popen` dans `WorkerHandle`. `alive()`, `wait_all()`, `kill()` et le watchdog utilisent ce handle / son `popen.pid`.
- `_posix.py` : le worker est lancé avec `start_new_session=True`; le PGID est donc associé au PID initial. `die_with_parent()` installe PR_SET_PDEATHSIG dans le worker et son gestionnaire tue le groupe POSIX. La documentation du code reconnaît que les descendants créant une session/groupe distinct échappent à cette garantie.
- `worker.py` : la protection parent-death est installée avant le crochet de création d'enfant et avant le travail. Le processus lancé par le superviseur est donc le worker dans le chemin actuel.
- `systemd_scope_bootstrap.py` : vérifie le ControlGroup, l'appartenance du processus courant et, si configuré, MemoryMax/`memory.max`; `execvpe()` remplace ensuite le bootstrap par le worker en conservant le PID. Ce module n'est pas appelé par `Supervisor.spawn()`.
- `confine.py` : attache et valide précisément `popen.pid`, puis appelle `resume()`; en cas d'échec, tue le conteneur et le processus. Ce contrat suppose que le PID retourné par le spawn est le processus à confiner.
- `systemd_scope_lifecycle_probe.py` : le probe construit sa propre chaîne supervisor → launcher → client `systemd-run --scope` → worker et enfant détaché. À la mort du supervisor de test, le launcher reçoit le signal parent-death et demande l'arrêt du scope. Ce chemin est distinct du `Supervisor.spawn()` de production.
- `tests/test_systemd_scope_bootstrap.py` précise dans son en-tête qu'aucun scope réel n'est créé; les propriétés systemd et le système de fichiers cgroup sont simulés.

### Conséquences pour les constats
- AUD-01 : confirmé comme risque architectural. Le handle actuel représente le worker directement lancé; si un launcher dédié est ajouté, il faudra séparer explicitement PID du launcher, PID du worker après bootstrap/exec et identifiant du scope.
- AUD-02 : confirmé. Aucun raccordement du bootstrap systemd au chemin de production `Supervisor.spawn()`.
- AUD-03 : confirmé. Le watchdog utilise `tree_rss_mb(popen.pid)`; le bootstrap vérifie `memory.max`, mais aucun suivi `memory.current` n'est effectué dans le chemin observé.
- AUD-04 : confirmé. Le probe de cycle de vie est une expérience séparée; les tests du bootstrap sont simulés. Ils ne prouvent pas le chemin de production.
- AUD-05 : confirmé comme non démontré. La propriété/fermeture du scope dépend du launcher du probe, sans preuve équivalente via le superviseur de production.
- AUD-06 : confirmé. `confine.launch_confined()` attache et contrôle le PID retourné par `Popen`; le contrat devra être réévalué si le processus initial devient un launcher distinct.

Aucun statut AUD n'est fermé par cette cartographie. Aucun code n'a été modifié. Prochaine tâche : définir le contrat d'identité et de responsabilité des processus (superviseur, launcher, worker, scope) avant de concevoir l'intégration. Préserver le chemin Windows Job Object.


## Suivi du correctif Ruff I001 — 15 décembre 2026

- CI #548 (commit `d818c20`) puis CI #550 (commit `e251181`) ont confirmé le même échec I001 sur Windows et Ubuntu; les étapes Types, contrats d'architecture et tests Python ont été ignorées après l'échec Ruff.
- Le diagnostic ajouté temporairement au workflow a enfin exposé le diff exact de Ruff 0.17.6 : suppression d'une seconde ligne vide entre le bloc d'import et `MEMORY_LIMIT_BYTES`. Le bloc d'import n'était pas mal trié.
- Correctif appliqué sur la branche : commit `4e9792a2b78fef99bdb05f0821d8d892b28fb25a`, limité à la suppression de cette ligne vide.
- CI #551 (run ID `49548332251`) et diagnostic Linux #111 (run ID `49548332056`) sont lancés/en attente au moment de cette mise à jour. Aucun résultat de validation n'est encore revendiqué.
- AUD-01 à AUD-06 et C9/C10 restent ouverts et bloquants. Aucun merge vers `main`.


## Validation CI #554 — 15 décembre 2026

- HEAD de branche vérifié : `83a5d7969152875cfb41a98e3e48b4186fdecca2`.
- GitHub Actions CI #554, run ID `49548447237` : **success, 4/4 jobs**.
- Jobs confirmés : `check (ubuntu-latest)`, `check (windows-latest)`, `T-008 Linux parent-death diagnostic`, `PostgreSQL integration`.
- Sur Ubuntu et Windows, les étapes Format, Analyse statique, Types, Contrats d'architecture, Tests et Tests du prototype T-008 S2 sont toutes terminées avec succès.
- Intégration PostgreSQL : succès.
- Run : https://github.com/Izahba80/SENSORIQ/actions/runs/49548447237.

### Limite de portée de cette validation

Le job « T-008 Linux parent-death diagnostic » de la CI #554 exécute `systemd_cgroup_probe.py` et le scénario `parent_death`. Il **n'exécute pas** `systemd_service_owner_probe.py` ni `systemd_scope_lifecycle_probe.py`. Le succès de #554 valide donc les contrôles CI configurés, mais ne ferme pas les gates C9/C10.

Le probe `systemd_service_owner_probe.py` constitue une expérience réelle distincte : il vérifie qu'un service transient systemd configuré avec `KillMode=control-group` arrête le worker et son enfant détaché après SIGKILL du MainPID/launcher. Il ne démontre pas encore la mort indépendante du superviseur dans la chaîne de production `Supervisor.spawn()`.

### Prochaine étape technique

1. Exécuter et archiver le résultat réel de `systemd_service_owner_probe.py` sur un hôte Linux avec gestionnaire systemd utilisateur fonctionnel.
2. Ajouter un test distinct de mort du superviseur qui ne dépende pas d'un gestionnaire coopératif du launcher, puis vérifier la disparition du launcher, du worker et de l'enfant détaché.
3. Définir le contrat d'identité superviseur / launcher / worker / unité systemd avant toute intégration de production.
4. Garder AUD-01 à AUD-06 ouverts jusqu'à résolution documentée et tests de régression. Aucun merge vers `main`.

## Diagnostic du probe systemd service-owner — 15 décembre 2026

- Exécution WSL2 sur HEAD `9a5c969` : les marqueurs du dossier de diagnostic confirment le démarrage du launcher, du worker et d'un enfant détaché (`start_new_session=True`). Le test de mort n'a pas été atteint.
- Le journal du service anciennement inspecté (`sensoriq-service-owner-3732.service`) révèle une erreur `IndexError: list index out of range` dans un autre launcher de diagnostic; ce service n'était pas celui de l'exécution courante (PID différents). Il ne permet pas de conclure sur le test courant.
- Test indépendant d'un service temporaire WSL2 : `KillMode=control-group`, `MemoryMax=67108864` et `ControlGroup` sont correctement appliqués.
- Cause du défaut dans le probe : l'utilisation de `systemctl show --value` supposait l'ordre des propriétés demandé. L'environnement retourne `MemoryMax` avant `KillMode`, inversant leur interprétation.
- Correctif poussé : commit `97225eaa1351be944e13ca83f61e840b064133dc`. Le probe lit désormais les propriétés nommées, les analyse par clé et conserve les valeurs dans le rapport en cas d'échec.
- Ce correctif n'est pas encore validé par exécution réelle ni par CI. Relancer le probe sur le nouveau HEAD et attendre une CI verte avant de tirer une conclusion.
- AUD-05 et C9/C10 restent ouverts; aucune preuve de mort du superviseur de production. Aucun merge vers `main`.


## Validation du correctif service-owner et CI #560 — 15 décembre 2026

Cette section remplace les statuts provisoires du diagnostic service-owner ci-dessus pour le HEAD indiqué.

- HEAD vérifié : `5f9d7f495b6d207e6b3761c62f1047e7a2d96b0c` (`style(T-008): format systemd service owner probe`).
- Le probe WSL2 `benchmarks/s2_executions/systemd_service_owner_probe.py` a été exécuté par l'utilisateur sur ce HEAD et retourne `status=AVAILABLE`.
- Rapport observé : `service_created=true`, `main_pid_matches_launcher=true`, `kill_mode_verified=true`, `memory_max_verified=true`, `launcher_killed=true`, `service_stopped=true`, `worker_placed=true`, `detached_child_placed=true`, `worker_gone=true`, `detached_child_gone=true`.
- Propriétés systemd observées : `KillMode=control-group`, `MemoryMax=67108864`; ControlGroup identifié dans le rapport.
- Conclusion limitée : dans cet essai WSL2, un service transient systemd configuré avec `KillMode=control-group` a bien arrêté le service et supprimé le worker et l'enfant détaché après SIGKILL de son MainPID/launcher.
- CI principale #560, run ID `49553702789`, sur le même SHA : **success, 4/4 jobs** (Ubuntu, Windows, PostgreSQL integration et diagnostic Linux parent-death). Ubuntu et Windows ont terminé Format, analyse statique, types, contrats d'architecture, tests et tests du prototype T-008 S2 avec succès. https://github.com/Izahba80/SENSORIQ/actions/runs/49553702789.
- Diagnostic Linux #113, run ID `49553702782` : succès. Il exécute les sondes cgroup/systemd et le scénario `parent_death`, mais **n'exécute pas** `systemd_service_owner_probe.py`; ce dernier résultat provient de l'exécution WSL2 de l'utilisateur. https://github.com/Izahba80/SENSORIQ/actions/runs/49553702782.

### Portée et risques résiduels

- Le test service-owner valide la capacité de systemd à nettoyer le cgroup d'un service lorsque son MainPID est tué. Il ne démontre pas que le chemin de production `Supervisor.spawn()` crée ou possède ce service.
- La mort indépendante du superviseur de production, le lien de propriété entre superviseur et unité systemd, et le nettoyage end-to-end via le chemin réel restent non démontrés.
- AUD-01 à AUD-06 restent ouverts. C9/C10 restent bloquants jusqu'à des tests qui couvrent la chaîne de production et les deux scénarios de défaillance exigés.
- Aucun merge vers `main`. La CI verte valide le commit et les jobs configurés, pas les éléments hors périmètre décrits ci-dessus.

### Prochaine étape

Définir et tester le contrat de propriété du service systemd depuis le superviseur de production : identifiants superviseur/launcher/worker/unité, création et arrêt du service, mort forcée du superviseur et du launcher, disparition vérifiée de tous les descendants. Préserver le chemin Windows Job Object et actualiser les constats un par un avec des preuves.


## Validation Windows locale et CI #562 — 15 décembre 2026

- HEAD testé localement par l'utilisateur : `b4c4d6efdc7f41e95ef8f6d34862afb2d87754b2`; branche `spike/t-008-s2-v2-review`; dépôt propre après synchronisation.
- Tests ciblés T-008 S2 sous Windows / Python 3.12.16 : **121 passed, 25 skipped**, en 15,46 s. Les skips concernent principalement les primitives Linux (`AF_UNIX/SO_PEERCRED`, `PR_SET_PDEATHSIG`) et un cas dépendant du thread principal Linux; ils ne sont pas des échecs Windows.
- `just check` sous Windows : Ruff format (123 fichiers), Ruff check, mypy (39 fichiers), lint-imports (4 contrats conservés, 0 rompu) réussis; suite générale **42 passed, 3 skipped**. Les trois skips concernent le bundle web non construit (1) et l'absence de `SENSORIQ_TEST_POSTGRES_URL` (2); PostgreSQL est validé séparément en CI.
- CI GitHub Actions #562, run ID `49554394279`, sur le commit documentaire `b4c4d6e` : **success, 4/4 jobs** — Windows, Ubuntu, PostgreSQL integration et T-008 Linux parent-death diagnostic. Les étapes de tests du prototype T-008 S2 sont réussies sur Windows et Ubuntu. https://github.com/Izahba80/SENSORIQ/actions/runs/49554394279.
- Le diagnostic Linux de #562 ne lance pas `systemd_service_owner_probe.py`; le résultat WSL2 `status=AVAILABLE` consigné précédemment demeure une preuve manuelle séparée.

### Revue complémentaire des responsabilités de lancement

Lecture seule du code au commit `b4c4d6e` :
- `Supervisor.spawn()` construit et lance directement `python -m benchmarks.s2_executions.worker`. Le PID de `WorkerHandle.popen.pid` est le PID du worker actuel; aucun launcher de production distinct n'existe dans ce chemin.
- L'identité technique interne est un UUID (`WorkerHandle.worker_id`), tandis que `worker_label` est le libellé utilisateur. Les tests `test_supervisor_identity.py` confirment l'unicité des identités et des fichiers d'artefacts entre superviseurs.
- `systemd_scope_bootstrap.py` vérifie le ControlGroup et, si demandé, `MemoryMax`/`memory.max`, puis remplace le bootstrap par le worker avec `execvpe()`; il n'est pas appelé par `Supervisor.spawn()`.
- `confine.launch_confined()` attache et valide le PID initial du `Popen`, puis reprend le processus. Son contrat doit être adapté si un launcher distinct est introduit.
- Le watchdog utilise toujours `tree_rss_mb(popen.pid)` avec psutil; il ne lit pas `memory.current`. Le code de limites indique explicitement que cgroup v2 est sondé seulement et non exercé par ce banc.

### Statut des constats et décision

- AUD-01 : le risque de confusion PID launcher/worker est à reformuler précisément : le chemin actuel n'a pas de launcher distinct; la séparation devient nécessaire si l'architecture systemd en introduit un. Statut ouvert jusqu'à définition du contrat d'identité.
- AUD-02 : confirmé — bootstrap non intégré à `Supervisor.spawn()`.
- AUD-03 : confirmé — watchdog RSS échantillonné, pas cgroup `memory.current`.
- AUD-04 à AUD-06 : restent ouverts; aucune preuve de chaîne de production complète ni de propriété/arrêt du scope par le superviseur réel.
- C9/C10 restent bloquants. Aucun merge vers `main`.

## Prochaine étape
Définir explicitement le contrat d'identité et de propriété des processus (superviseur, processus initial/launcher, worker après éventuel `exec`, unité systemd, conteneur), puis concevoir des tests réels de mort du superviseur et du launcher via le chemin de production. Aucune modification de code d'architecture avant validation de ce contrat.


## Contrat d'architecture Linux systemd — décision du 15 décembre 2026

### Décision de conception retenue
Le profil Linux de service exécutera le superviseur SensorIQ comme une unité persistante du gestionnaire systemd utilisateur (`systemd --user`). Les workers seront lancés comme unités `.service` transitoires distinctes, et non comme de simples scopes. Cette décision est une cible d'architecture à prototyper; elle ne constitue pas encore une intégration ni une validation C9/C10.

### Identités et responsabilités proposées
- **Gestionnaire systemd utilisateur** : autorité externe qui crée, suit, arrête et nettoie les unités et leurs cgroups.
- **Unité superviseur** : unité stable `sensoriq-supervisor.service`; elle possède le cycle de vie du processus superviseur. Pour que le lien soit vérifiable, son mode de redémarrage et son état après panne devront être définis explicitement.
- **Superviseur** : processus applicatif qui demande la création des unités workers, conserve leur nom d'unité et leur identité logique, et demande leur arrêt normal. Il ne sera pas l'autorité finale de confinement.
- **Unité worker** : unité transitoire unique par exécution, nommée avec un identifiant non réutilisé; elle déclare au minimum `BindsTo=sensoriq-supervisor.service` et `After=sensoriq-supervisor.service`, puis `KillMode=control-group`.
- **Bootstrap/worker** : le processus principal de l'unité démarre par le bootstrap vérifiant son cgroup et ses limites, puis utilise `execvpe()` pour devenir le worker sans changer de PID. Le contrat visé évite donc un launcher durable distinct; PID du MainPID et PID du worker doivent rester identiques et être vérifiés.
- **Identité métier** : `worker_id` UUID reste distinct du PID, du nom d'unité systemd et du libellé utilisateur.

### Conséquences sur l'implémentation existante
- `Supervisor.spawn()` ne pourra plus supposer que `Popen.pid` est le PID d'un worker directement lancé; le handle devra représenter au minimum `worker_id`, le nom exact de l'unité, le MainPID observé et l'état systemd.
- `confine.launch_confined()` et les primitives POSIX de groupe de processus ne seront pas considérées comme le confinement Linux principal du profil systemd. Le Job Object Windows reste inchangé.
- Le bootstrap systemd devra être raccordé au vrai chemin de lancement, et vérifier l'unité/cgroup courant, `memory.max` et l'identité attendue avant le travail.
- Le watchdog devra mesurer la mémoire au niveau du cgroup (`memory.current` comparé à `memory.max`), avec une politique explicite pour les lectures indisponibles; RSS psutil ne sera pas présenté comme équivalent.
- Si le gestionnaire systemd utilisateur ou les propriétés nécessaires sont indisponibles, le profil de service doit échouer explicitement ou signaler un mode dégradé clairement défini. Aucun fallback silencieux vers un simple groupe POSIX ne doit prétendre fournir la même garantie.

### Dépendances systemd : hypothèse à tester
La documentation systemd indique que `BindsTo=` combiné à `After=` arrête l'unité dépendante lorsque l'unité liée devient inactive, y compris à la suite d'une terminaison inattendue. `PartOf=` ne couvre que la propagation des opérations stop/restart et n'est donc pas retenu seul comme contrat de panne. Sources : https://www.freedesktop.org/software/systemd/man/latest/systemd.unit.html.

Le prototype doit toutefois démontrer ce comportement sur le gestionnaire systemd utilisateur réel, y compris après SIGKILL du MainPID du superviseur. Il devra également vérifier le comportement si le superviseur est configuré pour redémarrer : aucune unité worker de l'ancienne génération ne doit survivre ou être réassociée par erreur à la nouvelle génération. Les noms d'unités doivent être uniques par génération et les règles de redémarrage doivent être explicites.

### Gates de preuve avant intégration
1. Démarrer une unité superviseur transitoire ou de test, puis au moins deux unités workers dépendantes; vérifier les relations `BoundBy/BindsTo`, `After/Before`, MainPID, ControlGroup et `KillMode=control-group` par propriétés nommées.
2. Vérifier que bootstrap puis worker partagent le MainPID et appartiennent au ControlGroup attendu; inclure un descendant détaché qui crée sa propre session.
3. Arrêter normalement le superviseur : toutes les unités workers, leurs cgroups et tous leurs descendants doivent disparaître.
4. Envoyer SIGKILL au MainPID du superviseur : systemd doit constater l'unité superviseur inactive/failed et arrêter toutes les unités workers liées; aucun descendant ne doit survivre.
5. Tuer un worker indépendamment : son unité et ses descendants doivent disparaître sans affecter les autres workers.
6. Tester l'arrêt/reconnexion du gestionnaire utilisateur et les collisions/réutilisations de noms d'unités.
7. Archiver les rapports structurés, les propriétés systemd et les PID/cgroups observés. Un test simulé ou le probe service-owner actuel ne suffit pas.

### Statut
Décision d'architecture retenue pour le profil Linux service; prototype et preuves encore à réaliser. AUD-01 à AUD-06 restent ouverts. C9/C10 restent bloquants. Aucune intégration de production et aucun merge vers `main` à ce stade.


## Prototype de dépendance superviseur/worker — CI #569 — 15 décembre 2026

- Prototype ajouté : `benchmarks/s2_executions/systemd_supervisor_dependency_probe.py`. Il crée uniquement des unités transitoires et des processus de test portant des noms uniques; il ne modifie pas `Supervisor.spawn()` ni le code de production.
- Scénarios implémentés dans cette première version : arrêt normal du superviseur; SIGKILL du MainPID superviseur; SIGKILL du MainPID worker.
- Préconditions et observations : propriétés systemd lues par nom, `BindsTo`, `After`, MainPID superviseur, égalité bootstrap PID / worker PID après `execvpe()`, `KillMode=control-group`, `MemoryMax` / `memory.max`, ControlGroup et placement du worker et d'un enfant ayant créé une nouvelle session.
- CI #567 / run ID `49558141686` : échec Ubuntu au format Ruff; Windows annulé par la concurrence; PostgreSQL et diagnostic Linux réussis. Correctif de formatage appliqué.
- CI #568 / run ID `49558302700` : formatage réussi, mais Ruff check a signalé trois variables de chemins de marqueurs inutilisées; Ubuntu a échoué avant mypy/tests, Windows annulé par la concurrence, PostgreSQL et diagnostic Linux réussis. Variables inutilisées supprimées.
- Commit final de cette séquence : `b3e8fed132a1eab51b5abe34d9d62048be388a98`.
- CI #569 / run ID `49558436569` sur ce commit : **success, 4/4 jobs**. Ubuntu et Windows ont terminé Format, Ruff check, mypy, lint-imports, tests généraux et tests T-008 S2; PostgreSQL integration et diagnostic Linux ont réussi. https://github.com/Izahba80/SENSORIQ/actions/runs/49558436569.
- Diagnostic Linux #116 / run ID `49558436557` : succès, mais le workflow ne lance pas encore le nouveau `systemd_supervisor_dependency_probe.py`.

### Portée exacte et limites
- La CI valide le code du probe statiquement et sa compatibilité avec les suites; elle ne l'exécute pas sur Windows ni sur un gestionnaire systemd user réel.
- Le probe n'a pas encore été exécuté par l'utilisateur sur WSL2. Aucun résultat runtime de `BindsTo` / `After` n'est revendiqué.
- Cette première version teste un worker par instance superviseur; la propagation à plusieurs workers, l'arrêt/reconnexion du gestionnaire utilisateur et le comportement d'une politique de redémarrage du superviseur restent à tester.
- Les noms d'unités doivent être uniques par génération. La convention de conception est donc affinée : unité superviseur instanciée, par exemple `sensoriq-supervisor@<generation>.service`, et chaque worker dépend de l'instance exacte via `BindsTo=` + `After=`. Le nom fixe `sensoriq-supervisor.service` cité dans la première proposition est remplacé par cette convention afin d'éviter qu'un worker ancien se rattache à une nouvelle génération.
- `BindsTo=` + `After=` reste une hypothèse d'architecture documentée à prouver par l'exécution réelle du probe. C9/C10 ne sont pas clos.

### Prochaine étape
1. Synchroniser le commit `b3e8fed` dans WSL2.
2. Exécuter le nouveau probe avec le Python du projet; conserver le JSON complet et le dossier de diagnostic en cas d'échec.
3. Corriger tout défaut de comportement réel avant d'étendre le probe aux workers multiples et aux cas de redémarrage/arrêt du gestionnaire.
4. Seulement après ces preuves, concevoir l'intégration production et le watchdog cgroup.


## Validation runtime WSL2 — dépendance superviseur/worker systemd — 15 décembre 2026

Exécution utilisateur du probe `benchmarks/s2_executions/systemd_supervisor_dependency_probe.py` après synchronisation jusqu'au commit `9b17a61` :

- Résultat global : `status=AVAILABLE`, gestionnaire `user`.
- Arrêt normal : l'unité superviseur devient inactive; l'unité worker devient inactive; worker et enfant détaché (`start_new_session=True`) disparaissent.
- SIGKILL du MainPID superviseur : l'unité superviseur devient inactive; `BindsTo=+After=` entraîne l'inactivation de l'unité worker; worker et enfant détaché disparaissent.
- SIGKILL du worker : l'unité worker devient inactive; worker et enfant détaché disparaissent; le superviseur reste actif.
- Les trois scénarios confirment les propriétés attendues : MainPID superviseur conforme; MainPID worker = PID bootstrap = PID après `execvpe()`; `BindsTo` et `After` référencent l'instance exacte du superviseur; `KillMode=control-group`; cgroups worker/superviseur distincts; worker et enfant placés dans le cgroup worker; `MemoryMax=67108864` et `memory.max=67108864`.

### Portée et limites de la preuve

Cette exécution WSL2 est une preuve runtime réelle du contrat systemd dans le prototype, y compris la mort brutale du MainPID superviseur et la suppression d'un descendant détaché. Elle ne valide pas encore le chemin de production : `Supervisor.spawn()` n'utilise pas ces unités, le handle et le watchdog n'ont pas été adaptés, et les responsabilités PID/unité ne sont pas intégrées.

Le probe ne teste qu'un worker par instance superviseur. Il ne teste pas l'arrêt du gestionnaire `systemd --user`, les redémarrages/générations concurrentes, plusieurs workers simultanés, ni une politique `Restart=` de production. Ces cas restent à couvrir dans la suite de validation.

### Décision et suite

Le contrat de dépendance systemd du prototype est validé sous WSL2 pour les trois scénarios exécutés. Fermer uniquement le constat expérimental correspondant; ne pas fermer AUD-01 à AUD-06 ni les gates C9/C10 de production. Prochaine étape : revue en lecture seule du probe et cartographie du contrat d'intégration (identité superviseur, nom d'unité par génération, worker, PID après exec, cgroup, handle, arrêt et récupération), puis conception des tests d'intégration. Aucune modification de `Supervisor.spawn()` avant cette revue. Windows Job Object doit rester inchangé.

Aucun merge vers `main` : preuve prototype obtenue, intégration de production et validations restantes.


## Revue du contrat d'intégration après preuve WSL2 — lecture seule — 15 décembre 2026

La revue des modules `supervisor.py`, `confine.py`, `platform_ops.py`, `_posix.py`, `_win.py`, `worker.py`, `systemd_scope_bootstrap.py` et `limits.py` identifie les incompatibilités suivantes avec une intégration systemd :

1. `WorkerHandle` est actuellement fondé sur `subprocess.Popen`. `alive()`, `wait_all()`, `kill()`, la détection de décès et le watchdog dépendent de `Popen.poll()`, `Popen.wait()`, `Popen.pid` et de l'arbre psutil.
2. `confine.launch_confined()` impose un cycle création Popen → attachement par PID → vérification → reprise. C'est le contrat Windows Job Object (création suspendue) et POSIX process-group actuel; il ne représente pas une unité service lancée et possédée par systemd.
3. Le chemin Linux actuel `platform_ops.spawn()` utilise `start_new_session=True`; `Containment` conserve un PGID et tue avec `killpg`. Il ne peut pas être réutilisé comme preuve de confinement systemd.
4. `systemd_scope_bootstrap.py` valide un `.scope` et `memory.max`, mais le prototype validé utilise des unités `.service` transitoires avec `BindsTo`, `After` et `KillMode=control-group`. Le bootstrap actuel doit donc être réévalué et probablement remplacé/adapté pour le contrat service; ne pas le raccorder tel quel.
5. Le watchdog de production mesure encore une somme RSS psutil échantillonnée. Le futur backend systemd doit lire `memory.current` et `memory.max` du cgroup de l'unité worker.
6. `worker.py` installe actuellement `PR_SET_PDEATHSIG` si `--die-with-parent` est passé. Avec systemd comme propriétaire, il faut définir explicitement si cette protection est désactivée pour le profil service ou conservée comme défense en profondeur; ne pas laisser le parent implicite changer sans test.

### Contrat d'intégration à concevoir avant le code

- Introduire une abstraction de cycle de vie propre à la plateforme plutôt que forcer une unité systemd dans le contrat `Popen` de `confine.py`.
- Conserver le chemin Windows actuel : Popen suspendu → Job Object → vérification `IsProcessInJob` → reprise. Aucun changement Windows ne doit être requis pour l'intégration Linux.
- Sous Linux profil service : superviseur dans une unité systemd persistante propre à une génération; chaque worker dans une unité `.service` transitoire distincte, dépendant de l'instance exacte du superviseur.
- Le handle Linux doit référencer au minimum `unit_name`, génération, `MainPID`, cgroup, identité UUID du worker, chemins stats/log et état systemd. Il ne doit pas prétendre que le PID du client `systemd-run` est le PID du worker.
- La phase de démarrage doit échouer fermée : créer l'unité; attendre son état démarré; lire les propriétés nommées; confirmer `MainPID`, `ControlGroup`, `BindsTo`, `After`, `KillMode`, `MemoryMax`; confirmer via `/proc/<pid>/cgroup` que le vrai worker appartient au cgroup; ensuite seulement déclarer le worker prêt. Le protocole readiness existant peut contribuer à l'identification du pair, mais SO_PEERCRED seul ne prouve pas l'appartenance cgroup.
- `alive`, `wait`, `kill`, `close`, détection de mort et nettoyage doivent être définis par backend : interrogation/arrêt d'unité systemd sous Linux; API Job Object sous Windows.
- L'usage de `systemd-run` doit éviter les arguments shell et utiliser une liste d'arguments contrôlée; les noms d'unités doivent être uniques par génération et par worker.
- Définir la politique de redémarrage du superviseur avant d'activer `Restart=`; les workers d'une ancienne génération ne doivent jamais être réattachés accidentellement à une nouvelle instance.

Aucune modification du code de production n'a été effectuée dans cette revue. Prochaine étape : rédiger le contrat détaillé du handle/backend et le plan de tests unitaires + runtime, puis obtenir validation de cette conception avant implémentation. AUD-01 à AUD-06 et C9/C10 restent ouverts pour la production.


## Contrat backend systemd — document de conception — 15 décembre 2026

Document de référence ajouté : `docs/T008_SYSTEMD_BACKEND_CONTRACT.md` (commit `0239f17`). Il formalise la séparation du cycle de vie Windows Job Object et Linux systemd, l'identité génération/unité/UUID, le contrat sémantique du handle, la séquence de démarrage fail-closed, les opérations alive/wait/terminate/close, la lecture cgroup `memory.current`/`memory.max`, la politique PDEATHSIG et les tests requis.

Décision : ne pas exposer le Popen du client `systemd-run` comme Popen worker. Le backend systemd doit représenter une unité service et son MainPID/ControlGroup. Le backend Windows conserve son Popen et son Job Object. Le chemin POSIX par PGID reste un profil distinct, sans revendiquer l'équivalence cgroup.

Aucun code de production n'a été modifié. Le contrat doit être relu avant implémentation. Critères runtime supplémentaires non encore prouvés : plusieurs workers, concurrence, générations successives, arrêt du gestionnaire utilisateur et politique de redémarrage. AUD-01 à AUD-06 et C9/C10 production restent ouverts.


## Interface de cycle de vie des workers — 15 décembre 2026

Référence : HEAD `1aee5028fcbb93150af8aff5d04b5cf7c312e1d9`.

- Ajout de `benchmarks/s2_executions/lifecycle.py` : protocole `WorkerLifecycle` (PID, code de sortie, liveness, attente, terminaison, fermeture) et adaptateur `PopenWorkerLifecycle`.
- `WorkerHandle` porte maintenant le contrat de cycle de vie plutôt qu'un accès direct à `subprocess.Popen`.
- `Supervisor` utilise le contrat pour liveness, attente, arrêt, PID de surveillance et fermeture; `scenarios.py`, `stub_supervisor.py` et le test de confinement ont été migrés.
- Ajout de `tests/test_lifecycle.py` couvrant l'identité, l'attente, le code de sortie et la terminaison.
- La séquence actuelle de création reste inchangée : `confine.launch_confined()` lance toujours un Popen puis attache/vérifie le conteneur avant reprise. L'adaptateur Popen demeure donc le seul backend actif à ce stade.
- Le chemin Windows Job Object et le chemin POSIX restent les mécanismes de confinement actuels; aucun service systemd n'est encore démarré par `Supervisor.spawn()`.

### Corrections de validation
- CI #586 sur le commit intermédiaire `7accdd3` : échec Ruff car l'exception S603 était inutile et les assertions pytest déclenchaient S101. L'exception a été resserrée à S101 seulement.
- Le diagnostic Linux parent-death sur le commit `282e2fd` a révélé une référence oubliée à `handle.popen.pid` dans `stub_supervisor.py`; elle a été migrée vers `handle.lifecycle.pid`.
- Le test de confinement utilisait aussi directement `handle.popen.pid`; il a été migré.
- CI GitHub Actions run **#...**, ID `49562160403`, sur le HEAD `1aee502` : **success, 4/4 jobs** — Ubuntu, Windows, PostgreSQL integration et diagnostic Linux parent-death. Format, analyse statique, types, contrats, tests généraux et tests T-008 S2 ont réussi. https://github.com/Izahba80/SENSORIQ/actions/runs/49562160403.

### Portée et constats
- Cette étape supprime le couplage direct de `WorkerHandle` et du superviseur à l'API Popen pour les opérations de cycle de vie, mais ne fournit pas encore un backend systemd.
- `confine.launch_confined()` conserve son contrat Popen/attach/contains/resume. Son remplacement ou son adaptation pour systemd reste une étape distincte.
- AUD-01 à AUD-06 restent ouverts; C9/C10 de production restent bloquants. Aucun merge vers `main`.
- Prochaine étape : revue de tous les usages restants de l'interface, formalisation des transitions et erreurs du backend systemd, puis tests unitaires de contrat avant toute intégration runtime. Préserver les garanties Windows Job Object.


## Réconciliation de l'architecture systemd — 15 décembre 2026

- HEAD de code validé avant cette mise à jour documentaire : `0da73f4b5e0943667ff023c07f7432d8524ffe84`.
- CI run `49618356155` : succès, 4/4 jobs — Ubuntu, Windows, PostgreSQL integration et diagnostic Linux parent-death. Diagnostic séparé run `49618356375` : succès.
- Constat d'audit : ADR-0010 et l'ancien plan de tests décrivaient encore un chemin `.scope` avec launcher, alors que la décision d'architecture et le contrat backend retiennent des unités worker `.service` transitoires avec dépendances `BindsTo` / `After` vers une unité superviseur persistante.
- Correction documentaire : ADR-0010 et `docs/design/T-008-S2-systemd-test-plan.md` ont été réalignés sur le modèle `.service`; le modèle `.scope` est explicitement relégué au rang de prototype/diagnostic. Une coquille de notation `KillMode` du contrat a également été corrigée.
- Aucun code de production n'a été modifié dans cette étape. `WorkerLifecycle` reste un adaptateur Popen; aucun backend systemd n'est raccordé à `Supervisor.spawn()`.
- Prochaine étape : concevoir et tester le contrat de handle/états et un contrôleur systemd injectable (mocks déterministes), puis exécuter les preuves runtime multi-workers, générations, arrêt superviseur et mémoire cgroup avant intégration.
- AUD-01 à AUD-06 et C9/C10 restent ouverts; aucun merge vers `main`.


## Validation de la correction lifecycle et CI #— 15 décembre 2026

### Référence vérifiée
- Branche : `spike/t-008-s2-v2-review`.
- Commit code : `71e0e5752ff087d6919a817b395cc1cc5805d111`.
- Correction : migration de la dernière assertion obsolète `handle.containment.active_processes()` vers `handle.lifecycle.active_processes()` dans `benchmarks/s2_executions/tests/test_confinement.py`.
- CI principale, run ID `49632512189` : **success, 4/4 jobs** — `check (ubuntu-latest)`, `check (windows-latest)`, `PostgreSQL integration`, `T-008 Linux parent-death diagnostic`. Les étapes Format, analyse statique, Types, contrats d'architecture et tests T-008 S2 ont réussi sur Ubuntu et Windows. https://github.com/Izahba80/SENSORIQ/actions/runs/49632512189.
- Diagnostic strict parent-death, run ID `49632512196` : success. https://github.com/Izahba80/SENSORIQ/actions/runs/49632512196.

### État de l'abstraction lifecycle
- `WorkerLifecycle` porte PID, code retour, liveness, attente, terminaison, diagnostics d'appartenance/compte de processus, mesure mémoire et fermeture.
- `PopenWorkerLifecycle` reste l'adaptateur actif et encapsule `Popen` ainsi que l'objet de confinement existant.
- `WorkerHandle` expose désormais `lifecycle`; l'accès séparé `containment` a été retiré. Le dernier test de confinement a été migré vers cette API.
- Le superviseur délègue les opérations de cycle de vie au backend. Scénarios et doubles de test ont été adaptés; tests de contrat couvrent délégation de kill, fermeture et diagnostics.

### Limites non levées
- Aucun backend systemd de production n'est implémenté; le chemin actif reste Popen + confinement existant.
- Le watchdog utilise l'API mémoire de l'adaptateur Popen (RSS psutil); aucune lecture cgroup `memory.current` n'est intégrée.
- Les probes systemd restent séparés du chemin de production `Supervisor.spawn()`.
- AUD-01 à AUD-06 restent ouverts; C9/C10 de production restent bloquants. La CI verte ne ferme pas ces constats. Aucun merge vers `main`.

### Étape suivante
Concevoir un contrôleur systemd injectable (runner de commandes et lecteur cgroup abstraits), puis ajouter des tests unitaires déterministes pour création d'unité transitoire, validation des propriétés nommées, MainPID/ControlGroup, readiness, arrêt, attente, mesure mémoire et nettoyage fail-closed en cas d'échec partiel. Ne pas connecter ce backend à `Supervisor.spawn()` avant ces tests et les preuves runtime multi-workers/concurrence/générations/arrêt du gestionnaire/mémoire. Préserver le chemin Windows Job Object.


## Backend lifecycle systemd isolé — validation CI #49635796975 — 15 décembre 2026

### Référence vérifiée
- HEAD code : `bdf967fe50074acfaa1d45e1d39a827489adafa8`.
- CI run `49635796975` : **success, 4/4 jobs** — Ubuntu, Windows, PostgreSQL integration et diagnostic Linux parent-death. https://github.com/Izahba80/SENSORIQ/actions/runs/49635796975.
- Les contrôles Format, Ruff, Types, contrats d'architecture, tests généraux et tests T-008 S2 ont réussi sur Windows et Ubuntu.

### Évolutions livrées sur la branche
- `WorkerLifecycle` expose maintenant aussi les diagnostics backend-neutral `contains()`, `active_processes()` et `memory_usage_mb()`; `PopenWorkerLifecycle` conserve l'implémentation Popen + confinement existante.
- `WorkerHandle` délègue les opérations de cycle de vie à `lifecycle`; les consommateurs et tests concernés ont été migrés.
- Nouveau `benchmarks/s2_executions/systemd_lifecycle.py` : runner systemctl injectable et adaptateur `SystemdServiceWorkerLifecycle` pour une unité worker `.service`. Il lit les propriétés nommées, expose MainPID/état/code retour, attend un état terminal, demande l'arrêt via systemctl, vérifie l'appartenance PID/cgroup et lit `cgroup.procs` / `memory.current`.
- L'adaptateur exige maintenant le nom exact de l'unité superviseur et la limite mémoire attendue; pour une unité active, il appelle `validate_worker_properties()` et refuse un ControlGroup différent, un KillMode incorrect, une MemoryMax non conforme ou l'absence de `BindsTo` / `After` vers le superviseur attendu.
- Les tests `test_systemd_lifecycle.py` couvrent notamment l'arrêt via systemctl sans shell, la lecture cgroup/mémoire, les propriétés actives non sûres et le cas d'une unité terminale dont ControlGroup est libéré.

### Portée et limites
- Le backend systemd reste **isolé et non raccordé** à `Supervisor.spawn()`; aucun service worker systemd n'est encore créé par le chemin de production.
- La création/configuration de l'unité transitoire, la readiness complète, le nettoyage après échec de création et le cycle de vie de l'unité superviseur ne sont pas encore intégrés.
- Le watchdog actif utilise encore le backend Popen et son RSS psutil; la lecture `memory.current` du nouvel adaptateur n'est pas encore utilisée en production.
- Le chemin Windows Job Object reste préservé et passe les tests CI, mais aucun changement de confinement Windows n'est revendiqué.
- AUD-01 à AUD-06 restent ouverts; C9/C10 production restent bloquants. La CI verte valide le code et les workflows configurés, pas le raccordement production ni les scénarios runtime encore non exécutés.

### Prochaine étape
1. Compléter les tests du contrat commun lifecycle et les erreurs système (commande systemctl en échec, timeout, cgroup inaccessible, unité disparue).
2. Implémenter séparément le contrôleur de création/configuration de l'unité worker, avec arguments contrôlés, dépendances systemd et nettoyage fail-closed.
3. Prouver sous WSL2 plusieurs workers, concurrence, générations successives, arrêt du gestionnaire utilisateur et enforcement mémoire.
4. Seulement après ces preuves, concevoir le raccordement à `Supervisor.spawn()`, `WorkerHandle`, confinement et watchdog; préserver Windows Job Object.
5. Mettre à jour AUD-01 à AUD-06 et C9/C10 uniquement sur preuves directes du chemin de production.

Aucun merge vers `main` sans intégration production démontrée, CI verte sur le dernier commit, revue finale et accord explicite.


## Tests d'erreurs du backend lifecycle systemd — 15 décembre 2026

- Commit de tests : `61538b790f89c77c793c6021d566c6900e24242f`.
- Ajouts dans `test_systemd_lifecycle.py` : échec de `systemctl show`, expiration de `wait()`, liste `cgroup.procs` mal formée et compteur `memory.current` invalide.
- Le premier passage CI a signalé deux motifs pytest contenant des points non échappés (RUF043); les motifs ont été explicitement marqués comme expressions régulières brutes.
- CI run `49636772941` sur le commit corrigé : **success, 4/4 jobs** — Windows, Ubuntu, PostgreSQL et diagnostic Linux parent-death. Format, Ruff, Types, contrats et suites de tests réussis sur Windows et Ubuntu. https://github.com/Izahba80/SENSORIQ/actions/runs/49636772941.
- Cette étape augmente la couverture des erreurs locales de l'adaptateur; elle ne valide toujours pas la création d'unité worker, le nettoyage d'un démarrage partiel ni le raccordement à `Supervisor.spawn()`.
- AUD-01 à AUD-06 et C9/C10 production restent ouverts. Aucun merge vers `main`.

### Suite technique
1. Définir/implémenter le contrôleur de création de service worker transitoire, injecté et testable.
2. Valider les propriétés système après création, puis l'appartenance du MainPID et de ses descendants au cgroup.
3. En cas d'échec à toute étape, arrêter l'unité, attendre son état terminal et ne jamais publier de handle prêt.
4. Ajouter les tests de création, erreurs, timeout, arrêt et nettoyage avant intégration au superviseur.


## Contrôleur de création worker systemd — première tranche — 15 décembre 2026

### Référence et CI
- Commit de référence code : `0176e49c71f78b6eea3155b14fe59bc95f807032`.
- CI run `49638238292` : **success, 4/4 jobs** — Ubuntu, Windows, PostgreSQL et diagnostic Linux parent-death. Les étapes Format, Ruff, Types, contrats et tests T-008 S2 passent sur Windows et Ubuntu. https://github.com/Izahba80/SENSORIQ/actions/runs/49638238292.

### Livraison
- Nouveau `benchmarks/s2_executions/systemd_controller.py` : `SystemdWorkerController.start_worker()` démarre une unité transitoire `.service` avec `Type=exec`, `Restart=no`, `KillMode=control-group`, `MemoryMax`, `BindsTo` et `After`, sans shell.
- Le contrôleur exige un superviseur déjà actif; vérifie les propriétés worker systemd par nom, MainPID, ControlGroup distinct, présence du PID dans `cgroup.procs`, appartenance réelle via `/proc/<pid>/cgroup` et valeur noyau `memory.max`.
- Le handle `SystemdServiceWorkerLifecycle` n'est retourné qu'après validation de toutes les gates de readiness.
- En cas d'échec après création, le contrôleur demande l'arrêt de l'unité et attend un état terminal. Si le nettoyage échoue, l'erreur de démarrage et l'erreur de nettoyage sont toutes deux conservées.
- Nouveau `tests/test_systemd_controller.py` : démarrage validé, options systemd, refus de superviseur inactif, refus de propriétés non sûres, PID hors cgroup, échec de systemd-run et noms d'unité invalides.
- Les corrections Ruff format ont été faites à partir des diffs exacts de CI; la CI finale sur le commit indiqué est verte.

### Limites
- Le contrôleur est isolé et n'est pas raccordé à `Supervisor.spawn()`.
- Il ne crée pas l'unité superviseur; il suppose qu'elle est déjà active et que son ControlGroup est disponible.
- Aucun essai runtime WSL2 de ce nouveau contrôleur n'est encore attesté. Les tests CI utilisent un runner simulé et des fichiers cgroup temporaires.
- Les scénarios multi-workers, concurrence, générations successives, arrêt du gestionnaire utilisateur et enforcement mémoire runtime restent à tester.
- AUD-01 à AUD-06 et C9/C10 production restent ouverts; aucun merge vers `main`.

### Étape suivante
1. Construire un probe runtime WSL2 qui crée une unité superviseur de test, puis utilise le contrôleur réel pour lancer deux workers transitoires.
2. Vérifier propriétés systemd, cgroups distincts, PID réel, limites mémoire, arrêt isolé d'un worker et nettoyage des descendants.
3. Tester l'arrêt normal et SIGKILL du superviseur; les unités worker doivent devenir inactives et tous leurs descendants disparaître.
4. Tester les échecs de démarrage et le nettoyage résiduel avant toute intégration à `Supervisor.spawn()`.


## Probe runtime du contrôleur systemd — 15 décembre 2026

- Nouveau script : `benchmarks/s2_executions/systemd_controller_runtime_probe.py`.
- Le probe démarre une unité superviseur temporaire, puis deux workers via le nouveau `SystemdWorkerController`; chaque worker démarre un enfant détaché dans une nouvelle session.
- Vérifications intégrées : PID réel/MainPID, ControlGroup, compte de processus, appartenance de l'enfant, mémoire cgroup, arrêt isolé du worker A sans affecter B, puis SIGKILL du superviseur et disparition de l'unité worker B, du worker et de l'enfant.
- Le probe utilise uniquement des noms d'unités uniques et des fichiers temporaires; il ne modifie pas la configuration systemd globale.
- Commit code : `83da9c40ec3e3347ac37c5a744ba42f87bbf4b1b`.
- CI run `49639196406` : **success, 4/4 jobs** — Ubuntu, Windows, PostgreSQL et diagnostic Linux parent-death. Format, Ruff, Types, contrats et tests T-008 S2 réussis sur les deux plateformes. https://github.com/Izahba80/SENSORIQ/actions/runs/49639196406.

### Limite de validation
Le probe est ajouté et compilé/analysé par la CI, mais **il n'a pas encore été exécuté sur WSL2**. Aucune preuve runtime du contrôleur ne doit être revendiquée avant réception du JSON `SYSTEMD_WORKER_CONTROLLER_PROBE`.

### Étape immédiate
1. Synchroniser la branche dans WSL2.
2. Exécuter le probe runtime sans lancer d'autres expériences systemd en parallèle.
3. Transmettre le rapport JSON complet et, si le statut est `FAILED`, conserver le dossier de diagnostic indiqué.
4. Analyser chaque contrôle avant toute correction ou intégration au superviseur.

AUD-01 à AUD-06 et C9/C10 production restent ouverts; aucun merge vers `main`.


## Preuve runtime réelle du contrôleur systemd — WSL2 — 15 décembre 2026

### Exécution observée par l'utilisateur
- Commit exécuté : `79dd2e163de4fbcce96bdafac200f81f9ae5b6cf`.
- Commande : `uv run python benchmarks/s2_executions/systemd_controller_runtime_probe.py`.
- Résultat : `status=AVAILABLE`, code de sortie 0.
- Gestionnaire : systemd utilisateur.
- Unité superviseur : `sensoriq-controller-supervisor-4990-ffd0de9156.service`, MainPID 4993, état active/running pendant le test.
- Worker A : MainPID/handle PID 4998; enfant 5003; deux processus dans le cgroup; enfant confirmé dans le cgroup; mesure memory.current 8.74609375 Mio.
- Worker B : MainPID/handle PID 5002; enfant 5004; deux processus dans le cgroup; enfant confirmé dans le cgroup; mesure memory.current 8.57421875 Mio.
- Les ControlGroup A et B sont distincts.
- Arrêt du worker A : unité, processus et enfant disparus; worker B et son enfant sont restés actifs.
- SIGKILL du MainPID superviseur : l'unité superviseur est devenue inactive; l'unité worker B, son MainPID et son enfant ont disparu.
- La sortie indique explicitement `worker_b_stopped_after_supervisor_sigkill=true`, `worker_b_gone=true`, `worker_b_child_gone=true`.

### Conclusion limitée
Le contrôleur `SystemdWorkerController` a réussi un test runtime réel avec deux workers simultanés, isolation d'arrêt d'un worker, descendants détachés et nettoyage après SIGKILL du superviseur. C'est une preuve runtime WSL2 positive pour ce scénario.

Ce test ne démontre pas encore :
- arrêt normal du superviseur avec plusieurs workers dans le même essai;
- SIGKILL d'un worker avec descendants tout en préservant l'autre;
- création concurrente et générations successives;
- enforcement effectif de MemoryMax sous dépassement;
- intégration réelle du contrôleur dans `Supervisor.spawn()`;
- disponibilité/arrêt du gestionnaire systemd utilisateur et comportement de session;
- readiness authentifiée de bout en bout du worker applicatif.

### Décision de revue
Ne pas raccorder encore le backend à `Supervisor.spawn()`. Étape suivante : étendre les tests runtime pour couvrir les transitions et l'enforcement mémoire manquants, puis établir un contrat d'intégration qui démarre aussi l'unité superviseur de production. Le backend Popen/Windows Job Object reste inchangé.

AUD-01 à AUD-06 et C9/C10 restent ouverts. Aucun merge vers `main`.


## Readiness — migration du contrat vers les unités .service — 15 décembre 2026

- CI du commit documentaire précédent `d49fe1eb8b767bc34602ae1f6a5b38e30a35a494` : **success, 4/4 jobs** (Windows, Ubuntu, PostgreSQL, diagnostic Linux parent-death), run `49641711091`.
- L'inspection a confirmé que le codec readiness attendait encore un champ `scope_unit` et un nom `.scope`, incompatibles avec le backend désormais fondé sur des unités worker `.service`.
- Le protocole est porté à la version 2 et le champ devient `worker_unit`; validation stricte des noms `.service` et authentification instance/jeton/PID conservées.
- Cette étape ne raccorde toujours pas le codec au contrôleur : la vérification de l'appartenance du PID pair au ControlGroup worker doit être faite au point d'intégration, en plus de SO_PEERCRED.
- Les tests de codec et transport doivent confirmer le nouveau contrat. La preuve runtime WSL2 antérieure reste limitée aux comportements explicitement consignés plus haut.

### Décision
Aucun branchement à `Supervisor.spawn()` à ce stade. La prochaine étape est de concevoir et tester l'orchestration du handshake applicatif : jeton à usage unique, identité de l'unité `.service`, PID authentifié par le noyau et vérification du PID pair dans le cgroup exact du worker. Windows conserve son backend Popen/Job Object.


## READINESS-07 — liaison PID noyau / MainPID / cgroup systemd — 15 décembre 2026

- HEAD code : `2032f47099968d44d463a5a7a1e2c5c041a3ecff`.
- CI précédente sur `152a97a0eedacd2c6215f131a6f7880a0d3232c6` : succès 4/4 (Ubuntu, Windows, PostgreSQL, diagnostic Linux parent-death); diagnostic strict complémentaire réussi.
- Le protocole readiness v2 transmet maintenant `worker_unit` avec suffixe `.service`, et lie déjà le PID déclaré au PID noyau fourni par `SO_PEERCRED`.
- Nouveau module isolé `readiness_systemd.py` : `authenticate_systemd_readiness()` exige en plus l'unité attendue, un lifecycle actif, l'égalité entre le PID du pair et le MainPID systemd, et l'appartenance de ce PID au cgroup du worker.
- Nouveaux tests déterministes : chemin valide, unité différente, worker inactif, MainPID différent, PID hors cgroup. Les fichiers ont été poussés sur la branche; **aucun résultat CI n'est encore revendiqué pour ce HEAD**.
- Cette liaison est une brique d'authentification testée par doubles; elle n'est pas raccordée au serveur readiness de production ni à `Supervisor.spawn()`.
- Les appels `alive()`, `pid` et `contains()` constituent des observations successives; le contrôle réduit la fenêtre de course mais ne remplace pas un protocole de démarrage atomique ni la propriété de l'unité.
- AUD-01 à AUD-06 et C9/C10 restent ouverts. Backend Windows Job Object inchangé. Aucun merge vers `main`.

### Étape suivante
1. Laisser passer la CI sur le HEAD `2032f470` et corriger tout échec.
2. Ajouter un test d'intégration Linux réel qui relie `UnixReadinessServer.receive()`, le décodage et `authenticate_systemd_readiness()` à un worker appartenant réellement à une unité transitoire.
3. Étendre le probe runtime aux cas encore manquants : arrêt normal du superviseur avec plusieurs workers, SIGKILL d'un worker sans affecter l'autre, générations successives et enforcement MemoryMax via `memory.events`.
4. Maintenir le raccordement à `Supervisor.spawn()` bloqué jusqu'à la preuve de la chaîne complète et des gates C9/C10.


## Correctif CI READINESS-07 — 15 décembre 2026

- CI run `49648306255` sur HEAD `0654e6b6` : **failure** dans l'étape `Analyse statique` sur Ubuntu et Windows.
- Les deux plateformes signalent cinq constats Ruff dans `tests/test_readiness_systemd.py` : imports I001, deux S106 sur la chaîne de jeton de test et deux S101 sur des assertions Python.
- Le diagnostic Linux parent-death et l'intégration PostgreSQL ont réussi; l'échec ne vient donc pas de ces deux jobs.
- Correctif poussé : commit `40b8e6cc1eb391af67e70570db1530229e9677a6`. Il utilise une constante de fixture pour le jeton et remplace les assertions par un échec pytest explicite. L'ordre des imports est aligné sur Ruff.
- **Validation du correctif en attente** : aucune réussite CI n'est revendiquée pour ce commit.


## Correctif CI READINESS-07 — I001 résiduel — 15 décembre 2026

- CI run `49648871792` (code `40b8e6cc`) puis run `49648913471` (HEAD documentaire `60c31b51`) : Ubuntu et Windows échouent tous deux sur la même règle Ruff `I001` dans `tests/test_readiness_systemd.py`; PostgreSQL et le diagnostic Linux parent-death réussissent.
- Le journal Ruff 0.17.6 montre que le bloc `import pytest` et les imports `benchmarks...` doivent appartenir au même groupe, sans ligne vide intermédiaire. Les autres contrôles de lint frontend et le build web réussissent.
- Correctif appliqué directement sur la branche dans le commit `cb5a8dcd1329808294b077d0030707a94766a73b` : suppression de la ligne vide séparant ces imports. Aucune logique de test ou de production modifiée.
- La nouvelle CI doit confirmer que Ruff passe sur Ubuntu et Windows, puis que les quatre jobs sont verts sur le HEAD courant. Le correctif n'est pas encore déclaré validé.
- AUD-01 à AUD-06 et C9/C10 restent ouverts; aucun raccordement production ni merge vers `main`.


## Correction du test readiness PID — 15 décembre 2026

- CI run `49650008256` sur le HEAD `a8c20072` : échec Windows et Ubuntu dans le même test, après réussite de Ruff et des autres contrôles; 1 test échoué par plateforme. PostgreSQL et le diagnostic Linux parent-death réussissent.
- Cause : le test `test_rejects_kernel_peer_pid_that_differs_from_declared_pid` utilisait `frame(pid=4243)`, ce qui modifiait à la fois le PID déclaré et le PID noyau simulé. Le test exerçait donc le refus MainPID/cgroup, pas le refus d'incohérence entre PID déclaré et PID du pair.
- Correction : le payload déclare désormais PID 4243 tandis que `PeerCredentials` rapporte PID 4242. Le test couvre réellement `decode_message_from_peer()` et attend le refus `PID worker déclaré différent du PID réel du pair`.
- Commit correctif : `3a6aebc94a13655c5e91850debd464ddc86a1019`. La CI complète de cette révision reste à exécuter/valider.
- Aucun code de production modifié. AUD-01 à AUD-06 et C9/C10 restent ouverts; aucun merge vers `main`.


## Passation — probe runtime readiness systemd end-to-end — 15 décembre 2026

- CI précédente confirmée sur le HEAD documentaire `0d01be529c410ec77e1802222234606b13cbb7f6` : **success, 4/4 jobs** — Ubuntu, Windows, PostgreSQL et diagnostic Linux parent-death (run `49651077890`).
- Nouveau probe ajouté : `benchmarks/s2_executions/systemd_readiness_runtime_probe.py`.
- Le probe démarre une unité superviseur user systemd temporaire, crée un serveur readiness Unix privé, puis lance un worker via `SystemdWorkerController`.
- Le worker envoie une trame contenant instance, jeton, PID et nom d'unité. Le superviseur vérifie le PID kernel `SO_PEERCRED`, le MainPID systemd, l'état actif, l'unité attendue et l'appartenance au cgroup avec `authenticate_systemd_readiness()`.
- Le probe arrête ensuite le worker et le superviseur et vérifie leur terminaison. Les unités et fichiers sont temporaires; en cas d'échec, le dossier de diagnostic est conservé.
- **Statut de preuve : probe ajouté, exécution WSL2 non encore effectuée.** La CI du nouveau commit doit être verte avant l'exécution réelle.

### Commande WSL2 après CI verte

```bash
cd ~/SENSORIQ_T008_LINUX
git pull --ff-only origin spike/t-008-s2-v2-review
uv run python benchmarks/s2_executions/systemd_readiness_runtime_probe.py
```

Transmettre la sortie complète `SYSTEMD_READINESS_RUNTIME_PROBE`. Ne pas supprimer un dossier de diagnostic si le statut est `FAILED`.

### Limites restantes

- Ce probe valide le transport et l'authentification readiness en runtime, mais ne branche toujours pas systemd dans `Supervisor.spawn()`.
- Les tests runtime manquants restent : arrêt normal du superviseur avec plusieurs workers, SIGKILL d'un worker avec survie de l'autre, générations successives et enforcement réel de `MemoryMax` via `memory.events`.
- La propriété et l'installation du superviseur de production restent à concevoir.
- Le backend Windows Job Object et le chemin Popen actif doivent rester inchangés jusqu'à la décision d'intégration.
- AUD-01 à AUD-06 et C9/C10 restent ouverts. Aucun merge vers `main`.


### Correction CI — formatage du probe readiness — 15 décembre 2026

- Run `49652527296` : Windows et Ubuntu échouaient uniquement à l'étape `ruff format --check`, sur la ligne 289 de `systemd_readiness_runtime_probe.py`. Les deux environnements signalaient exactement le même reformatage.
- Les contrôles frontend (lint/build), PostgreSQL et diagnostic Linux étaient réussis.
- Correction appliquée directement sur la branche dans le commit `d07c6894319e70a9a13e569510ae9a2ad7a8c607` : expression lambda remise au format Ruff. Aucun changement fonctionnel.
- À confirmer : nouvelle CI sur le dernier HEAD. Ne pas lancer le probe runtime tant que Windows et Ubuntu ne sont pas verts.


### Correctif CI — imports inutilisés du probe readiness — 15 décembre 2026

- CI run `49653775593` sur le HEAD documentaire `305b061a` : échec Windows et Ubuntu à l'étape `ruff check`; PostgreSQL et le diagnostic Linux parent-death réussissent.
- Les trois erreurs sont des imports inutilisés (`signal`, `ReadinessMessage`, `encode_message`) dans `systemd_readiness_runtime_probe.py`. Les deux plateformes signalent les mêmes constats; le formatage passe (138 fichiers).
- Correctif appliqué sur la branche dans le commit `827720a99a182317c0b88a92bb892ca191ad44e8` : suppression des trois imports non utilisés. Aucune logique fonctionnelle modifiée.
- Nouvelle CI requise sur ce commit. Ne pas exécuter le probe WSL2 avant validation des quatre jobs.


## Résultat runtime — readiness systemd end-to-end — 15 décembre 2026

- Exécution utilisateur confirmée sous WSL2 sur HEAD `193e353` : `uv run python benchmarks/s2_executions/systemd_readiness_runtime_probe.py`.
- Résultat : `status=AVAILABLE`, code de sortie 0, `readiness_authenticated=true`.
- Le PID kernel reçu par `SO_PEERCRED` (5253) correspond au MainPID systemd et au PID du worker.
- Le jeton, l'identifiant de tentative et le nom de l'unité `.service` ont été authentifiés; l'appartenance au ControlGroup a été confirmée.
- Le worker et le superviseur temporaire ont tous deux été arrêtés et leur terminaison constatée.
- Mesure observée via `memory.current` : 3.4921875 MiB.
- Cette preuve valide le transport et l'authentification readiness runtime sur WSL2, mais ne constitue pas le branchement au `Supervisor.spawn()` de production.

### Prochaines preuves runtime avant intégration

1. Arrêt normal du superviseur avec plusieurs workers actifs et descendants.
2. SIGKILL d'un worker A et de son enfant, en vérifiant que worker B et son enfant survivent.
3. Générations successives : unités distinctes, absence de collision et nettoyage complet.
4. Enforcement réel de `MemoryMax` sur une unité de stress isolée, avec lecture de `memory.events` et état terminal.
5. Vérifier le nettoyage fail-closed après échec partiel; ne pas raccorder au superviseur de production avant revue de ces preuves.

AUD-01 à AUD-06 et C9/C10 restent ouverts. Aucun merge vers `main`.


## Correction CI — probe SIGKILL worker — 15 décembre 2026

- Run CI `49657620705` : Ubuntu et Windows ont échoué uniquement à l'étape `ruff format --check`, sur trois expressions lambda de `systemd_worker_sigkill_runtime_probe.py`.
- PostgreSQL et le diagnostic Linux parent-death ont réussi.
- Correctif de formatage appliqué sur la branche dans le commit `8cbe84a5f7427079ed2ee48d7b0e94639e06b000`; aucune logique fonctionnelle modifiée.
- Nouvelle CI requise sur le commit correctif avant toute exécution WSL2 du nouveau probe.


## Résultat runtime — isolation SIGKILL et arrêt superviseur — 15 décembre 2026

- Exécution utilisateur confirmée sous WSL2 sur le commit `2be0cfd` : `uv run python benchmarks/s2_executions/systemd_worker_sigkill_runtime_probe.py`.
- Résultat : `status=AVAILABLE`, code de sortie 0.
- SIGKILL du worker A : unité inactive, processus A disparu et enfant détaché disparu.
- Isolation confirmée : worker B et son enfant sont restés actifs après la mort du worker A.
- Une deuxième génération a démarré dans un cgroup distinct et s'est arrêtée avec son enfant.
- Arrêt normal du superviseur : unité superviseur inactive, worker B arrêté et enfant disparu.
- Cette preuve valide le comportement du contrôleur systemd isolé sous WSL2. Elle ne démontre pas encore le branchement de ce contrôleur dans `Supervisor.spawn()`.

### Étape suivante — enforcement MemoryMax

- Ajout du probe `benchmarks/s2_executions/systemd_memory_max_runtime_probe.py` dans le commit `6c62437f97cbf5b4539a3dc3da5d4c358b8fc9a2`.
- Il lance un worker dans un service temporaire limité à 64 MiB, tente de toucher 128 MiB, puis vérifie `memory.events` (`oom`, `oom_kill`) et le résultat systemd `Result=oom-kill`.
- Le probe n'est pas encore validé par CI ni exécuté sous WSL2. Attendre la CI complète verte avant son exécution.
- En cas d'échec, conserver le dossier de diagnostic indiqué; ne pas conclure que MemoryMax est effectif sans événement OOM et état terminal concordants.

AUD-01 à AUD-06 et C9/C10 restent ouverts. Aucun raccordement production ni merge vers `main`.


## Correctif Ruff — probe MemoryMax — 15 décembre 2026

- CI #49660532387 : Windows et Ubuntu ont échoué uniquement à l'étape `ruff format --check`, sur la ligne 216 de `benchmarks/s2_executions/systemd_memory_max_runtime_probe.py`.
- PostgreSQL integration et T-008 Linux parent-death diagnostic ont réussi; l'interface a passé audit, lint et build.
- Correctif ciblé appliqué sur la branche : commit `40be0de1777d17016985270e6559fd2d5a2c9ae3`, formatage de l'expression conditionnelle selon Ruff 0.17.6.
- La CI complète doit être relancée et confirmée verte avant l'exécution du probe MemoryMax. Aucun test Python après Format n'a été exécuté dans la CI échouée.


## MemoryMax probe — correction de la fenêtre d'observation

Le diagnostic WSL2 du probe MemoryMax a confirmé que le worker allouait et touchait bien 128 MiB, mais le probe quittait sa boucle dès que le marqueur `allocation_completed` apparaissait. Cette sortie anticipée ne laissait pas à systemd/cgroup v2 le temps d'enregistrer un éventuel OOM kill. Le probe a été corrigé pour continuer la surveillance jusqu'à l'observation d'`oom_kill`, à l'arrêt du worker ou à l'expiration du délai. Le chemin d'échec arrête maintenant explicitement les unités et relève l'état réel du superviseur avant d'émettre le rapport. Cette correction est en attente de CI puis d'une nouvelle exécution WSL2 ; aucune preuve d'application effective de MemoryMax par OOM kill n'est encore acquise.


## Diagnostic WSL2 — enforcement MemoryMax et correction du critère — 15 décembre 2026

- HEAD testé par l'utilisateur : `b74e42d229711782ffbf43c5bd056a34341b40f5`.
- Résultat brut : `memory.max=67108864` (64 MiB); `memory.events.max=1149`; `memory.events.oom=1`; `memory.events.oom_kill=0`.
- L'unité worker a terminé avec `ActiveState=failed`, `Result=oom-kill`, `ExecMainStatus=9`. Le superviseur a été arrêté (`supervisor_stopped=true`).
- Le probe déclarait à tort cet essai en échec parce qu'il exigeait exclusivement un incrément du compteur `memory.events.oom_kill`, sans accepter la corroboration `memory.events.oom > baseline` + `systemd Result=oom-kill`.
- Correction code : commit `6ef1e1f1197de3e80a6f3de59570fc939220714f`. Le critère exige maintenant un état terminal et `Result=oom-kill` de systemd, plus un incrément cgroup de `oom` ou `oom_kill`. Un événement OOM sans confirmation systemd est refusé; un résultat systemd sans preuve cgroup est également refusé.
- Tests unitaires ajoutés : `tests/test_systemd_memory_max_runtime_probe.py` (commit `d67881a1e84ca8f986e367afdc790b9be08a55df`) : cas positif corroboré et deux cas négatifs.
- CI du HEAD précédent `b74e42d` : run `49662225418`, **success**. Cette CI ne couvre pas les deux commits correctifs ultérieurs.
- Statut actuel : l'enforcement MemoryMax est fortement corroboré par l'exécution WSL2, mais le probe corrigé et ses tests doivent encore passer CI puis être réexécutés sous WSL2.
- Aucun raccordement à `Supervisor.spawn()`; AUD-01 à AUD-06 et C9/C10 production restent ouverts. Aucun merge vers `main`.


## CI #702 — correction Ruff S101 — 15 décembre 2026

- HEAD CI testé : `1fb719f183ccad023d8ef9b3b1ec19aa3386ec67`, run `49665152807`, conclusion `failure`.
- Windows et Ubuntu ont échoué à `ruff check`, règle `S101`, sur trois `assert` dans `benchmarks/s2_executions/tests/test_systemd_memory_max_runtime_probe.py` (lignes 11, 19 et 27). Les étapes formatage, audit/lint/build web ont réussi sur les deux plateformes.
- PostgreSQL integration et T-008 Linux parent-death diagnostic : succès. Types, contrats et tests Python ont été ignorés après l'échec de l'analyse statique.
- Correctif direct : commit `ac91391a697178907c6242d3b03c8c4f334d60bb`; les trois assertions ont été remplacées par les méthodes `unittest.TestCase.assertTrue/assertFalse`, sans modifier le critère fonctionnel.
- Validation en attente : nouvelle CI complète sur ce commit, puis tests ciblés et réexécution du probe WSL2. Aucun raccordement production ni merge vers `main`.


## CI #703 — correction format Ruff — 15 décembre 2026

- Run `49666188194`, commit `ac91391a697178907c6242d3b03c8c4f334d60bb` : Windows et Ubuntu échouent à `ruff format --check`, uniquement sur trois appels `assertTrue/assertFalse` du test MemoryMax (lignes 18, 25 et 32). La règle S101 est donc corrigée; c'est désormais uniquement un écart de formatage.
- PostgreSQL integration et T-008 Linux parent-death diagnostic : succès. Audit npm, lint frontend et build frontend : succès sur Windows et Ubuntu.
- Correctif de format appliqué directement : commit `7aef867fb67dfee5c9c95239ebf54ff8779a8b0c`. Nouvelle CI complète requise; analyse statique et tests Python n'ont pas encore été exécutés sur ce HEAD.



## Validation runtime — enforcement MemoryMax et swap désactivé — 16 décembre 2026

- HEAD testé par l'utilisateur sous WSL2 : `180bc700735b7e771dab11ddc6338e959fd89ca9` (`180bc70`), branche `spike/t-008-s2-v2-review`; `git status --short` était vide.
- Sonde exécutée : `uv run python benchmarks/s2_executions/systemd_memory_max_runtime_probe.py`; résultat `status=AVAILABLE`.
- La limite effective du worker est vérifiée à `MemoryMax=67108864` octets (64 MiB) et `MemorySwapMax=0`; le fichier cgroup `memory.swap.max` confirme également zéro swap.
- Le worker tente une allocation/touche mémoire de 128 MiB. Le marqueur indique `allocation_started=true` et `allocation_completed=false`, donc l'allocation a été interrompue.
- systemd confirme l'état terminal `ActiveState=failed`, `Result=oom-kill`, `ExecMainStatus=9`; le rapport expose `systemd_oom_kill_confirmed=true` et `worker_terminated_by_memory_limit=true`.
- Le superviseur de test est arrêté (`supervisor_stopped=true`).
- Les compteurs `memory.events` avant/après restent à zéro et `ControlGroup` est vide dans les propriétés terminales : le cgroup a disparu après la terminaison. La sonde s'appuie donc sur les limites vérifiées, le marqueur d'allocation interrompue et la confirmation systemd; elle ne prétend pas avoir observé un incrément de compteur cgroup.
- Conclusion : enforcement runtime de la limite mémoire avec swap désactivé démontré dans cet environnement WSL2/systemd. Ne pas extrapoler à toutes les distributions Linux ou configurations systemd.

### Validation CI associée

- Commit code testé : `180bc700735b7e771dab11ddc6338e959fd89ca9`.
- CI #734, run ID `49819913081` : succès, 4/4 jobs (Windows, Ubuntu, intégration PostgreSQL, diagnostic Linux T-008).
- Diagnostic parent-death #218, run ID `49819913086` : succès.
- Cette validation couvre la CI configurée et la sonde runtime WSL2 ci-dessus; elle ne ferme pas les constats architecturaux AUD-01 à AUD-06 ni les gates C9/C10.

### Portée et limites maintenues

- Le contrôleur systemd reste un prototype isolé. `Supervisor.spawn()` utilise toujours le chemin Popen/containment actuel; aucun branchement systemd de production n'est attesté.
- AUD-01 à AUD-06 et C9/C10 restent ouverts. Aucun merge vers `main` ni intégration production n'est autorisé par cette preuve seule.


## Audit C1 — backend systemd / readiness / cgroup — 20 décembre 2026

### Référence auditée
- Branche : `fix/t008-adr007-controlled-integration`.
- HEAD examiné : `2b4f036a2d6acf2e0a5cd2c76f6d841396b963b7`.
- Revue en lecture seule ; aucun code d'exécution ou de confinement modifié.
- CI de ce HEAD : run `50644220017`, succès 4/4 (Windows, Ubuntu, PostgreSQL, diagnostic Linux parent-death). Cette CI ne lance pas les probes runtime systemd utilisateur.

### Composants présents
- `systemd_controller.py` : création d'un service worker transient `.service` via `systemd-run --user`, propriétés vérifiées par nom, MainPID/ControlGroup contrôlés, MemoryMax et MemorySwapMax validés, arrêt sur démarrage partiel.
- `systemd_lifecycle.py` : adaptateur de cycle de vie basé sur systemd et lecture de `memory.current`.
- `systemd_properties.py` : parseur strict des propriétés systemd.
- `readiness.py`, `readiness_transport.py`, `readiness_systemd.py` : trame bornée, SO_PEERCRED et vérification du PID, de l'unité et du cgroup.
- Tests unitaires avec runner systemd simulé et chemins cgroup/proc temporaires.

### Preuves runtime WSL2 documentées — prototype seulement
- `systemd_supervisor_dependency_probe.py` : résultat utilisateur `status=AVAILABLE`; arrêt normal, SIGKILL du MainPID superviseur et SIGKILL du worker ont supprimé les workers/enfants détachés. Limite : un worker par superviseur de test.
- `systemd_controller_runtime_probe.py` : résultat utilisateur `status=AVAILABLE`; deux workers dans des ControlGroup distincts, arrêt indépendant de A laissant B actif, puis SIGKILL du superviseur supprimant B et son enfant; `memory.current` observé.
- `systemd_readiness_runtime_probe.py` : résultat utilisateur `status=AVAILABLE`, `readiness_authenticated=true`; SO_PEERCRED, MainPID systemd, PID déclaré, unité et cgroup concordants.
- `systemd_worker_sigkill_runtime_probe.py` : résultat utilisateur `status=AVAILABLE`; arrêt isolé de A, survie de B, générations/cgroups distincts et arrêt normal du superviseur de test.
- `systemd_memory_max_runtime_probe.py` : résultat utilisateur `status=AVAILABLE`; MemoryMax 64 MiB, MemorySwapMax 0 et allocation de 128 MiB interrompue avec `Result=oom-kill`. Les compteurs memory.events ne persistent pas dans le rapport final car le cgroup a été supprimé.
- Ces résultats sont des expériences runtime WSL2 indépendantes. Aucun ne traverse le vrai `Supervisor.spawn()`, `WorkerHandle` ni le watchdog de production.

### Constats C1 restant ouverts

| Réf. | Constat vérifié | Conséquence |
|---|---|---|
| C1-01 / AUD-01 | `WorkerHandle` ne porte pas encore la génération systemd ni le nom d'unité; `Supervisor` n'alloue pas d'identifiant de génération durable. Le controller reçoit `supervisor_unit` et `unit_name` de son appelant. | Identité superviseur/génération/worker et persistance des unités non intégrées. |
| C1-02 / AUD-02 | `Supervisor.spawn()` construit encore une commande Popen et utilise `confine.launch_confined()`; aucun service superviseur persistant n'est créé par le produit. | Le controller systemd ne peut pas être activé par le chemin de production. |
| C1-03 / AUD-03 | `SystemdServiceWorkerLifecycle.memory_usage_mb()` lit `memory.current`, mais le watchdog actif utilise toujours le backend Popen/psutil. | Pas de surveillance cgroup dans le chemin actif. |
| C1-04 / AUD-04 | Les tests du controller et du lifecycle utilisent FakeRunner et un faux système de fichiers cgroup/proc. Les probes WSL2 prouvent des contrats système isolés, pas la chaîne de production. | Les tests simulés et les probes ne ferment pas l'acceptation end-to-end production. |
| C1-05 / AUD-05 | Le prototype BindsTo/After est validé, mais aucune unité systemd persistante ne représente le vrai superviseur SensorIQ; les liens de propriété et générations ne sont pas gérés par `Supervisor`. | C9/C10 de production restent bloquants. |
| C1-06 / AUD-06 | `confine.launch_confined()` exige Popen → attach → contains → resume; le controller systemd lance une unité et ne retourne pas le Popen client comme worker. | Il faut une stratégie backend distincte, pas adapter artificiellement le PID systemd-run. |

### Défauts de contrat à corriger avant tout raccordement

1. `WorkerLifecycle` exige `wait_for_empty(timeout)`, appelé par `Supervisor.kill()`, `wait_all()` et `close()`. `SystemdServiceWorkerLifecycle` ne l'implémente pas : il ne satisfait donc pas le protocole utilisé par le superviseur.
2. `SystemdServiceWorkerLifecycle.alive()` ne retourne vrai que pour ActiveState=active et SubState running/start, alors que `returncode` considère aussi activating/deactivating comme non terminaux. Ces états doivent avoir une sémantique cohérente avant la récupération des réservations.
3. `active_processes()` retourne zéro si `cgroup.procs` est absent; il faut lier ce résultat à l'état terminal systemd et à la preuve de destruction du cgroup afin de ne pas assimiler une erreur/absence inattendue à une vidange prouvée.
4. `close()` est actuellement un no-op sans garde d'état. Il doit être défini par rapport au contrat : ne pas oublier une unité active, et ne libérer les ressources locales qu'après confirmation du terminal/empty.
5. `SystemdWorkerController._cleanup_failed_start()` attend ActiveState inactive/failed mais ne vérifie pas explicitement que le cgroup worker est vide après un échec post-création.
6. `SystemdWorkerController.start_worker()` retourne après validation des propriétés systemd et du cgroup. Il n'appelle pas `authenticate_systemd_readiness()`; le readiness applicatif authentifié existe, mais reste hors du démarrage controller.
7. `SystemdServiceWorkerLifecycle.wait(timeout=None)` applique un délai par défaut de `command_timeout`, contrairement à l'attente sans borne du backend Popen. La sémantique doit être unifiée ou explicitement documentée/testée.
8. Le workflow CI parent-death n'exécute pas les probes runtime systemd utilisateur controller/readiness/dependency/MemoryMax; il exécute le cgroup probe et le scénario parent_death. L'étape KillMode utilise un service `sudo` avec `continue-on-error: true`, et n'est pas une gate systemd --user équivalente.

### Ordre de traitement recommandé
1. Aligner `SystemdServiceWorkerLifecycle` sur le protocole `WorkerLifecycle`: wait_for_empty, états actifs/transitoires/terminaux, empty fail-closed et close protégé; tests de contrat commun.
2. Vérifier le nettoyage post-échec du controller, y compris terminal systemd ET cgroup vide.
3. Intégrer l'authentification readiness après vérification systemd/cgroup et avant publication du handle.
4. Définir le gestionnaire durable de l'unité superviseur par génération et les noms d'unités worker uniques.
5. Ajouter un choix backend à `Supervisor` sans changer le chemin Windows Job Object; faire utiliser au watchdog la source mémoire du lifecycle.
6. Ajouter les probes runtime et gates CI sur un hôte réellement admissible; couvrir gestionnaire utilisateur/session, plusieurs générations concurrentes et échecs partiels.
7. Ne fermer AUD-01 à AUD-06 ou C9/C10 qu'après preuve du chemin réel de production.

**Décision :** audit C1 réalisé; aucun raccordement systemd n'est autorisé par cette revue. Backend actif Popen/Windows Job Object inchangé. Aucun merge vers `main`.


## C1-A — conformité du cycle de vie systemd

- L'adaptateur systemd implémente maintenant wait_for_empty(timeout) et ne confirme la vidange qu'après un état systemd terminal (inactive/failed) ET un inventaire de cgroup vide.
- Les états activating, active et deactivating restent non terminaux ; un état ActiveState inconnu échoue fermé. wait(timeout=None) n'est plus artificiellement limité au délai d'une commande systemctl.
- Un cgroup absent n'est accepté comme vide qu'après état terminal. Un répertoire présent sans fichier cgroup.procs, un inventaire invalide ou une lecture impossible restent des états inconnus.
- L'inventaire couvre récursivement les sous-cgroups, remonte les erreurs de parcours et refuse les sous-répertoires symboliques. close() refuse une unité non terminale ou un cgroup encore peuplé et devient idempotent après fermeture sûre.
- Le nettoyage d'un démarrage partiel attend l'état terminal puis vérifie la disparition ou la vacuité du cgroup observé. Aucun handle n'est publié en cas d'échec du nettoyage.
- Périmètre inchangé : aucun raccordement à Supervisor.spawn(), aucun changement du backend Popen/Windows, aucune readiness applicative C1-B, aucune fermeture des gates C9/C10.


### Validation C1-A — CI finale

- Commit code et tests : e13f8dd1a3d28221aa6346aa12b8790a682ffb12.
- Run GitHub Actions 50647982197 : succès 4/4 (Windows, Ubuntu, PostgreSQL, diagnostic Linux parent-death).
- Suites : Windows 280 passed / 31 skipped ; Ubuntu 307 passed / 4 skipped ; PostgreSQL 11 passed / 1 skipped / 3 deselected.
- Les nouveaux tests systemd lifecycle/controller passent sur Windows et Ubuntu. Leur runner est simulé : ce résultat valide le contrat logiciel, pas le démarrage d'un worker via le Supervisor de production ni les probes systemd utilisateur runtime.


## C1-B — readiness authentifiée avant publication du handle

- SystemdWorkerController.start_worker() exige maintenant un canal readiness, un identifiant d'instance et un jeton attendus. Les valeurs d'identité sont bornées et rejetées si elles sont vides ou contiennent des caractères de contrôle.
- Après validation des propriétés systemd et du cgroup, le contrôleur reçoit une seule trame avec le temps restant du démarrage et appelle authenticate_systemd_readiness() avant de retourner le lifecycle handle.
- L'authentification lie le jeton et l'instance à l'unité worker attendue, au PID de SO_PEERCRED, au MainPID systemd et à l'appartenance au cgroup. Une seconde vérification vivant/PID/cgroup est faite juste avant la publication du handle.
- Timeout, trame invalide ou identité incohérente : aucun handle n'est remis ; le chemin de nettoyage partiel est exécuté. Le transport UnixReadinessServer.receive() accepte un timeout d'appel qui ne peut qu'écourter le délai configuré du serveur.
- Les quatre probes runtime qui appellent start_worker() (controller multi-worker, readiness, MemoryMax et worker SIGKILL) ont été adaptées pour utiliser un socket Unix par tentative et des identifiants/jetons uniques.
- Validation : run CI 50649940752, commit 102bcad6a626e3d99bf7ef0d8546cd81d1bee919, succès 4/4. Windows : 285 passed / 32 skipped ; Ubuntu : 313 passed / 4 skipped ; PostgreSQL : 11 passed / 1 skipped / 3 deselected ; diagnostic Linux parent-death : succès.
- Les tests C1-B d'authentification et de rejet d'identité passent sur Windows et Ubuntu. Le test réel de timeout socket Unix passe sous Ubuntu et est ignoré sous Windows, où SO_PEERCRED n'est pas disponible.
- Limite : le test du contrôleur emploie un receiver simulé ; les probes runtime emploient UnixReadinessServer, mais ne sont pas toutes exécutées comme gates dans la CI standard. Le contrôleur systemd n'est toujours pas branché à Supervisor.spawn(). La readiness de ce contrôleur est donc un gate validé dans le prototype, pas encore la readiness du chemin de production SensorIQ.

### État actualisé des constats C1

- C1-01/AUD-01 identité durable et génération du superviseur : ouvert.
- C1-02/AUD-02 lancement du vrai superviseur par une unité systemd persistante : ouvert ; Supervisor.spawn() conserve son chemin Popen.
- C1-03/AUD-03 watchdog alimenté par memory.current : ouvert ; le chemin actif utilise encore la mesure mémoire existante.
- C1-04/AUD-04 preuves d'intégration : réduit par les contrats simulés et probes disponibles, mais ouvert pour la chaîne complète de production et les gates runtime CI.
- C1-05/AUD-05 propriété des unités, liens BindsTo/After et générations gérés par le vrai superviseur : ouvert.
- C1-06/AUD-06 séparation backend systemd/Popen : le controller autonome et son gate readiness existent ; l'intégration comme backend réel dans Supervisor reste ouverte.
- C9/C10 ne sont pas clos.

### Suite autorisée après C1-B

C1-C doit d'abord définir et tester l'identité/génération du superviseur et la propriété des unités, sans fusionner vers main. L'adaptation de Supervisor.spawn() ne doit intervenir qu'après un contrat de backend explicite et une stratégie de conservation du backend Windows Job Object.


## C1-C — audit identité, génération et propriété du service superviseur

### Constat C1-C-01 — l'identité de superviseur n'existe pas encore dans le code

- Supervisor.__init__ ne crée ni generation_id, ni unité superviseur attendue, ni identité propriétaire systemd.
- WorkerHandle contient worker_id, label, lifecycle, dates et chemins d'artefacts, mais pas generation_id, unit_name, MainPID ni ControlGroup.
- Supervisor.spawn() génère un UUID technique par worker, mais ne le relie pas à une génération de superviseur.
- _pool_generations ne compte que les remplacements par slot en mémoire dans un objet Supervisor. La valeur est perdue à la destruction/recréation de l'objet et n'est pas utilisée pour nommer les unités systemd.
- Le message readiness actuel transporte instance_id, token, PID et unité worker ; il n'a pas de champ generation_id explicite.

### Constat C1-C-02 — le contrôleur ne prouve pas que l'unité superviseur est son propriétaire réel

- SystemdWorkerController.start_worker() reçoit supervisor_unit comme argument fourni par l'appelant.
- _supervisor_cgroup() vérifie uniquement ActiveState, SubState et ControlGroup. Il ne lit pas MainPID, n'identifie pas le PID du processus Supervisor courant et ne compare pas /proc/<pid>/cgroup à l'unité propriétaire.
- Le worker est lié à ce nom par BindsTo et After, mais un service actif quelconque peut être passé tant qu'il satisfait les contrôles actuels. La validation du nom d'unité et du cgroup distinct ne suffit pas à prouver la relation de propriété.
- Le nom worker est validé syntaxiquement, mais le contrôleur ne le dérive pas d'un generation_id et d'un worker UUID. La règle de nommage normative de l'ADR n'est donc pas encore imposée par le code.

### Constat C1-C-03 — la topologie d'exécution actuelle est incompatible avec une unité par objet Supervisor

Les scénarios et le rapport créent les objets Supervisor directement dans le processus Python appelant. Un même processus peut créer successivement plusieurs objets Supervisor. Aucun code de production ne crée une unité service persistante dont le MainPID serait précisément le processus qui exécute le Supervisor concerné.

Il serait incorrect de lancer une unité système indépendante, de lui donner un nom de génération, puis de la traiter comme propriétaire sans prouver que son MainPID et son cgroup correspondent au processus qui prend réellement les décisions. Cela créerait un lien BindsTo nominal, mais pas une preuve de propriété.

### Constat C1-C-04 — les probes valident le comportement systemd, pas l'identité du Supervisor produit

- systemd_supervisor_dependency_probe.py crée un processus superviseur synthétique et un worker synthétique, puis vérifie BindsTo/After et l'arrêt sur perte du service.
- systemd_service_owner_probe.py vérifie KillMode=control-group pour un MainPID launcher et ses descendants.
- Ces probes ne lancent pas la classe Supervisor réelle dans son chemin spawn/monitor/pool et ne prouvent pas que le propriétaire systemd correspond à un WorkerHandle de production.
- test_supervisor_identity.py prouve l'unicité UUID des workers et des artefacts entre deux objets Supervisor ; il ne prouve pas une identité de génération ni la propriété systemd.

### Décision de périmètre — pas de raccordement prématuré

C1-C ne doit pas modifier Supervisor.spawn() tant que la topologie de propriété n'est pas codée et testée. Deux modèles sont techniquement possibles :
1. Un processus Supervisor autonome, lancé comme MainPID d'une unité service dédiée par génération ; le contrôle externe exige alors un canal IPC explicite vers ce processus.
2. Un processus applicatif déjà exécuté comme MainPID d'un service systemd, dont l'identité propriétaire est inspectée et passée explicitement ; ce modèle impose une seule identité de service pour tous les superviseurs logiques hébergés par ce processus.

Le modèle retenu par l'ADR est le service dédié par génération. Pour le respecter, le travail doit d'abord spécifier le processus hôte et son mode de contrôle, puis créer une identité immutable qui lie generation_id, nom d'unité, MainPID et ControlGroup. Si le Supervisor reste un objet directement appelé dans le processus parent, une architecture client/daemon avec IPC sera nécessaire. Aucun service fictif ou PID d'un autre processus ne sera accepté comme propriétaire.

### Contrat technique requis avant C1-C implémentation

- SupervisorIdentity immutable : generation_id aléatoire, unit_name, MainPID, ControlGroup, UID et heure de démarrage du processus (pour détecter une réutilisation de PID).
- Le processus qui exécute le moteur Supervisor doit être MainPID de l'unité propriétaire, et /proc/<MainPID>/cgroup doit correspondre exactement au ControlGroup systemd ; les états non actifs échouent fermés.
- Génération et UUID worker doivent construire le nom d'unité. Le libellé humain ne doit jamais participer à l'identité de sécurité.
- WorkerHandle doit exposer génération, unité exacte et identité du worker sans imposer Popen au backend systemd ; les champs backend Windows restent compatibles.
- Le protocole readiness doit lier explicitement generation_id et worker UUID au token, à l'unité, au PID du pair et au cgroup.
- Tests requis : propriétaire MainPID correct/incorrect, cgroup du processus hôte incorrect, PID réutilisé, noms génération/worker distincts, même label dans deux générations, deux workers d'une génération et arrêt d'une génération sans affecter l'autre.

Constats encore ouverts : C1-01, C1-02, C1-03 et C1-05. C1-04 et C1-06 sont partiellement réduits par C1-A/B, mais la preuve d'intégration dans Supervisor reste ouverte. C1-D, C9 et C10 restent ouverts.


## A3-132 — validation de schéma SQLite du gouverneur restaurée (22 décembre 2026)

### Registre de correction — avant / après

- **Branche / rôle :** `fix/t008-adr007-controlled-integration`, branche d'intégration contrôlée T-008 / ADR-007.
- **PR :** #12, base `spike/t-008-s2-v2-review`, brouillon, non fusionnée.
- **SHA baseline avant correction :** `41db70b9eb4bc1d75714c24c050fba02f1a0a83c`.
- **SHA code et tests validés :** `3193f568cb750d85360df0e68ec47c989fec3b93`.
- **Commits du lot :** `6a966e8d328175a7b3321ce5fae7c738c13535cc` (validateur et tests) ; `5027010ce2069e75583ef72a50c75fd0883216bd`, `7d342022084f0c411cf61979f6e959e423e7a790` et `3193f568cb750d85360df0e68ec47c989fec3b93` (ajustements Ruff Format).
- **Fichiers modifiés :** `benchmarks/s2_executions/resource_governor.py`, `benchmarks/s2_executions/tests/test_resource_governor_config_schema.py`, `benchmarks/s2_executions/tests/test_resource_governor_migration_schema.py` (formatage d'une assertion historique).

### Constat confirmé

- **A3-132 — P2 :** la branche A2 validait strictement le schéma existant de `resource_governor_config` avant de lire ou créer la configuration partagée. Dans l'implémentation A3, cette vérification avait disparu : le constructeur exécutait `CREATE TABLE IF NOT EXISTS`, puis lisait `singleton` sans contrôler la forme réelle d'une table préexistante.
- Conséquence : une table modifiée ou personnalisée (contraintes, déclencheurs, index, options SQLite, clés étrangères) pouvait être acceptée sans respecter le contrat attendu du gouverneur.

### Correction appliquée

- Ajout de `SQLiteResourceGovernor._validate_configuration_schema(conn)`, appelé immédiatement après la création idempotente de la table et avant la lecture/insertion de la configuration, dans la transaction d'initialisation existante.
- Validation fail-closed de l'ordre et du type des colonnes, nullabilité, clé primaire, valeurs par défaut, colonnes générées, table STRICT/WITHOUT ROWID, clés étrangères, index supplémentaires, ordre/collation de l'index primaire, triggers, collation des colonnes et contrainte unique canonique `CHECK(singleton = 1)`.
- Les erreurs de validation provoquent le rollback de la transaction ; la table de réservations créée par cette initialisation et les données de configuration existantes ne sont pas modifiées.
- Ajout de six fonctions de tests, dont un cas paramétré en deux variantes : schéma sans PK / sans CHECK singleton, trigger personnalisé, colonne avec DEFAULT, CHECK supplémentaire, clé étrangère et collation non standard. Chaque scénario vérifie la préservation du schéma et des données.
- Les protections antérieures de migration de `resource_reservation` restent intactes ; l'ajout n'assouplit pas les garde-fous de migration A2/A3.

### Tests et preuves CI

- **GitHub Actions run `51167313123`**, SHA `3193f568cb750d85360df0e68ec47c989fec3b93` : `completed / success`, **4/4 jobs** — Windows, Ubuntu, PostgreSQL integration, T-008 Linux parent-death diagnostic.
- Windows : suite générale `54 passed, 2 skipped` ; suite T-008 S2 `335 passed, 32 skipped`. Les 7 cas du nouveau fichier `test_resource_governor_config_schema.py` sont tous passés.
- Ubuntu : suite générale `54 passed, 2 skipped` ; suite T-008 S2 `363 passed, 4 skipped`. Les 7 cas du nouveau fichier sont tous passés.
- PostgreSQL integration : `11 passed, 1 skipped, 3 deselected`.
- Ruff Format, Ruff Check et les étapes de types exécutées par Windows/Ubuntu ont réussi ; l'analyse npm n'a signalé aucune vulnérabilité.
- Lien CI : https://github.com/Izahba80/SENSORIQ/actions/runs/51167313123.

### Statut et limites

- **A3-132 : corrigé et validé par CI** sur le SHA `3193f568cb750d85360df0e68ec47c989fec3b93`.
- PR #12 reste brouillon et non fusionnée. Aucun changement à `main`.
- Cette correction ne ferme pas les autres constats T-008 (identité/propriété du superviseur, raccordement systemd au vrai `Supervisor.spawn()`, watchdog cgroup, preuves C9/C10). Elle ne constitue donc pas une acceptation de production d'ADR-007.


### Complément A3-132 — migration de `resource_reservation` fail-closed

- **Branche / PR :** `fix/t008-adr007-controlled-integration`, PR #12 vers `spike/t-008-s2-v2-review`.
- **Baseline auditée :** `781f36fd60439920b5c4e93876a53454e7e11a6c`.
- **SHA code validé :** `3193f568cb750d85360df0e68ec47c989fec3b93`.
- **Commits du lot :** `33331f95a3122c52cd4270b511abdcd6dca684e6`, `ab3423bcba19c633340bff062625f93f0ca0227c`, `41db70b9eb4bc1d75714c24c050fba02f1a0a83c`, `6a966e8d328175a7b3321ce5fae7c738c13535cc`, `5027010ce2069e75583ef72a50c75fd0883216bd`, `7d342022084f0c411cf61979f6e959e423e7a790`, `a1e7ed42493b2adaa979f58e27eb1b31906cbaf0`, `3193f568cb750d85360df0e68ec47c989fec3b93`.
- **Fichiers :** `benchmarks/s2_executions/resource_governor.py`, les trois tests `test_resource_governor_migration_{schema,failures,atomicity}.py), et `test_resource_governor_config_schema.py`.
- **Correction :** port sélectif des garde-fous A2/PR11. La migration contrôle les colonnes/types/nullabilité, PK/collation, CHECK, index, triggers, FK, options de table et dépendances externes ; refuse les schémas non canoniques et les tables temporaires préexistantes `resource_reservation_next` / `resource_reservation_v2` ; reconstruit et copie sous transaction ; préserve l'erreur initiale si le rollback échoue.
- Le schéma `resource_governor_config` est également validé avant lecture : colonnes, valeurs par défaut, colonnes générées, contraintes, triggers, index, FK, collations et options de table.
- Les suites A2 `migration_schema`, `migration_failures` et `migration_atomicity` sont réintroduites et adaptées à l'API A3. Un test vérifie qu'une table temporaire `resource_reservation_next` préexistante et ses données ne sont pas supprimées.
- **CI run `51167313123`**, SHA code `3193f568...` : success, 4/4 jobs ; Ubuntu 363 passed/4 skipped, Windows 335 passed/32 skipped ; PostgreSQL et diagnostic Linux réussis.
- **Limite explicite :** la correction ferme le défaut de perte de structures lors de la migration. Elle ne porte pas à elle seule tous les 18 modules de tests A2 ; les tests A2 non liés aux migrations (acquisition, libération, concurrence et autres échecs) restent à comparer/porter séparément.

### A3-83 — redaction des secrets dans les journaux

- **Finding :** la redaction des champs structurés ne couvrait pas l'userinfo des URL de connexion ni les messages d'exception.
- **Correction :** masquage de `connection_string` et `database_url`, de l'userinfo des URL dans les messages libres, et du texte des objets `BaseException` ; le parcours récursif des mappings/listes/tuples est conservé.
- **Fichiers :** `src/sensoriq/adapters/logging.py`, `tests/unit/test_logging.py`.
- **Test :** URL PostgreSQL, champs de connexion et token dans un message d'exception.
- **A3-83 corrigé** sur le même SHA code `3193f568cb750d85360df0e68ec47c989fec3b93` ; aucune nouvelle dépendance.

### Preuves et statut après mise à jour documentaire

- Run code `51167313123` : 4/4 jobs réussis sur le SHA code `3193f568...`.
- Run documentaire `51167999063` : 4/4 jobs réussis sur le commit de documentation `c92a6ea9021520fc15a771828891d4800bee4c94`.
- PR #12 reste brouillon, fusionnable et non fusionnée ; base `spike/t-008-s2-v2-review`. `main` inchangée.
- Ces corrections ne ferment pas le blocage architectural C1-C ni les preuves runtime C9/C10 ; aucune acceptation production d'ADR-007 n'est déclarée.


## T-008 — nettoyage des timeouts systemd, codes de sortie et verrou SQLite (22 décembre 2026)

### Registre de correction — avant / après

- **Branche / rôle :** `fix/t008-adr007-controlled-integration`, intégration contrôlée T-008 / ADR-007.
- **PR :** #12, base `spike/t-008-s2-v2-review`, brouillon, non fusionnée.
- **SHA baseline avant ce lot :** `f86da12ce899086eae54648fc0c4e79018f2f630`.
- **SHA code et tests validés :** `4e8aa92dd02269bca97af94fb30af8a957fd22c3`.
- **Commits propres au lot (14) :** `aeb0b505531087f74d632b0732609e7367b9eee7`, `a186ac8694f0e2d78c9b9aa3d200cc077fea6fb8`, `7ea3a9c02359455b2d956c4f6e9fb9416eb73cbd`, `d969ba7fc0904e1fc41c8f4d3a02f2d1725d778a`, `2cdf9767817fe6e41362c7c865d4277cf7c59996`, `1a0ee2df7073ce238f47fef64f31b48e73bcc013`, `cfefcc82b559a06f2f4685bba9f98e8bf7c665f4`, `91b85ea127af0c2536de4a0ff7552f6285f6043d`, `839d36e463a244a124cab027b32ad704f711f8e5`, `77b2d375f292f90b1c42e61bb0aa21fbcaec3cd2`, `f02c71e0b3ac3d3e5fed0df313910b3db369379a`, `a7b42efdd389fabeb9ea4c17bd1f7745c29b2336`, `88b0df442ea5ad86fb2b1f2ca9aa9e5b458b601b`, `4e8aa92dd02269bca97af94fb30af8a957fd22c3`.
- **Fichiers modifiés :** `benchmarks/s2_executions/lifecycle.py`, `benchmarks/s2_executions/resource_governor.py`, `benchmarks/s2_executions/systemd_controller.py`, `benchmarks/s2_executions/systemd_lifecycle.py`, `benchmarks/s2_executions/systemd_properties.py`, `benchmarks/s2_executions/tests/test_lifecycle.py`, `benchmarks/s2_executions/tests/test_systemd_controller.py`, `benchmarks/s2_executions/tests/test_systemd_lifecycle.py`, `benchmarks/s2_executions/tests/test_systemd_properties.py`.

### Constats et corrections appliquées

- **Timeout de `systemd-run` — P2 :** un `subprocess.TimeoutExpired` pouvait survenir après que systemd avait déjà reçu la demande de démarrage, sans nettoyage de l'unité. Le contrôleur attend désormais l'apparition de l'unité dans une fenêtre bornée, lit son `ControlGroup`, demande l'arrêt, attend un état terminal et vérifie que le cgroup est vide. Les commandes de nettoyage partagent une échéance globale ; un échec du nettoyage est remonté comme erreur explicite et ne se transforme pas en réussite silencieuse.
- **Codes de sortie systemd — P2 :** `ExecMainCode` est maintenant demandé et parsé dans `SystemdUnitProperties`. La lifecycle mappe `CLD_EXITED` (code 1) sur `ExecMainStatus`, et `CLD_KILLED` / `CLD_DUMPED` (codes 2/3) sur le code de retour négatif de type `Popen` correspondant au signal. Métadonnées absentes, inconnues ou incohérentes échouent fermés.
- **Fermeture Popen/Job Object — P3 :** `PopenWorkerLifecycle.close()` devient idempotent après fermeture du containment, avec test dédié. Le chemin Windows Popen/Job Object est conservé.
- **Initialisation SQLite concurrente — robustesse :** le test Windows a révélé que deux constructeurs concurrents pouvaient épuiser l'attente SQLite initiale de 250 ms à `BEGIN IMMEDIATE`. `_connect_for_initialization()` réessaie uniquement les erreurs de verrou SQLite, à intervalle borné, avec un délai maximal de cinq secondes. Le chemin d'acquisition de réservation conserve sa stratégie courte et répétée basée sur `poll_interval`.
- Les timeouts systemd fixent également des limites côté unité (`JobTimeoutSec`, `JobRunningTimeoutSec`, `TimeoutStartSec`) afin de ne pas laisser un démarrage en activation indéfinie.

### Tests et preuves CI

- Tests de timeout : cleanup après expiration ambiguë, apparition différée de l'unité, unité qui n'apparaît jamais, arrêt systemd en échec, échéance commune des opérations de nettoyage.
- Tests de code de sortie : sortie normale, terminaison par signal et core dump, `ExecMainCode` inconnu ou inutilisable.
- Tests de cycle Popen : fermeture idempotente après fermeture du containment.
- Test de concurrence SQLite : `test_concurrent_initialization_adds_owner_id_once` réussi sur Windows et Ubuntu.
- **GitHub Actions run `51176665829`**, SHA `4e8aa92dd02269bca97af94fb30af8a957fd22c3` : **completed / success, 4/4 jobs** — Windows, Ubuntu, PostgreSQL integration, T-008 Linux parent-death diagnostic.
- Windows : suite générale **54 passed, 2 skipped** ; T-008 S2 **347 passed, 32 skipped**.
- Ubuntu : suite générale **54 passed, 2 skipped** ; T-008 S2 **375 passed, 4 skipped**.
- PostgreSQL integration : **11 passed, 1 skipped, 3 deselected**.
- Ruff Format, Ruff Check et les étapes de typage ont réussi sur Windows et Ubuntu ; l'audit npm indique **0 vulnérabilité** sur les deux plateformes.
- Lien CI : https://github.com/Izahba80/SENSORIQ/actions/runs/51176665829.

### Statut et limites

- Les constats P2 du nettoyage sur timeout `systemd-run` et du mapping `ExecMainCode` sont **corrigés et validés par CI** sur le SHA `4e8aa92...`.
- Le constat P3 de fermeture Popen/Job Object idempotente est **corrigé et validé par CI** ; les tests Windows sont verts.
- Le verrou de l'initialisation SQLite a été rendu tolérant à une contention transitoire, et le test de concurrence est vert sur les deux plateformes.
- PR #12 reste en brouillon, non fusionnée et fusionnable ; aucune modification de `main`.
- **C1-C reste ouvert :** le contrôleur systemd n'est toujours pas raccordé au chemin de production `Supervisor.spawn()`. Les probes exécutées ne constituent pas une preuve de propriété du service par le vrai Supervisor.
- **C9/C10 restent ouverts :** les preuves runtime de disparition de l'unité et de tous ses descendants après la mort indépendante du superviseur/launcher restent requises.
- Ces corrections ne valent pas acceptation de production d'ADR-007.


## C1-C — identité du superviseur vérifiée (22 décembre 2026)

### Registre de correction — avant / après

- **Branche / rôle :** `fix/t008-adr007-controlled-integration`, intégration contrôlée T-008 / ADR-007.
- **PR :** #12, base `spike/t-008-s2-v2-review`, ouverte, brouillon, non fusionnée.
- **SHA baseline avant correction :** `61024122a321b01213091dbb329ee3424939bee1`.
- **Commits du lot :** `c070c3b2cc84287fa8afb2d6adcf96db85804be2` (modèle d'identité et tests) ; `a4fd505e361e7e49888480514543c8d6b8490b44` (format Ruff).
- **SHA code et tests validés :** `a4fd505e361e7e49888480514543c8d6b8490b44`.
- **Fichiers modifiés :** `benchmarks/s2_executions/supervisor_identity.py` (nouveau) ; `benchmarks/s2_executions/tests/test_supervisor_identity.py`.

### Constat confirmé et correction appliquée

- **C1-C-01 / AUD-01 — P2 architectural :** aucun objet immuable ne reliait jusqu'ici une génération Supervisor à l'unité systemd propriétaire, au MainPID, au ControlGroup, à l'UID et à l'heure de démarrage du PID.
- Ajout de `SupervisorIdentity`, dataclass immuable (`frozen`, `slots`), avec `generation_id`, `unit_name`, `main_pid`, `control_group`, `uid` et `process_start_time_ticks`.
- Ajout de `new_generation_id()`, `supervisor_unit_name()` et `worker_unit_name()`. Les noms d'unités sont générés à partir d'UUID techniques hexadécimaux ; le libellé humain du worker n'entre pas dans l'identité.
- `capture_current_supervisor_identity()` interroge l'unité systemd utilisateur et exige `ActiveState=active`, `SubState=running`, un `MainPID` égal au PID du processus appelant et un `ControlGroup` égal au cgroup v2 unifié lu dans `/proc`.
- Le contrôle lit également l'UID effectif et l'heure de démarrage du processus avant et après la requête systemd. Toute divergence, absence de propriété, sortie invalide ou erreur de lecture échoue fermée ; la requête systemctl est bornée par un timeout.
- Les tests couvrent une identité cohérente, un MainPID différent, un ControlGroup différent, une réutilisation de PID pendant l'inspection, des identifiants de génération invalides et un UUID worker non canonique.

### Tests et preuves CI

- **GitHub Actions run `51179205484`**, SHA `a4fd505e361e7e49888480514543c8d6b8490b44` : **completed / success, 4/4 jobs** — Windows, Ubuntu, PostgreSQL integration et diagnostic Linux parent-death.
- Windows : suite générale **54 passed / 2 skipped** ; T-008 S2 **352 passed / 36 skipped**. Les quatre tests qui utilisent `/proc` et systemd sont ignorés sur Windows, comme prévu.
- Ubuntu : suite générale **54 passed / 2 skipped** ; T-008 S2 **384 passed / 4 skipped**. Les cas Linux d'identité MainPID/cgroup/PID reuse sont exécutés.
- PostgreSQL integration : **11 passed / 1 skipped / 3 deselected** ; diagnostic Linux parent-death : succès.
- Ruff Format, Ruff Check, les étapes de typage et les contrats d'architecture ont réussi sur Windows et Ubuntu.
- Le premier run sur le commit de code initial `c070c3b...` (`51178994942`) avait échoué uniquement sur le formatage Ruff de `supervisor_identity.py`. Le commit `a4fd505...` a appliqué le format demandé ; le run final ci-dessus est vert.
- CI : https://github.com/Izahba80/SENSORIQ/actions/runs/51179205484.

### Statut, limites et suite

- **Corrigé et validé :** le composant d'identité peut vérifier, dans le processus courant, que celui-ci est réellement le MainPID de l'unité systemd attendue et qu'il appartient au cgroup annoncé.
- **C1-C reste partiellement ouvert :** le composant n'est pas encore appelé par le vrai processus moteur `Supervisor`; aucun daemon Supervisor par génération ni IPC authentifié n'a été créé. `Supervisor.spawn()` conserve le chemin Popen/containment et le backend Windows Job Object reste inchangé.
- `WorkerHandle` ne transporte pas encore `generation_id`/`unit_name`; le payload readiness ne lie pas encore explicitement la génération au worker. Les noms d'unités sont des fonctions de contrat à ce stade, pas encore utilisés par le chemin d'exécution produit.
- Les tests d'identité utilisent un faux runner systemctl et un faux `/proc`; ils prouvent les branches de validation, pas une unité propriétaire runtime de production. Aucune nouvelle preuve runtime systemd ou CI WSL2 n'est revendiquée.
- **Prochaine tranche :** faire évoluer le protocole readiness pour inclure `generation_id`, avec tests de compatibilité et rejet croisé entre générations ; concevoir ensuite le daemon/IPC et seulement après raccorder le backend systemd à `Supervisor`.
- **Aucun merge vers `main`. C9/C10 restent ouverts.** Ce lot ne vaut ni acceptation de production d'ADR-007 ni autorisation de mise en production.

## C1-C — readiness v3 liée explicitement à la génération (22 décembre 2026)

### Registre de correction — baseline / après correction

- **Branche / rôle :** `fix/t008-adr007-controlled-integration`, intégration contrôlée T-008 / ADR-007.
- **PR :** #12, base `spike/t-008-s2-v2-review`, ouverte, en brouillon, non fusionnée.
- **SHA baseline avant la tranche readiness :** `6776bdfd79906e1f4644e46bb3f11a7d01286c27` (identité Supervisor C1-C déjà documentée ; readiness non encore liée à la génération).
- **Commits de code :** `f2256f685d46a732e2930400973407af64fb43c7` (protocole v3) ; `acba65d62560202c4343edbc5a8cbcda517aae79` (imports/annotations Ruff) ; `d1ebb2c80b3a789ffa47dc9f477a9d684082f3b8` (helper de tests négatifs) ; `abb7c39f1ea85d03831c1a2805de97dfac9b3010` (Ruff SIM105).
- **SHA final code/tests validé :** `abb7c39f1ea85d03831c1a2805de97dfac9b3010`.
- **Fichiers du lot readiness :** `readiness.py`, `readiness_systemd.py`, `systemd_controller.py`, tests `test_readiness.py`, `test_readiness_systemd.py`, `test_readiness_transport.py`, `test_systemd_controller.py`, et probes `systemd_controller_runtime_probe.py`, `systemd_readiness_runtime_probe.py`, `systemd_worker_sigkill_runtime_probe.py`, `systemd_memory_max_runtime_probe.py` (tous sous `benchmarks/s2_executions/`).

### Anomalie confirmée et correction

- **C1-C-02 / AUD-01 — P2 :** la readiness authentifiait le token, l'instance, le PID kernel, l'unité et le cgroup, mais ne liait pas explicitement le worker à une génération Supervisor durable.
- Le protocole readiness est maintenant version **3**. `ReadinessMessage` exige `generation_id` et `worker_uuid`, en plus de `instance_id`, `token`, PID et nom d'unité.
- Les deux UUID doivent être des chaînes hexadécimales canoniques de 32 caractères minuscules. Les noms d'unités sont dérivés de `generation_id` et `worker_uuid` avec `supervisor_unit_name()` et `worker_unit_name()` ; les noms fournis par l'appelant doivent correspondre exactement.
- `decode_message()` et `decode_message_from_peer()` exigent les identifiants attendus et refusent les générations, UUID workers, instances, secrets, unités ou PID de pair qui ne correspondent pas.
- `authenticate_systemd_readiness()` lie désormais la génération et l'UUID worker au message, au nom de l'unité du lifecycle, au MainPID systemd, aux credentials du pair et à son appartenance au cgroup.
- `SystemdWorkerController.start_worker()` reçoit explicitement `generation_id` et `worker_uuid`; avant tout appel systemd, il contrôle que l'unité superviseur et l'unité worker sont les noms canoniques dérivés des mêmes identifiants.
- Les tests et quatre probes runtime — readiness, contrôleur, limite mémoire et SIGKILL — ont été migrés ensemble. La version 2 est rejetée explicitement ; des tests couvrent le rejet croisé de génération et d'identité worker.

### CI et incidents intermédiaires

- **GitHub Actions run `51182240129`**, SHA `abb7c39f1ea85d03831c1a2805de97dfac9b3010` : **completed / success, 4/4 jobs**.
- Windows : suite générale **54 passed / 2 skipped** ; T-008 S2 **362 passed / 36 skipped**.
- Ubuntu : suite générale **54 passed / 2 skipped** ; T-008 S2 **394 passed / 4 skipped**.
- PostgreSQL integration : **11 passed / 1 skipped / 3 deselected**.
- Diagnostic Linux parent-death : succès. Ruff check/format, analyse statique, typage, compilation et contrôles d'architecture ont réussi sur les deux plateformes.
- Incidents enregistrés : run `51181362503` (sur `f2256f6`) a révélé le tri des imports, les imports inutilisés et les annotations Ruff de tests ; run `51181743839` (sur `acba65d`) a révélé deux tests négatifs dont le helper levait trop tôt ; run `51182055159` (sur `d1ebb2c`) a signalé Ruff SIM105. Les corrections ont été isolées dans les commits suivants. Le run final `51182240129` valide le SHA final.
- **Preuve CI finale :** https://github.com/Izahba80/SENSORIQ/actions/runs/51182240129.

### État et limites après correction

- **Corrigé et validé au niveau composant :** le protocole readiness transporte et authentifie la génération et l'UUID worker ; le contrôleur systemd autonome impose les noms d'unités cohérents et vérifie le MainPID/cgroup du worker.
- **C1-C reste partiellement ouvert au niveau du moteur :** `SupervisorIdentity` peut prouver une identité depuis le processus courant, mais le vrai moteur `Supervisor` n'est pas encore lancé en tant que MainPID d'une unité propriétaire persistante par génération. Aucun daemon Supervisor par génération ni IPC local authentifié n'est encore implémenté.
- Les `WorkerHandle` du chemin Popen/Windows Job Object n'ont pas été changés pour transporter ces métadonnées systemd. Le contrat de handle systemd doit être modélisé séparément avant raccordement, sans casser le backend Windows existant.
- Les probes runtime système sont migrées dans le code et testées par CI multiplateforme ; cette CI ne lance pas les probes systemd utilisateur réelles sous WSL2. Aucun test runtime réel systemd, cgroup v2 ou IPC de production n'est revendiqué ici.
- **Prochaine tranche :** concevoir et tester le daemon propriétaire de génération et son IPC authentifié, puis définir un `SystemdWorkerHandle` distinct intégrant génération/unité/MainPID/cgroup. Après cette preuve, seulement, envisager le raccordement à `Supervisor` en conservant Popen/Job Object sur Windows.
- **Aucun merge vers `main`. C9/C10 restent ouverts.** Cette correction ne constitue ni une acceptation de production d'ADR-007 ni une autorisation de mise en production.

## C1-D — revue read-only du daemon propriétaire et du raccordement worker systemd (22 décembre 2026)

### Baseline et périmètre

- **Branche / rôle :** `fix/t008-adr007-controlled-integration`, revue d'architecture T-008 S2 / ADR-0010.
- **PR :** #12 vers `spike/t-008-s2-v2-review`, ouverte, en brouillon, non fusionnée.
- **SHA de baseline audité :** `72da1724db61b0f70610cc94561ea66307670a04`.
- **Méthode :** lecture seule de `supervisor.py`, `lifecycle.py`, `worker.py`, `systemd_controller.py`, `systemd_lifecycle.py`, `readiness.py`, des probes runtime et d'ADR-0010. Aucun code produit n'a été modifié pendant cette revue.

### Constatations confirmées

- **C1-D-01 — P1, identité du propriétaire runtime manquante :** `benchmarks/s2_executions/supervisor.py`, `Supervisor.__init__()` et `Supervisor.spawn()` (lignes 58–135 et 115–225 à ce SHA) créent le superviseur dans le processus appelant ; `spawn()` lance directement `confine.launch_confined()` puis construit `PopenWorkerLifecycle`. Aucun service daemon propriétaire par génération n'héberge le vrai `Supervisor`.
- **C1-D-02 — P1, contrôleur systemd non raccordé :** `SystemdWorkerController.start_worker()` (`systemd_controller.py`, vers les lignes 349–506) crée une unité worker et retourne `SystemdServiceWorkerLifecycle`, mais aucun call site dans `Supervisor.spawn()` n'appelle ce contrôleur. Il s'agit encore d'un contrôleur autonome du spike.
- **C1-D-03 — P1, worker réel sans readiness systemd :** `benchmarks/s2_executions/worker.py`, `main()` (lignes 329–443), n'importe ni le codec readiness ni le transport Unix et n'a pas de paramètre socket/token. La « readiness » existante est le `Heartbeat.ready_event` interne à une exécution, attendu dans `run_claim()` ; elle ne publie pas une trame systemd v3. Les probes qui passent la readiness au contrôleur utilisent des programmes de worker synthétiques, pas l'entrypoint réel `python -m benchmarks.s2_executions.worker`.
- **C1-D-04 — P2, aucun canal client/daemon :** l'arbre Python de `benchmarks/s2_executions/` ne contient pas de serveur RPC Supervisor, de client IPC, ni de point d'entrée daemon par génération. Un appelant local ne peut pas piloter un `Supervisor` hébergé sous une unité systemd en conservant l'objet dans le processus MainPID.
- **C1-D-05 — P2, handle sans identité de génération/unité :** `WorkerHandle` (`supervisor.py`, lignes 20–35) garde `worker_id` (UUID technique), `worker_label`, un `WorkerLifecycle`, timestamps, stats/logs et état de supervision ; il ne porte pas `generation_id` ni le nom d'unité worker. Le UUID existant peut être réutilisé comme `worker_uuid`, mais cette liaison n'est pas encore matérialisée dans le handle.
- **C1-D-06 — P2, identité du daemon non imposée :** `capture_current_supervisor_identity()` existe et la readiness v3 lie génération/worker, mais ni `Supervisor` ni le chemin `SystemdWorkerController` ne requièrent encore que le processus appelant soit le `MainPID` de l'unité propriétaire de cette génération.
- **Précondition déjà disponible :** `SystemdServiceWorkerLifecycle` expose `pid`, `returncode`, `alive()`, `wait()`, `terminate()`, `contains()`, `active_processes()`, `wait_for_empty()`, `memory_usage_mb()` (`systemd_lifecycle.py`). Il satisfait structurellement `WorkerLifecycle` (`lifecycle.py`). `Supervisor._loop()` consomme `handle.lifecycle.memory_usage_mb()` et `close()/kill()/wait_all()` utilisent le contrat lifecycle. Le point de raccordement architectural restant est donc le lancement/injection d'un backend, pas une réécriture des méthodes de surveillance.

### Architecture d'implémentation retenue pour la prochaine tranche

1. **Processus propriétaire :** démarrer un `SupervisorDaemon` comme véritable `MainPID` d'une unité systemd utilisateur `sensoriq-supervisor-<generation_id>.service`. L'identité est créée une fois par génération, validée avec `capture_current_supervisor_identity()` avant d'ouvrir le canal de commande. Une génération redémarrée reçoit un nouvel UUID ; aucune reprise implicite d'anciens workers n'est permise.
2. **IPC local :** socket Unix sous `$XDG_RUNTIME_DIR/sensoriq/<generation_id>/control.sock`, répertoire privé (0700), socket (0600), chemin canonique et contrôle anti-symlink/ownership. Trames JSON longueur-préfixée, taille maximale proposée 64 KiB, schéma strict avec version protocole, `generation_id`, `request_id` UUID, opération et arguments typés. Pas de shell ni de commande arbitraire dans les requêtes.
3. **Authentification du pair :** utiliser `SO_PEERCRED`. Le daemon accepte uniquement l'UID propriétaire attendu ; le client vérifie que le PID du pair serveur correspond au `MainPID` systemd de l'unité canonique et que son UID/cgroup sont cohérents. Le modèle de sécurité doit reconnaître la limite Unix : SO_PEERCRED isole les autres UID, pas deux processus hostiles partageant le même UID.
4. **Sémantique RPC :** opérations minimales `ping/status`, `spawn_worker`, `kill_worker`, `wait_all`, `list_workers/stats` et `shutdown`. Chaque réponse reprend `request_id` et `generation_id`. `spawn_worker` doit être idempotent via `request_id` : après une coupure client, consulter le résultat de la requête avant toute nouvelle création d'unité. Les objets `WorkerHandle` ne sont jamais sérialisés ; le client reçoit un DTO borné (worker UUID, unité, PID, état).
5. **Backend du Supervisor :** introduire une interface de lancement injectable. Le backend Popen actuel reste le défaut et conserve Windows Job Object/POSIX containment. Le backend systemd utilise `SystemdWorkerController`, retourne le `SystemdServiceWorkerLifecycle` existant, et lie chaque handle à `generation_id`, `worker_uuid` et `unit_name`. La boucle de surveillance garde le contrat `WorkerLifecycle`; les mesures systemd utilisent `memory.current` du cgroup.
6. **Worker réel et readiness :** ajouter à `worker.py` un canal readiness explicite (socket path + identité generation/worker + secret lu depuis un fichier privé 0600 ou canal équivalent, jamais un argument secret en clair). Le worker publie une seule trame readiness v3 après l'initialisation locale (préimports, DB, gouverneur et mesure RSS de base) et avant son premier `store.claim()`. La trame contient le PID réel et les identifiants canoniques ; le contrôleur vérifie MainPID, ControlGroup et credentials du pair avant de publier le handle.
7. **Nettoyage et crash :** les unités workers conservent `BindsTo=<unité propriétaire>` et `After=<unité propriétaire>`, `KillMode=control-group`, `Restart=no`. Un arrêt normal arrête tous les workers et vérifie l'état terminal + cgroup vide avant sortie du daemon. La mort du daemon doit faire arrêter les unités liées. Aucune réservation n'est libérée avant preuve de mort/vidange. Après crash, une nouvelle génération ne reprend pas physiquement une ancienne tâche sans identité OS durable et preuve de confinement.

### Tests bloquants avant intégration à Supervisor

- Unit tests : schémas RPC stricts, framing borné, génération croisée, UID/PID pairs, réponse `request_id`, déduplication idempotente de `spawn_worker`, connexion concurrente, timeout, socket symlink/permissions et fermeture.
- Tests du worker réel : readiness absente sur erreur de préinitialisation ; readiness v3 envoyée une seule fois après DB/gouverneur/RSS et avant claim ; rejet du mauvais token, PID, génération ou worker UUID.
- Runtime WSL2/Linux réel : démarrer le daemon sous son unité ; prouver `MainPID == os.getpid()` ; démarrer le vrai `worker.py` sous service avec `BindsTo`; contrôler cgroup/memory.max/memory.swap.max ; SIGKILL daemon et vérifier arrêt + cgroups vides ; vérifier qu'une autre génération reste isolée.
- Régression Windows : démontrer que le chemin Popen + Job Object et `close()` restent identiques et verts ; aucune dépendance systemd importée/activée sur Windows.
- CI multiplaforme verte plus probes systemd utilisateur réellement exécutées. Les quatre jobs CI actuels n'exécutent pas à eux seuls les probes WSL2 systemd utilisateur.

### Statut de l'audit

- Les constats C1-D-01 à C1-D-06 sont confirmés, pas corrigés dans ce commit documentaire. Aucun fichier runtime n'a été modifié.
- L'identité `SupervisorIdentity` et le protocole readiness v3 sont corrigés au niveau de leurs composants autonomes et validés par `51179205484` et `51182240129` ; ils ne suffisent pas encore à prouver la propriété du vrai moteur Supervisor.
- **Aucun merge vers `main`.** La PR #12 reste brouillon. C9/C10 et l'acceptation production ADR-007 restent ouverts.

## C1-E — découverte et revalidation de l'identité Supervisor distante (22 décembre 2026)

### Registre de correction — baseline / après correction

- **Branche / rôle :** `fix/t008-adr007-controlled-integration`, intégration contrôlée T-008 / ADR-0010.
- **PR :** #12 vers `spike/t-008-s2-v2-review`, ouverte, en brouillon, non fusionnée.
- **Baseline avant la tranche :** `bfaefbe0f349d1d95805ccb9b6d437e8d3e9e385` (transport Unix RPC v1 validé ; client recevant une `SupervisorIdentity` déjà construite par l'appelant).
- **Commits du lot :** `64bd17ba20ceb0946b307a6d8be626cf4bb1f389` (inspection/revalidation) ; `8d0857565cd149588fa1adfaf3fb8af6737d9b84` (format Ruff) ; `c29430214ba0f48bf9ca0be2038c70d501f8cc1f` (format test IPC) ; `1ffb49d1f5955f67df14cf9c2e7a269f5b3fdc2f` (séparateurs réels dans les fixtures `/proc` et systemctl).
- **SHA code/tests validé :** `1ffb49d1f5955f67df14cf9c2e7a269f5b3fdc2f`.
- **Fichiers modifiés :** `benchmarks/s2_executions/supervisor_identity.py`, `benchmarks/s2_executions/tests/test_supervisor_identity.py`, `benchmarks/s2_executions/supervisor_ipc.py`, `benchmarks/s2_executions/tests/test_supervisor_ipc.py`.

### Constat confirmé et correction appliquée

- **C1-E-01 — P2 :** le client IPC ne disposait pas d'une fonction de découverte d'identité distante ; la construction d'un `SupervisorIdentity` dépendait d'une valeur fournie par l'appelant.
- Ajout de `inspect_supervisor_identity(generation_id, ...)` : interroge `systemctl --user show` sur le nom d'unité canonique et exige `ActiveState=active`, `SubState=running`, un `MainPID` valide et un `ControlGroup` cgroup v2 valide.
- La fonction inspecte `/proc/<MainPID>/stat`, `/proc/<MainPID>/cgroup` et `/proc/<MainPID>/status` pour obtenir l'heure de démarrage du PID, le cgroup v2 unifié et l'UID effectif. Le cgroup lu dans `/proc` doit correspondre exactement à `ControlGroup` annoncé par systemd.
- Pour réduire la fenêtre TOCTOU, les propriétés systemd sont relues après l'inspection de `/proc` et doivent être strictement identiques ; le snapshot `/proc` est également relu et doit être identique (PID, starttime, cgroup et UID). Tout écart échoue fermé.
- Ajout de `verify_supervisor_process_identity(identity, ...)` qui revalide le snapshot `/proc` du MainPID attendu avant l'utilisation de l'identité et rejette une disparition, un changement de cgroup/UID ou une réutilisation de PID.
- `UnixSupervisorRpcClient.call()` vérifie toujours le PID et l'UID du pair via `SO_PEERCRED`, puis revalide l'identité `/proc` avant d'envoyer la requête. Le contrôle d'inode du socket et la corrélation generation/request restent en place.
- Les tests couvrent l'inspection d'un MainPID cohérent, une unité inactive, un cgroup différent, une réutilisation de PID durant la double lecture, un snapshot périmé côté client, ainsi que les régressions IPC précédentes.

### Tests et preuves CI

- **GitHub Actions run `51188598098`**, SHA `1ffb49d1f5955f67df14cf9c2e7a269f5b3fdc2f` : **completed / success, 4/4 jobs**.
- Windows : suite générale **54 passed / 2 skipped** ; T-008 S2 **399 passed / 52 skipped**.
- Ubuntu : suite générale **54 passed / 2 skipped** ; T-008 S2 **447 passed / 4 skipped**.
- PostgreSQL integration : **11 passed / 1 skipped / 3 deselected**.
- Diagnostic Linux parent-death : succès. Ruff Format/Check, typage, compilation et contrats d'architecture ont réussi sur les deux plateformes.
- Incidents intermédiaires consignés : `64bd17b...` avait des fixtures dont les séparateurs newline étaient échappés deux fois, ce qui fusionnait les propriétés systemd et les lignes `/proc`. La correction `1ffb49d...` a rétabli les vrais séparateurs ; le run final prouve la suite verte.
- **Preuve CI finale :** https://github.com/Izahba80/SENSORIQ/actions/runs/51188598098.

### Statut et limites après correction

- **Corrigé et validé au niveau composant :** découverte de l'identité du MainPID distant, vérification du cgroup/UID/starttime, double lecture systemd et revalidation avant échange RPC.
- Les tests de `inspect_supervisor_identity()` utilisent un faux runner `systemctl` et un `/proc` synthétique pour couvrir les transitions et courses. Le test client vérifie réellement le transport Unix/SO_PEERCRED et la revalidation du snapshot du processus courant ; cela ne constitue pas un test d'un daemon systemd de production.
- **Toujours ouvert :** aucun `SupervisorDaemon` n'est encore lancé en tant que MainPID d'une unité propriétaire réelle ; aucun serveur IPC n'est encore branché aux méthodes réelles de `Supervisor`; le handler RPC n'exécute pas encore `spawn_worker`, `kill_worker`, `wait_all`, `status` et `shutdown` contre une instance Supervisor persistante.
- `Supervisor.spawn()` utilise encore `PopenWorkerLifecycle` ; le chemin Windows Popen/Job Object reste inchangé. `SystemdWorkerController` demeure un composant autonome et `worker.py` ne publie pas encore la readiness v3 réelle.
- **Prochaine tranche :** implémenter le daemon de génération et son bootstrap sous unité systemd, puis attacher le `UnixSupervisorRpcServer` à un dispatcher de commandes strict et idempotent. Après preuve runtime WSL2, intégrer un launcher systemd injectable et le handshake v3 du vrai worker.
- **Aucun merge vers `main`. C9/C10 restent ouverts.** Cette tranche ne vaut ni acceptation production d'ADR-007 ni autorisation de mise en production.

## C1-E — daemon propriétaire et dispatch RPC génération-aware (22 décembre 2026)

### Registre — baseline / commits / état après correction

- **Branche / rôle :** `fix/t008-adr007-controlled-integration`, intégration contrôlée T-008 / ADR-0010.
- **PR :** #12, base `spike/t-008-s2-v2-review`, ouverte, en brouillon, non fusionnée.
- **Baseline auditée avant le daemon :** `d39358f54dbcf1c0434972abcf389c976de8d7cb` (RPC, IPC, dispatcher présents ; aucun processus daemon propriétaire).
- **Commits daemon :** `cdedeb3165aa0ca28348fb74640a773915e5ce4f` (entrypoint + tests), `e04326133d3a155a049e44144aa23331b5b9ea5e` (format Ruff), `2a401ab20b46b255db80004b30b5b48019b98f89` (RUF012/S108 dans les tests).
- **Commit SQLite :** `46a512d2b98e8e10d6fc979b0b5a11bcbb6885e0` (retry borné du nettoyage des réservations et tests).
- **SHA final code/tests validé :** `46a512d2b98e8e10d6fc979b0b5a11bcbb6885e0`.
- **Fichiers principaux du daemon :** `benchmarks/s2_executions/supervisor_daemon.py`, `benchmarks/s2_executions/tests/test_supervisor_daemon.py`; le daemon utilise `supervisor_ipc.py`, `supervisor_rpc.py` et `supervisor_dispatcher.py` déjà ajoutés dans les tranches précédentes.
- **Fichiers SQLite :** `benchmarks/s2_executions/resource_governor.py`, `benchmarks/s2_executions/tests/test_resource_governor.py`.

### C1-D : constats corrigés / encore ouverts

- **C1-D-01 — processus propriétaire absent : corrigé au niveau entrypoint.** `SupervisorDaemon` vérifie que le processus courant est le `MainPID` de l'unité canonique dérivée du `generation_id`, et que l'identité systemd rapporte le même PID/UID. Il crée et possède une instance persistante de `Supervisor`.
- **C1-D-04 — absence de canal client/daemon : corrigé au niveau composant.** Le daemon ouvre le `UnixSupervisorRpcServer` de sa génération et transmet chaque échange au `SupervisorRpcDispatcher`. Les commandes `ping`, `status`, `spawn_worker`, `kill_worker`, `wait_all`, `list_workers`, `stats` et `shutdown` sont reliées aux méthodes de l'instance Supervisor.
- **Idempotence de spawn : corrigée au niveau dispatcher.** Le `request_id` et l'empreinte de la requête sont retenus pendant la génération ; le replay identique retourne le résultat mémorisé, un payload différent sous le même ID est rejeté, et la capacité maximale provoque un refus fail-closed sans éviction.
- **Nettoyage daemon : corrigé au niveau composant.** Échec de bootstrap du socket : le monitor et le Supervisor sont fermés. Arrêt normal ou signal : fermeture du socket puis du Supervisor. Les signaux SIGTERM/SIGINT demandent un arrêt gracieux.
- **C1-D-02 — backend worker systemd non raccordé : toujours ouvert.** `Supervisor.spawn()` continue d'utiliser le backend Popen/containment. `SystemdWorkerController.start_worker()` et `SystemdServiceWorkerLifecycle` restent autonomes et ne sont pas utilisés par le daemon.
- **C1-D-03 — readiness du vrai worker : toujours ouverte.** `benchmarks/s2_executions/worker.py` n'envoie pas encore la trame readiness v3. Le daemon et le dispatcher utilisent le processus Supervisor persistant, mais les probes systemd emploient encore des workers synthétiques.
- **C1-D-05 — handle génération-aware : toujours ouvert.** `WorkerHandle` ne porte pas encore `generation_id` ni `unit_name`; le DTO RPC expose le UUID worker, mais aucun `SystemdWorkerHandle` dédié n'est encore branché.
- **C1-D-06 — identité runtime : partiellement corrigée.** Le constructeur vérifie l'identité du MainPID avant d'ouvrir le socket et de démarrer le service RPC. Cette vérification est testée avec des identités synthétiques ; le cycle systemd réel WSL2 n'est pas démontré par le CI.

### Sécurité et limites d'exécution

- Le daemon fonctionne au premier plan et doit être lancé par une unité systemd utilisateur qui en fait effectivement le `MainPID`. Le code ne crée pas encore lui-même cette unité depuis un client ni ne fournit de commande de lancement systemd dédiée.
- Le protocole IPC est génération-aware, borné et authentifie les credentials Unix via `SO_PEERCRED`. Cette protection distingue les UID ; elle ne constitue pas une frontière de sécurité entre deux processus hostiles du même UID.
- Le dispatcher conserve actuellement le backend Popen de `Supervisor`. La présence du daemon propriétaire ne vaut donc pas encore preuve que chaque worker est une unité `.service` liée par `BindsTo`/`After` au daemon.
- Les tests `test_supervisor_daemon.py` utilisent un faux serveur, un faux Supervisor et une identité simulée ; ils couvrent validation MainPID/génération, shutdown, fermeture et échec de bootstrap. Ils ne constituent pas un test runtime systemd réel.
- Les probes systemd utilisateur WSL2, SIGKILL du daemon réel, isolation multi-générations et preuve cgroup/MemoryMax de production restent bloquantes.

## T008-SQL-01 — nettoyage des réservations SQLite sous contention (22 décembre 2026)

### Anomalie observée

- **Sévérité : P2 — robustesse du nettoyage des ressources.** Le run `51190363150` sur le SHA `d39358f54dbcf1c0434972abcf389c976de8d7cb` a échoué dans `test_claim_contention_replaces_one_task_workers_until_queue_is_empty` : `SQLiteResourceGovernor.release_owner()` a propagé `sqlite3.OperationalError: database is locked` pendant le nettoyage d'un worker déjà mort et vidé.
- La relance ciblée du job Ubuntu (tentative 2 du run `51190363150`) a été annulée par GitHub avant l'étape de tests ; elle n'a pas été utilisée comme preuve de caractère intermittent.

### Correction

- Ajout de `sqlite_release_timeout_s` (5 secondes par défaut, configurable et validé comme fini/strictement positif).
- Ajout de `_delete_with_busy_retry()` : les opérations DELETE des leases et des réservations propriétaire retentent uniquement `SQLITE_BUSY`/`SQLITE_LOCKED`, avec un busy timeout court, une pause bornée par `poll_interval` et une échéance totale.
- `ResourceLease._released` n'est positionné qu'après la réussite effective du DELETE. Si l'échéance expire, la dernière `sqlite3.OperationalError` est propagée ; la réservation n'est pas silencieusement considérée comme libérée.
- Tests : retry déterministe d'un verrou transitoire pour `lease.release()` et `release_owner()` ; test d'un verrou persistant qui vérifie le délai borné puis la possibilité de reprendre le nettoyage après libération du verrou ; validation du paramètre de timeout.

### Preuve CI finale

- **GitHub Actions run `51191744956`**, SHA `46a512d2b98e8e10d6fc979b0b5a11bcbb6885e0` : **completed / success, 4/4 jobs**.
- Windows : suite générale **54 passed / 2 skipped** ; T-008 S2 **416 passed / 56 skipped**.
- Ubuntu : suite générale **54 passed / 2 skipped** ; T-008 S2 **468 passed / 4 skipped**.
- PostgreSQL integration : **11 passed / 1 skipped / 3 deselected** ; diagnostic Linux parent-death : succès.
- Ruff format/check, analyse statique, typage et contrats d'architecture ont réussi sur les plateformes concernées.
- CI finale : https://github.com/Izahba80/SENSORIQ/actions/runs/51191744956.

### Statut général et prochaine tranche

- **Corrigé et validé :** daemon propriétaire de génération au niveau entrypoint, dispatch IPC vers une instance Supervisor persistante, idempotence de `spawn_worker`, arrêt gracieux et retry borné des suppressions SQLite.
- **Encore ouvert avant intégration systemd worker :** unité de lancement/activation du daemon réelle, backend `.service` par worker dans `Supervisor.spawn()`, `SystemdWorkerHandle` génération-aware, handshake readiness v3 du vrai `worker.py`, probes runtime WSL2.
- Le chemin Windows Popen/Job Object n'a pas été remplacé ni modifié par cette tranche.
- **Aucun merge vers `main`. C9/C10 restent ouverts.** Ce lot ne vaut ni acceptation production d'ADR-007 ni autorisation de mise en production.

## C1-G — launcher systemd du daemon Supervisor (22 décembre 2026)

### Registre de correction — baseline / après

- **Branche / rôle :** `fix/t008-adr007-controlled-integration`, intégration contrôlée T-008 / ADR-0010.
- **PR :** #12, base `spike/t-008-s2-v2-review`, ouverte, brouillon, non fusionnée.
- **Baseline avant launcher :** `692323b480a6e51b010d3dc9e45e76759e9019b3` (daemon/dispatcher déjà implémentés, pas de launcher systemd).
- **SHA final code/tests validé :** `af892d5d22ce7ef4e1d5713597c5276f08ac8193`.
- **Commits de code :** `612a79fdc9632d594f55d54151b1a116ec0218d0` (launcher + tests), `6109e2ededa34858c4b3da89cc7bcb058de3f738`, `9b70ba36549d8a973ca82736aaddd22b1087139d`, `820ac3dc4238f0193c90a22deb71983156f7a5da`, `64e7cebad422382e85f5dc08dd3cc8365c64ef64`, `da5f3da3109baf8f83298ec41fe4c3db6a7423a2`, `af892d5d22ce7ef4e1d5713597c5276f08ac8193` (format, static checks, test fixes).
- **Fichiers runtime :** `benchmarks/s2_executions/systemd_supervisor_launcher.py` (nouveau), `benchmarks/s2_executions/supervisor_daemon.py` (utilisé comme ExecStart foreground), `benchmarks/s2_executions/supervisor_identity.py`, `benchmarks/s2_executions/supervisor_ipc.py`.
- **Tests :** `benchmarks/s2_executions/tests/test_systemd_supervisor_launcher.py`.

### Correction appliquée

- **C1-G-01 — P1, démarrage manuel/absence de client launcher :** ajout de `SystemdSupervisorLauncher.start()`. Il crée une génération UUID, dérive le nom de service canonique, exécute `systemd-run --user` avec une liste d'arguments sans shell, `Type=exec`, `Restart=no`, `KillMode=control-group`, `TimeoutStartSec`, `TimeoutStopSec` et `WorkingDirectory`, puis lance `python -m benchmarks.s2_executions.supervisor_daemon` au premier plan.
- Le launcher attend `inspect_supervisor_identity(generation_id)`, vérifie la génération/unité, construit le client Unix IPC avec l'identité découverte et attend un `ping` dont la réponse doit correspondre exactement à `{'ok': True, 'generation_id': ...}` avant de publier le handle `SystemdSupervisorHandle`.
- `SystemdSupervisorHandle.call()` expose les appels RPC et `stop()` demande `shutdown`, exécute `systemctl --user stop`, puis vérifie `ActiveState` terminal, `MainPID=0` et cgroup vide.
- Si `systemd-run` échoue ou expire après soumission possible, le launcher tente un arrêt et une vérification. Si le nettoyage ne peut pas être confirmé, il l'indique explicitement plutôt que de masquer le risque d'unité orpheline.
- Le contrôle `XDG_RUNTIME_DIR` utilise `lstat` et refuse symlink, mauvais owner ou permissions trop ouvertes. Le test correspondant est indépendant de Linux et s'exécute également sous Windows.

### Tests et preuve CI

- Tests : argv sans shell et propriétés systemd ; attente d'identité + ping ; rejet d'identité d'une autre génération ; expiration de ping avec nettoyage ; arrêt et vérification cgroup/MainPID ; `systemd-run` non-zéro et timeout avec nettoyage vérifié ; erreur si nettoyage non confirmé ; runtime-dir symlink et timeouts invalides.
- **GitHub Actions run `51195914694`**, SHA `af892d5d22ce7ef4e1d5713597c5276f08ac8193` : **completed / success, 4/4 jobs**.
- Windows : suite générale **54 passed / 2 skipped** ; T-008 S2 **421 passed / 63 skipped**.
- Ubuntu : suite générale **54 passed / 2 skipped** ; T-008 S2 **480 passed / 4 skipped**.
- PostgreSQL integration : **11 passed / 1 skipped / 3 deselected**.
- Diagnostic Linux parent-death : succès. Ruff Format/Check, typage, compilation et contrats d'architecture réussis sur les deux plateformes.
- Les 63 skips Windows incluent les tests qui exigent réellement Linux/systemd ; le contrôle de symlink du runtime dir reste testé sous Windows.
- **Preuve CI finale :** https://github.com/Izahba80/SENSORIQ/actions/runs/51195914694.

### Limites et suite

- **Validé au niveau code/CI :** API launcher, construction argv, attente d'identité + RPC ping, arrêt et vérification de fin cgroup simulés.
- **Limite majeure :** les tests utilisent un runner systemd simulé et un client RPC simulé. Aucun véritable `systemd-run --user`, service `.service`, MainPID et socket daemon n'a été exercé par ce CI sous WSL2. Le diagnostic Linux parent-death séparé ne prouve pas le launcher en runtime.
- **Le backend worker reste Popen :** `Supervisor.spawn()` utilise toujours `confine.launch_confined()` et `PopenWorkerLifecycle`. Les workers ne sont pas encore des services `.service` distincts liés à l'unité Supervisor via `BindsTo`/`After`.
- Le vrai `worker.py` n'envoie pas encore la readiness v3. Le launcher valide seulement le daemon et son RPC ping ; il ne valide pas l'identité MainPID/cgroup d'un worker réel.
- **Prochaine tranche :** exécuter les probes runtime WSL2 avec le vrai launcher (start/ping/stop, timeout, SIGTERM/SIGKILL, cgroup vide et isolation de générations). Après preuve réelle, ajouter un backend systemd worker dédié + readiness v3 du vrai `worker.py`, en gardant Popen/Job Object sous Windows.
- **Aucun merge vers `main`. C9/C10 restent ouverts ; aucune acceptation production ADR-007.**

## C1-H — probe runtime réelle WSL2 du launcher Supervisor (22 décembre 2026)

### Probe fournie — exécution manuelle encore requise

- Nouveau script : `benchmarks/s2_executions/systemd_supervisor_runtime_probe.py`.
- Commande depuis la racine du dépôt, dans la distribution WSL2 : `uv run python -m benchmarks.s2_executions.systemd_supervisor_runtime_probe`.
- Prérequis contrôlés par le script : Linux/WSL2 (`WSL_INTEROP`), `XDG_RUNTIME_DIR` réel, cgroup v2 unifié et gestionnaire systemd utilisateur disponible.
- Scénario 1 : crée une base SQLite temporaire, démarre le daemon avec `SystemdSupervisorLauncher`, vérifie les propriétés systemd du MainPID/ControlGroup, effectue `ping` et `status`, crée un worker Popen de longue durée, demande `shutdown` gracieux et exige `MainPID=0` et cgroup vide.
- Scénario 2 : démarre une seconde génération avec un worker Popen dont `die_with_parent=False`, vérifie que le cgroup contient le daemon et le worker, envoie SIGKILL au MainPID par `systemctl kill`, puis exige que systemd termine l'unité et vide le cgroup.
- Le script produit un rapport JSON `success`/`failure`, avec les deux générations, les unités, MainPID, worker UUID et compteurs cgroup. Il nettoie les répertoires temporaires après les vérifications.

### État de la preuve

- **Probe ajoutée au dépôt ; exécution réelle WSL2 pas encore effectuée.** Aucun résultat de cette commande n'est revendiqué.
- Le CI GitHub valide l'analyse statique et les tests simulés du launcher, mais il ne remplace pas ce test d'intégration au gestionnaire systemd utilisateur de la machine WSL2.
- Tant que cette probe n'a pas retourné `result: success`, le raccordement du backend worker `.service` à `Supervisor.spawn()` reste bloqué. Le backend Popen/Job Object Windows demeure inchangé.
- Après exécution, joindre le JSON complet de la probe et enregistrer le SHA exact du dépôt local ainsi que le résultat système observé dans le registre d'audit.

## DOC-12 / C1-H — ajout vérifié de la sonde runtime WSL2 (23 décembre 2026)

### Finding confirmé avant correction

- **Branche :** `fix/t008-adr007-controlled-integration`, PR #12, base `spike/t-008-s2-v2-review`.
- **Baseline avant correction :** `18316732dc11d3db78e27fa39446d524bdc46e9f`.
- **DOC-12 — P2 :** `docs/HANDOFF.md` et `docs/QUALITY_REVIEW.md` annonçaient une sonde `systemd_supervisor_runtime_probe.py` et donnaient sa commande, mais le fichier était absent de l'arbre Git. La sonde `systemd_supervisor_dependency_probe.py` existante ne remplaçait pas ce test : elle vérifiait une topologie supervisor/worker synthétique, pas le vrai `SystemdSupervisorLauncher`, le daemon et le socket RPC.

### Correction et fichiers

- Ajout de `benchmarks/s2_executions/systemd_supervisor_runtime_probe.py` : prérequis Linux/cgroup v2/systemd utilisateur, base SQLite et workdir temporaires, démarrage du vrai daemon par `SystemdSupervisorLauncher`, vérification RPC `ping`/`status`, création d'un worker Popen de test et contrôle de son appartenance au cgroup du daemon.
- Scénario d'arrêt gracieux : demande RPC `shutdown`, vérifie l'unité inactive/failed, `MainPID=0`, cgroup vide et disparition des identités de processus initiales.
- Scénario SIGKILL : seconde génération, worker avec `die_with_parent=False`, SIGKILL du MainPID via `os.kill`, puis contrôle indépendant de l'état systemd, du cgroup vide et de la disparition du worker et du superviseur.
- Ajout de dix cas unitaires dans `benchmarks/s2_executions/tests/test_systemd_supervisor_runtime_probe.py` pour le parsing des propriétés systemd, la validation des chemins cgroup, le comptage récursif, `/proc/<pid>/stat` et l'identification cgroup.
- **Fichiers du lot :** `benchmarks/s2_executions/systemd_supervisor_runtime_probe.py`, `benchmarks/s2_executions/tests/test_systemd_supervisor_runtime_probe.py`, puis `docs/HANDOFF.md` et `docs/QUALITY_REVIEW.md` pour ce registre.
- Aucun changement de `src/sensoriq`, du backend worker, des dépendances, des migrations ou des workflows CI.

### Commits code/tests et validation

- Commits du lot :
  - `a23dd570d24aae7a2f993cba8088146d0cfc9b1b` — ajout de la sonde et des tests ;
  - `0be6467d41b2fba19df8ec4d90dd2d189f9d2f32` — format Ruff de la sonde ;
  - `af96d5216153572922ff0c8aab0b61da3cedbeef`, `9101bf50fb3f5ab582b702700c71765d054cc78a`, `32fce0f24a0b840221cb0156de6884d7da7c71db`, `ed4f6e42b1dbed577c8bb1be1f6ee7448fd068bf` — corrections Ruff des tests et finalisation du lot.
- **SHA code/tests validé :** `ed4f6e42b1dbed577c8bb1be1f6ee7448fd068bf`.
- **CI run `51261090797` : completed / success, 4/4 jobs** (Windows, Ubuntu, PostgreSQL et diagnostic Linux parent-death). [Run CI](https://github.com/Izahba80/SENSORIQ/actions/runs/51261090797).
- Suite T-008 S2 : Ubuntu **490 passed / 4 skipped** ; Windows **431 passed / 63 skipped**. Les nouveaux tests `test_systemd_supervisor_runtime_probe.py` passent sur les deux OS. PostgreSQL : **11 passed / 1 skipped / 3 deselected**.
- Le diagnostic Linux parent-death a réussi ; il demeure distinct du probe runtime systemd utilisateur.

### Statut et preuve encore attendue

- **DOC-12 : corrigé dans le dépôt et validé par CI 4/4.** La commande documentée correspond maintenant à un fichier présent et testé.
- **Le probe réel WSL2 n'a pas encore été exécuté.** Aucun résultat `result: success` n'est revendiqué pour systemd utilisateur ; le CI n'exécute pas ce script.
- Commande à exécuter depuis la racine de la branche dans WSL2 : `uv run python -m benchmarks.s2_executions.systemd_supervisor_runtime_probe`. Conserver le JSON complet et le SHA local avec la preuve.
- Le probe couvre le daemon systemd propriétaire et un worker Popen enfant dans le cgroup de ce daemon. Il ne valide pas les unités systemd individuelles par worker.
- **C1-C, readiness v3 du vrai worker, C9/C10 et acceptation production ADR-007 restent ouverts.** `Supervisor.spawn()` conserve le backend Popen/containment et le chemin Windows Job Object reste inchangé.
- PR #12 reste ouverte, en brouillon et non fusionnée ; `main` et PR #14 n'ont pas été modifiées.


## C1-H / DOC-12 — preuve runtime WSL2 obtenue (23 décembre 2026)

### Référence et correction préalable

- Branche : fix/t008-adr007-controlled-integration, PR #12 ouverte, en brouillon, non fusionnée ; base spike/t-008-s2-v2-review.
- Baseline du probe défaillant : d5fa0d9360f91abce596d04c1a4130e8857c313a.
- Cause racine : SystemdSupervisorLauncher.__init__() construisait python_executable avec Path(...).resolve(). Lorsque sys.executable était .venv/bin/python (symlink vers /usr/bin/python3.12), la résolution supprimait le chemin du virtualenv. Le service systemd lançait Python système et échouait sur ModuleNotFoundError: No module named 'psutil'.
- Correction : commit 96cbd769484cfe3b1eb568423ac748039af5e979, constructeur SystemdSupervisorLauncher.__init__() dans benchmarks/s2_executions/systemd_supervisor_launcher.py. Le chemin est normalisé avec os.path.abspath(os.fspath(python_path)) sans suivre le lien symbolique.
- Régression : benchmarks/s2_executions/tests/test_systemd_supervisor_launcher.py::test_start_preserves_virtualenv_python_symlink_in_systemd_command vérifie que l'argv systemd contient le chemin d'entrée du virtualenv et non la cible résolue.
- CI run 51270566336 : completed / success, 4/4 jobs. Ubuntu T-008 S2 : 491 passed / 4 skipped ; Windows T-008 S2 : 431 passed / 64 skipped (le test POSIX du symlink est ignoré sous Windows). PostgreSQL et diagnostic Linux parent-death réussis. Run : https://github.com/Izahba80/SENSORIQ/actions/runs/51270566336.

### Preuve runtime réelle sous WSL2

- Environnement : Ubuntu 24.04.5 LTS / WSL2, systemd utilisateur 255.4-1ubuntu8.17, UID 1000, cgroup v2, XDG_RUNTIME_DIR=/run/user/1000.
- HEAD local vérifié : 96cbd769484cfe3b1eb568423ac748039af5e979. Interpréteur : /home/dell/SENSORIQ_T008_LINUX/.venv/bin/python ; psutil=7.2.2.
- Commande : uv run python -m benchmarks.s2_executions.systemd_supervisor_runtime_probe.
- Rapport : result=success, cleanup_errors=[], preflight=prérequis Linux/systemd disponibles, environment=wsl2, manager=user.

#### Scénario 1 — arrêt gracieux

- Génération : 6d5143cf318c48cd9791774455b0e421.
- Unité : sensoriq-supervisor-6d5143cf318c48cd9791774455b0e421.service.
- MainPID : 14237 ; worker PID : 14244 ; worker vivant avant l'arrêt.
- État systemd final : inactive/dead, MainPID=0, ControlGroup vide.
- Identités vérifiées : supervisor_gone=true, worker_gone=true.

#### Scénario 2 — SIGKILL du MainPID

- Génération : c7acfeab858a4338bb9bcb4d16372f15.
- Unité : sensoriq-supervisor-c7acfeab858a4338bb9bcb4d16372f15.service.
- MainPID : 14250 ; worker PID : 14257 ; worker vivant avant SIGKILL.
- État systemd final : failed/failed, résultat attendu après SIGKILL du MainPID ; MainPID=0, ControlGroup vide.
- Identités vérifiées : supervisor_gone=true, worker_gone=true.

### Conclusion, portée et statuts

- C1-H — preuve runtime du launcher/daemon sous WSL2 : validée pour les deux scénarios couverts. Le vrai launcher a démarré deux générations via systemd-run --user ; la readiness RPC ping a réussi ; le worker de test a appartenu au cgroup du daemon ; l'arrêt normal et le SIGKILL ont éliminé superviseur et worker ; le nettoyage n'a signalé aucune erreur.
- L'état systemd failed après SIGKILL est attendu et ne constitue pas un échec : le processus principal a été tué de force. Les preuves de terminaison sont MainPID=0, ControlGroup vide et les deux identités de processus disparues.
- Portée limitée à Ubuntu 24.04.5 / WSL2 et au prototype exécuté. Le worker reste lancé par le backend Popen dans le cgroup de l'unité daemon ; aucun service systemd distinct par worker n'a été testé.
- Ne pas fermer C1-C, readiness v3 du vrai worker.py, AUD-01 à AUD-06, ni les gates C9/C10 de production : Supervisor.spawn() n'est pas encore raccordé au backend worker systemd.
- Le correctif d'interpréteur et la sonde runtime ne constituent pas l'acceptation finale d'ADR-007. PR #12 reste ouverte, en brouillon et non fusionnée ; main et PR #14 restent inchangées.


## C1-C / C1-I — audit de l'intégration du backend worker systemd (lecture seule, 23 décembre 2026)

### Baseline et preuves disponibles

- Branche fix/t008-adr007-controlled-integration ; PR #12 vers spike/t-008-s2-v2-review, ouverte/en brouillon/non fusionnée.
- Baseline : HEAD documentaire cf954a937c48c9f5ef8e7829f2a1fca8b0624add ; code/tests 96cbd769484cfe3b1eb568423ac748039af5e979.
- CI code 51270566336 : succès 4/4 ; Ubuntu T-008 S2 491 passed / 4 skipped ; Windows 431 passed / 64 skipped.
- CI documentaire 51349567826 sur cf954a9 : succès 4/4.
- Preuve WSL2 : C1-H validé pour l'unité daemon et un worker Popen enfant, arrêt normal et SIGKILL. Cette preuve n'inclut pas une unité systemd distincte par worker.
- Revue strictement en lecture seule ; aucun fichier de code produit modifié.

### Registre des constats confirmés

| ID | Priorité | Finding confirmé à cf954a9 | Statut |
|---|---|---|---|
| C1-C-01 | P1 | Supervisor.spawn() reste Popen + confine.launch_confined() + PopenWorkerLifecycle ; aucun backend injectable. SupervisorDaemon n'injecte pas son identité/génération dans Supervisor. | Ouvert |
| C1-C-02 | P1 | Le codec readiness v3 et le contrôleur existent, mais worker.py ne reçoit pas de paramètres readiness et n'appelle pas send_readiness(). Le handshake réel ne peut pas aboutir. | Ouvert |
| C1-C-03 | P1 | SystemdWorkerController vérifie l'état et le cgroup du supervisor mais ne consomme pas SupervisorIdentity ni ne vérifie que son MainPID est le processus contrôleur courant. | Ouvert |
| C1-C-04 | P1 | memory_max_bytes est obligatoire dans le contrôleur ; aucune correspondance normative n'existe avec mem_limit_mb, os_limit_mb/os_mechanism et memory_budget_bytes. | Ouvert |
| C1-C-05 | P2 | Le monitor étiquette lifecycle.memory_usage_mb() en peak_rss_mb/rss_watchdog ; l'adaptateur systemd renvoie memory.current du cgroup. Source et portée seraient mal étiquetées. | Ouvert |
| C1-C-06 | P2 | Le backend Popen écrit stdout dans WorkerHandle.log_path ; le contrôleur systemd n'a pas de contrat log_path/StandardOutput/StandardError par worker. | Ouvert |
| C1-C-07 | P1 | Pas de test end-to-end qui raccorde Supervisor.spawn() à SystemdWorkerController et au vrai worker ; les tests du contrôleur sont simulés et la sonde WSL2 ne couvre pas BindsTo/After ni readiness du vrai worker. | Ouvert |

### Vérification du contrat lifecycle

SystemdServiceWorkerLifecycle expose bien pid, returncode, alive, wait, terminate, contains, active_processes, wait_for_empty, memory_usage_mb et close. Le défaut précédemment suspecté de wait_for_empty absent n'est pas confirmé dans cette révision. Le point bloquant est l'absence de branchement au superviseur et du handshake du worker réel, non une méthode manquante de l'adaptateur.

### Fichiers / zones examinés

- benchmarks/s2_executions/supervisor.py : WorkerHandle, constructeur, spawn(), monitor, memory watchdog, kill(), wait_all(), close().
- benchmarks/s2_executions/supervisor_daemon.py : capture SupervisorIdentity et construction de Supervisor sans backend/génération injectés.
- benchmarks/s2_executions/systemd_controller.py : start_worker(), _supervisor_cgroup(), dépendances BindsTo/After, MemoryMax et attente readiness.
- benchmarks/s2_executions/systemd_lifecycle.py : implémentation complète de SystemdServiceWorkerLifecycle.
- benchmarks/s2_executions/worker.py : parsing CLI et main() sans readiness v3.
- benchmarks/s2_executions/readiness.py, readiness_systemd.py et readiness_transport.py : protocole v3, authentification SO_PEERCRED et serveur socket à usage unique.
- docs/T008_SYSTEMD_BACKEND_CONTRACT.md et docs/adr/0010-systemd-worker-lifecycle.md : contrat cible et limites de production.

### Dépendances, conflits et séquencement

- Dépendances : backend injectable ; propagation d'identité de génération ; token readiness à usage unique hors argv ; readiness du vrai worker avant claim ; correspondance MemoryMax/métriques ; contrat de logs ; tests multiprocessus et WSL2.
- Aucun conflit de branche observé. Aucun fichier de code produit modifié pendant cette revue.
- Prochaine tranche de correction à préparer après clôture de l'audit : identité + backend injectable + canal/readiness v3 du worker réel, puis tests intégrés et runtime. Les choix mémoire/journaux doivent être décidés dans le même lot de conception afin de ne pas créer de contrat incompatible.
- AUD-01 à AUD-06, C9/C10 et acceptation ADR-007 restent ouverts ; aucune fusion vers main.


## Correction C1-C-01 — frontière de backend injectable (23 décembre 2026)

### Baseline avant correction

- Branche fix/t008-adr007-controlled-integration, PR #12 ; base spike/t-008-s2-v2-review.
- SHA avant correction : d9efd1d1dd1f6bb61c14355d2bbd7ab13c27ca7f.
- Finding : Supervisor.spawn() instancie directement le confinement et lance Popen ; aucune injection de backend n'existe.

### Corrections / fichiers / commits

- 0cf8bbe5a9dea84d2620d0a5907de5e8ca811f0f — contrat WorkerBackend et WorkerLaunchSpec ; extraction du comportement existant dans PopenWorkerBackend.
- afdedfe56850535dc7093e1db0b6342b8ff64f89 — import WorkerBackend en TYPE_CHECKING.
- 94bd0c5821113f60252e17ec53ad835819ebe4bd — retrait de l'import inutilisé dans tests/test_supervisor.py.
- 334fee55dbb2650d68fc168f3f905b1792f480f7 — assertion portable pour l'exécutable Windows python.exe.
- Fichiers : benchmarks/s2_executions/supervisor.py ; benchmarks/s2_executions/worker_backend.py (nouveau) ; benchmarks/s2_executions/popen_worker_backend.py (nouveau) ; benchmarks/s2_executions/tests/test_supervisor.py.

### Contrat post-correction

- WorkerBackend.launch(WorkerLaunchSpec) fournit la frontière de création des workers au Supervisor.
- Sans backend injecté, PopenWorkerBackend reste le backend par défaut.
- Le Popen backend garde les limites process/agrégées distinctes, launch_confined(), le lancement suspendu, la reprise et PopenWorkerLifecycle.
- Le test test_supervisor_spawn_uses_injected_worker_backend confirme la réception de la spécification et l'enregistrement du WorkerHandle sur Windows et Ubuntu.

### Anomalies intermédiaires / CI

- Run 51351767128 : F401 WorkerBackend inutilisé, corrigé par TYPE_CHECKING.
- Run 51352005542 : F401 encore présent dans le test, import retiré.
- Run 51352248747 : assertion endswith("python") incompatible avec python.exe, test rendu portable.
- Run 51352834219 : **completed / success, 4/4 jobs** ; Windows **432 passed / 64 skipped** ; Ubuntu **492 passed / 4 skipped** ; PostgreSQL et diagnostic Linux parent-death réussis.
- CI : https://github.com/Izahba80/SENSORIQ/actions/runs/51352834219.

### Statut après correction

- C1-C-01 : **partiellement corrigé**. L'injection est disponible ; aucun SystemdWorkerBackend n'est encore instancié par SupervisorDaemon.
- C1-C-02 à C1-C-07 restent ouverts. Le vrai worker ne publie pas readiness v3 ; aucun service systemd par worker n'est encore testé dans le chemin Supervisor.spawn().
- Comportement Popen/containment par défaut conservé ; Windows Job Object inchangé.
- PR #12 ouverte/en brouillon/non fusionnée ; main, PR #14, AUD-01 à AUD-06, C9/C10 et acceptation ADR-007 inchangés.


## Correction C1-C-02 — readiness v3 du vrai worker (23 décembre 2026)

### Baseline avant correction

- SHA code/docs de départ : 9d3b5ef58a52e88d2586edbaeea0cccfd8fb665a.
- Le codec readiness v3, readiness_systemd.py et readiness_transport.py existaient déjà, mais worker.py ne transmettait pas de trame readiness. Le contrôleur attendait un handshake que le vrai worker ne pouvait pas fournir.

### Implémentation et fichiers

- c62533aff213182e79bade4207908af864a24ca1 — worker.py accepte six options readiness optionnelles ; ajoute validation tout-ou-rien, vérification unité canonique, lecture d'un token file privé, encodage et envoi readiness v3. Ajout de tests/test_worker_readiness.py.
- 4c7d7d558ea36a69dc57c22893477c2fa49c2051 — format Ruff des décorateurs de tests.
- 80d49b2328a17516cb2f870e73f5e539802de265 — correction lint S105/RUF043/I001.
- be8a4a88a67b488456bbe075b0115401bc694467 — getattr(..., None) pour garder les anciennes fixtures Namespace compatibles.
- Fichiers : benchmarks/s2_executions/worker.py ; benchmarks/s2_executions/tests/test_worker_readiness.py (nouveau).

### Sécurité et ordre de readiness

- Paramètres tous absents = comportement Popen actuel inchangé ; dès qu'un paramètre readiness apparaît, les six doivent être fournis.
- UUID worker doit correspondre à worker_id ; worker_unit doit être exactement le nom canonique calculé depuis generation_id et worker_uuid.
- Le token ne passe pas sur argv. Il est lu depuis un fichier regular, possédé par EUID, permissions 0600 strictes, dans un répertoire 0700 possédé par EUID. O_NOFOLLOW refuse symlink ; inode/dev sont revalidés avant suppression du fichier.
- Le worker envoie la trame v3 contenant génération, UUID worker, instance, token, PID noyau déclaré et unité canonique.
- Le send_readiness a lieu après préimports, gouverneur, ouverture DB et mesure RSS de base ; avant l'entrée dans la boucle de claim et avant le premier store.claim().
- Cinq tests : handshake réel et ordre avant claim ; token file consommé/supprimé ; refus fichier trop ouvert ; refus symlink ; rejet configuration incomplète et unité incohérente.

### Historique des anomalies intermédiaires

- Run 51354251225 / c62533a : échec Ruff format sur fichier test.
- Run 51354528355 / 4c7d7d5 : échecs Ruff S105, RUF043, I001.
- Run 51354803693 / 80d49b2 : échec d'un test existant worker_startup car son SimpleNamespace n'avait pas les nouveaux attributs optionnels. Corrigé par getattr avec défaut None.
- Ces runs restent documentés comme échecs intermédiaires.

### Validation finale

- SHA : be8a4a88a67b488456bbe075b0115401bc694467.
- CI run 51355116464 : **completed / success, 4/4 jobs**. Ubuntu T-008 S2 **497 passed / 4 skipped** ; Windows **434 passed / 67 skipped**. PostgreSQL et diagnostic Linux parent-death réussis.
- Les trois tests Linux-only sont skip sous Windows ; les deux tests de validation CLI readiness passent sur Windows.
- Run CI : https://github.com/Izahba80/SENSORIQ/actions/runs/51355116464.

### Statut

- C1-C-02 **partiellement corrigé** : capacité readiness v3 du vrai worker implémentée et testée ; pas encore raccordée au contrôleur ni appelée par un backend systemd.
- C1-C-01 partiel ; C1-C-03 à C1-C-07 ouverts. Aucun worker systemd distinct n'a été lancé par Supervisor.spawn() dans cette tranche.
- Popen et Windows Job Object restent les chemins par défaut. PR #12 non fusionnée ; main/PR #14 inchangées ; AUD-01 à AUD-06, C9/C10 et acceptation ADR-007 restent ouverts.


## Correction C1-C-03 à C1-C-06 — backend systemd worker opt-in (23 décembre 2026)

### Baseline et référence

- Branche fix/t008-adr007-controlled-integration, PR #12 ouverte/en brouillon/non fusionnée vers spike/t-008-s2-v2-review.
- Baseline avant backend worker : 5112fdb0e84d0d17b0b1541cc147564c7f79cfb9 ; code readiness worker et WorkerBackend injectable présents, backend systemd non raccordé.
- SHA final du lot : 249308f892d0a336dcca73dc234b7963dd7ae728.
- CI finale 51360938020 : success 4/4 ; Ubuntu T-008 486/4 skipped, Windows T-008 418/72 skipped, PostgreSQL et diagnostic Linux réussis.

### Registre des corrections

| Finding | Correction code/CI | Statut précis après lot |
|---|---|---|
| C1-C-01 P1 — backend non raccordé | SystemdWorkerBackend ajouté et injecté dans SupervisorDaemon seulement via worker_backend=systemd ; Popen reste le défaut. | Implémentation opt-in en place ; runtime worker service à prouver. |
| C1-C-02 P1 — readiness v3 absente du vrai worker | Worker réel émet readiness v3 ; backend prépare socket et token privé puis attend le contrôleur. | Branchement code/CI fait ; handshake réel systemd WSL2 encore à prouver. |
| C1-C-03 P1 — propriété owner insuffisante | SupervisorIdentity transmise au backend/contrôleur ; vérification /proc avant/après ; MainPID et ControlGroup de l'unité comparés au snapshot. | Code/CI corrigés ; preuve runtime réelle worker-service non acquise. |
| C1-C-04 P1 — politique MemoryMax non définie | Mode systemd exige systemd_worker_memory_max_bytes positif et pose MemoryMax + MemorySwapMax=0. | Code/CI corrigés ; test kernel MemoryMax réel worker encore requis. |
| C1-C-05 P2 — RSS/cgroup confondus | memory_usage_source process_tree_rss vs cgroup_memory_current ; DTO memory_source/peak_memory_mb et métadonnées adaptées. | Code/CI corrigés ; validation runtime des métriques cgroup restante. |
| C1-C-06 P2 — log worker non défini | StandardOutput/StandardError=append:log_path, log file owner EUID / mode 0600. | Code/CI corrigés ; lecture réelle log de service encore à confirmer. |
| C1-C-07 P1 — intégration end-to-end manquante | Tests unitaires backend/controller/daemon simulés ajoutés ; aucun WSL2 per-worker .service encore exécuté. | Ouvert. |

### Fichiers principaux et responsabilités

- benchmarks/s2_executions/systemd_worker_backend.py : création génération/worker, token privé, fichier log, readiness v3, vérification identité owner.
- benchmarks/s2_executions/systemd_controller.py : service transient, BindsTo/After, MainPID/ControlGroup, MemoryMax, readiness peer, log.
- benchmarks/s2_executions/systemd_lifecycle.py : lifecycle systemd, wait/stop/cgroup/memory.current.
- benchmarks/s2_executions/supervisor.py : WorkerBackend injecté, Memory source, métriques et chemin/log absolus.
- benchmarks/s2_executions/supervisor_daemon.py : mode CLI opt-in, Popen par défaut.
- benchmarks/s2_executions/supervisor_dispatcher.py : DTO backend-neutral avec memory_source et peak_memory_mb.
- Tests : test_systemd_worker_backend.py, test_systemd_controller.py, test_systemd_lifecycle.py, test_supervisor_daemon.py, test_supervisor.py, test_supervisor_dispatcher.py.

### Historique des anomalies CI corrigées

- 51359087894 : Ruff Format.
- 51359343404 : décorateur Ruff Format encore non conforme.
- 51359634317 : B904, S108, F811, I001.
- 51359952483 : Ruff Format d'un bloc pytest.raises.
- 51360168527 : Ruff I001.
- 51360392797 : tests controller Windows, working_directory /workspace n'était pas un chemin absolu Windows.
- Correctifs associés dans les commits successifs de la branche ; pas de règles Ruff neutralisées.

### Validation finale

- Run 51360938020 : completed / success, 4/4 jobs.
- Ubuntu suite générale : 54 passed / 2 skipped ; T-008 S2 : 486 passed / 4 skipped.
- Windows suite générale : 54 passed / 2 skipped ; T-008 S2 : 418 passed / 72 skipped. Trois tests systemd worker backend Linux-only ignorés sous Windows ; tests controller simulés passent.
- PostgreSQL integration et diagnostic Linux parent-death réussis.
- CI : https://github.com/Izahba80/SENSORIQ/actions/runs/51360938020.

### Conclusion / gates

- C1-C-01 et C1-C-02 : raccordement code en place en mode opt-in ; pas encore de preuve systemd runtime par worker.
- C1-C-03 à C1-C-06 : implémentations code et CI présentes ; validations runtime par worker restent à obtenir.
- C1-C-07 : ouvert. Le test WSL2 doit lancer le vrai chemin SupervisorDaemon/IPC/Supervisor.spawn/SystemdWorkerBackend, vérifier le service worker, BindsTo/After, MainPID/ControlGroup, readiness, limites mémoire, logs et nettoyage après SIGKILL.
- C1-H précédent ne clôt pas C1-C-07 : il avait validé le daemon et un worker Popen enfant dans son cgroup, pas des unités worker individuelles.
- AUD-01 à AUD-06 et C9/C10 restent ouverts, ADR-007 n'est pas accepté en production. PR #12 non fusionnée ; main et PR #14 inchangées.


## Extension C1-C-07 — sonde du vrai service worker systemd (23 décembre 2026)

### Référence et changement

- Branche : `fix/t008-adr007-controlled-integration`, PR #12 ouverte/en brouillon/non fusionnée, base `spike/t-008-s2-v2-review`.
- HEAD de départ de cette extension : `2d7c28bfc94bd61a68181b7b2a81f64e8f5c7668`.
- Le launcher prend en charge `worker_backend_mode="systemd"` et exige un plafond `systemd_worker_memory_max_bytes` explicite ; le mode par défaut reste Popen.
- Commit de la sonde étendue : `091af1058952bde542e0a29e38dbb368d3a4cbda`.
- Fichier code modifié : `benchmarks/s2_executions/systemd_supervisor_runtime_probe.py`.

### Contrôles ajoutés à la sonde

- Le daemon est démarré avec le backend worker systemd explicite et un MemoryMax de 512 MiB.
- L'appel RPC `spawn_worker` doit retourner un worker vivant dont la source mémoire est `cgroup_memory_current`, attestant le chemin de lancement réel attendu.
- La sonde reconstruit le nom canonique de l'unité depuis la génération et le UUID worker, puis contrôle le MainPID et le ControlGroup de cette unité ; le cgroup worker doit être distinct du cgroup daemon et correspondre au cgroup déclaré dans `/proc/<pid>/cgroup`.
- Les propriétés contrôlées comprennent MemoryMax, MemorySwapMax=0, KillMode=control-group, BindsTo et After. Le fichier de log doit être un fichier régulier, possédé par l'EUID, mode 0600 ; StandardOutput et StandardError doivent pointer vers ce fichier.
- Les scénarios d'arrêt normal et de SIGKILL du MainPID attendent chacun la terminaison de l'unité worker, MainPID=0, la disparition du PID et zéro processus dans le cgroup worker.

### Validation au moment de l'inscription

- CI du commit `091af1058952bde542e0a29e38dbb368d3a4cbda` : run `51363867023`, en cours au moment de cette inscription.
- La sonde WSL2 n'a pas encore été exécutée sur ce commit. La preuve C1-H antérieure, limitée à un worker Popen enfant dans le cgroup daemon, ne couvre pas cette nouvelle intégration.
- C1-C-07 reste **ouvert** jusqu'à réussite de la sonde WSL2 avec `result=success`, `cleanup_errors=[]`, et aucun PID résiduel dans les unités/cgroups worker.
- AUD-01 à AUD-06, C9/C10 et l'acceptation production ADR-007 restent ouverts. Aucun merge ; `main` et PR #14 inchangées.


### Complément — vérification de la configuration systemd effective et CI finale (23 décembre 2026)

- Commit `ac8d2d8a06e0049c7b178d5a230f40ffa9ea413d` : `SystemdWorkerController._worker_properties()` relit désormais `Type`, `WorkingDirectory`, `StandardOutput` et `StandardError` de l'unité créée et les compare à la configuration demandée avant de poursuivre le handshake. Des tests négatifs rejettent les écarts sur chacun de ces champs.
- Commit `091af1058952bde542e0a29e38dbb368d3a4cbda` : extension de la probe runtime au vrai service worker indépendant.
- Commit `9229be3a076183bbb756fa73f0563bdbcdf2d42a` : correction de formatage Ruff de la probe, sans changement fonctionnel.
- CI finale sur le HEAD code `9229be3a076183bbb756fa73f0563bdbcdf2d42a` : run `51364366808`, **completed / success, 4/4 jobs**.
  - Ubuntu : Ruff format/check réussis ; suite générale 54 passed / 2 skipped ; T-008 S2 495 passed / 4 skipped.
  - Windows : Ruff format/check réussis ; suite générale 54 passed / 2 skipped ; T-008 S2 422 passed / 77 skipped.
  - PostgreSQL integration : 11 passed / 1 skipped / 3 deselected.
  - Diagnostic Linux parent-death : success.
  - Build frontend, lint et contrôle npm audit : réussis ; npm audit a trouvé 0 vulnérabilité.
- Le HEAD de la branche inclut ensuite les mises à jour documentaires de cette fiche ; le run `51364366808` valide exactement le SHA code `9229be3a076183bbb756fa73f0563bdbcdf2d42a`, antérieur aux seuls commits de documentation.
- **Limite non levée :** la sonde runtime worker-systemd n'est pas exécutée dans les jobs CI. Elle doit être lancée sur Ubuntu 24.04.5 / WSL2 afin de prouver readiness v3 réelle, unité worker distincte, MemoryMax, cgroup et nettoyage après arrêt normal/SIGKILL.
- Statut : C1-C-01 à C1-C-06 disposent maintenant du branchement code et de tests CI, dont la vérification effective des propriétés d'unité ; C1-C-07 reste **ouvert jusqu'à la preuve WSL2**. Le backend systemd reste opt-in, Popen reste le défaut. Aucun merge ; PR #12 ouverte/en brouillon, `main` et PR #14 inchangées. AUD-01 à AUD-06, C9/C10 et l'acceptation production ADR-007 restent ouverts.


## Diagnostic runtime WSL2 C1-C-07 — premier échec du worker systemd (23 décembre 2026)

### Référence du test et environnement observé

- Branche locale de validation : `validation/t008-c1c-worker-runtime-20261223`.
- SHA testé : `9892703f7a978a9509e4515c3ae9e2213fe1fd37` (HEAD de `fix/t008-adr007-controlled-integration` au moment du test).
- Commandes Ruff : `uv run ruff format --check` et `uv run ruff check` réussies.
- La sonde a passé le préflight Linux/systemd, démarré le daemon et réussi les RPC ping/status, puis reçu `worker.spawn_failed` pour le premier `spawn_worker`.
- Le daemon de cette génération a été démarré à 16:14:05.763541 et arrêté à 16:14:05.916726 le 23 décembre 2026 ; cette chronologie indique un échec rapide, sans établir à elle seule la commande ou l'étape fautive.

### Preuves et limites

- Fichier `normal-work/2a17802a3e4f4837a3c321dea5db4dc5.log` créé avec le mode `0600`, mais vide (0 octet).
- `journalctl` ne contient aucune entrée pour l'unité worker attendue `sensoriq-worker-b7405359fa254e439ff4473b4639c28b-2a17802a3e4f4837a3c321dea5db4.service` ; `systemctl --user list-units` ne retourne aucune unité worker correspondante.
- Le RPC ne renvoie que le code générique `worker.spawn_failed`. Avant cette correction, `SupervisorRpcDispatcher._spawn_worker()` mettait en cache et renvoyait l'erreur générique sans journaliser l'exception originale ; la cause racine n'était donc pas observable dans le journal du daemon.
- Le contrôleur `memory` est délégué : `cgroup.controllers` inclut `memory` et `cgroup.subtree_control` inclut `memory` jusqu'à `user@1000.service/app.slice`. Cela écarte l'absence totale de délégation mémoire, mais ne prouve pas que toutes les propriétés du service transitoire sont acceptées.
- L'unité échouée `sensoriq-supervisor-c7acfeab858a4338bb9bcb4d16372f15.service` appartient au scénario SIGKILL précédent (14:54:20, `Result=signal`, `ExecMainStatus=9`) ; elle n'est pas l'unité de la génération du test courant.
- `cleanup_errors=[]` de la sonde ne constitue pas une preuve de nettoyage du worker lors de cet échec : son registre local `active_units` ne suit que les unités daemon dont le démarrage a abouti.

### Instrumentation ajoutée pour la prochaine exécution

- `benchmarks/s2_executions/supervisor_dispatcher.py` : l'exception interne de `spawn_worker` est désormais journalisée au niveau ERROR avec traceback, `generation_id` et `request_id`. Le message transmis par RPC demeure générique et ne révèle pas le détail interne.
- `benchmarks/s2_executions/tests/test_supervisor_dispatcher.py` : le test d'échec vérifie que le détail interne apparaît dans les logs, reste absent de l'erreur RPC, et qu'une répétition idempotente ne relance pas le spawn.
- La cause racine reste **à confirmer**. La prochaine exécution WSL2 doit lire le journal de l'unité daemon immédiatement après l'échec afin d'identifier l'exception d'origine.
- C1-C-07 reste **ouvert** : aucune preuve de service worker actif, de readiness v3 réelle ou de nettoyage cgroup après échec n'est acquise. Aucun merge ; `main` et PR #14 inchangées ; ADR-007 n'est pas accepté en production.


## Correctif runtime WSL2 — argument vide dans la commande worker systemd (23 décembre 2026)

### Baseline et reproduction

- Branche PR : `fix/t008-adr007-controlled-integration`, SHA reproduit `6b229a60e29f71b8e529ad5c237f8ebcadbb624c`.
- Run CI `51368425586` sur cette baseline : succès 4/4 (diagnostic Linux, PostgreSQL, Ubuntu, Windows). Cette CI ne lance pas la sonde runtime worker systemd.
- Sonde WSL2 : le daemon systemd démarre et les RPC ping/status répondent ; le premier `spawn_worker` échoue avec `worker.spawn_failed`.
- Traceback journalisé après ajout de l'observabilité : `systemd_controller.py:432`, `ValueError: command doit contenir des arguments non vides et sans NUL`.

### Cause racine confirmée

- `Supervisor.spawn()` définit `preimport: str = ""`, mais ajoutait systématiquement `"--preimport", preimport` à argv.
- Sans préimport demandé, cela transmettait un argument vide au backend systemd.
- Le contrôleur rejetait correctement cette argv avant tout appel effectif à `systemd-run`. Le worker n'a donc pas été créé ; l'absence de journal worker et d'unité worker est cohérente avec cet échec précoce.
- La délégation mémoire cgroup n'est pas la cause de cet échec. Le contrôleur doit conserver le rejet strict des arguments vides et des NUL.

### Correction implémentée

- `benchmarks/s2_executions/supervisor.py` : l'option `--preimport` est maintenant ajoutée uniquement si `preimport` est non vide. Le parseur worker conserve son défaut `""`, donc le comportement sans préimports reste inchangé.
- `benchmarks/s2_executions/tests/test_supervisor.py` : le test du backend injecté vérifie l'absence de `--preimport` et de tout argument vide/NUL par défaut ; un test dédié vérifie que les préimports configurés sont toujours transmis.
- Commits source/tests actuellement poussés : `14a1578d3614327864e81605593d9072a5dcb6cc`, `23a76558e390cceb8df182c34d32c4c70ad760f7`, puis `6f64aa825e5ae5fa478f87244c9251b80cc0f2ec` pour rendre explicite le contrôle du caractère NUL dans les assertions.

### Statut et prochaine preuve

- Le correctif est poussé sur la branche de PR, mais ses tests locaux et sa CI doivent encore être exécutés sur le nouveau HEAD.
- Relancer ensuite la sonde WSL2. Le succès doit établir le démarrage du vrai service worker, la readiness v3 authentifiée, les propriétés systemd/MemoryMax, le cgroup distinct, puis l'arrêt normal et le SIGKILL du superviseur avec processus absent et cgroup vide.
- C1-C-07 reste **ouvert** jusqu'à obtention de ces preuves. Le run CI vert sur la baseline `6b229a6` ne valide pas les nouveaux commits. Aucun merge ; `main` et PR #14 restent inchangées ; ADR-007 n'est pas accepté en production.


## Diagnostic runtime WSL2 — rejet de JobTimeoutSec par systemd 255.4 (23 décembre 2026)

### Baseline et preuve

- SHA testé : `6a41cc4b634fe1fb520b0c9e212b073c01a8187f`; CI de ce SHA : run `51370523919`, succès 4/4.
- Après correction de l'argument vide, le backend atteint `systemd-run`, mais celui-ci refuse la propriété `JobTimeoutSec` :
  `Cannot set property JobTimeoutUSec, or unknown property.`
- Le traceback provient de `systemd_controller.py` dans `SystemdWorkerController.start_worker()`, pendant `self._run(args)`. Aucun service worker n'est créé.
- Vérification du code upstream systemd v255.4 : dans `src/core/dbus-unit.c`, le handler `JobTimeoutUSec` appelle `bus_set_transient_usec_fix_0()` mais ne retourne pas son résultat ; il tombe ensuite dans la voie générique « property read-only/unknown ». Le handler `JobRunningTimeoutUSec` retourne correctement son résultat. Référence : https://github.com/systemd/systemd/blob/v255.4/src/core/dbus-unit.c#L2195-L2206.
- Il s'agit d'un défaut du traitement des propriétés transitoires dans systemd 255.4, pas d'une erreur de syntaxe propre au worker SensorIQ ni d'une délégation cgroup manquante.

### Correction appliquée sur la branche PR #12

- `benchmarks/s2_executions/systemd_controller.py` : suppression de `--property=JobTimeoutSec=...` du lancement transitoire.
- Les délais de démarrage restent bornés par `JobRunningTimeoutSec` et `TimeoutStartSec`. Les délais de nettoyage restent imposés par le contrôleur via `cleanup_timeout`, `_cleanup_failed_start()` et ses attentes bornées.
- `benchmarks/s2_executions/tests/test_systemd_controller.py` : test du contrat d'arguments vérifiant l'absence de `JobTimeoutSec` et la présence des deux délais de démarrage.
- Commits : `78420161232db078297c5fec60cbb4f954dfeb86` (contrôleur), `cf9d7cf971a6d0edadd3cf00eb51321e183c4f1e` (test).

### Statut

- Correctif poussé ; tests locaux et CI sur le nouveau HEAD encore à exécuter.
- La prochaine sonde WSL2 doit confirmer création de l'unité, readiness v3, MemoryMax, cgroup distinct, arrêt normal et nettoyage SIGKILL.
- C1-C-07 reste **ouvert**. Aucun merge ; `main` et PR #14 inchangées ; ADR-007 n'est pas accepté en production.

## Diagnostic runtime WSL2 — propriétés StandardOutput/StandardError systemd 255.4 (23 décembre 2026)

### Reproduction et cause racine confirmée

- Baseline reproduite : SHA `f17e355923837b452dcdf393c07152c7b76c4694`, WSL2 Ubuntu 24.04 avec systemd `255.4-1ubuntu8.18`.
- Le daemon lance l'unité transitoire worker ; le journal systemd affiche successivement `Started sensoriq-worker-...` puis son arrêt immédiat.
- Traceback du dispatcher : `benchmarks/s2_executions/systemd_controller.py`, `SystemdWorkerController.start_worker()` → `_worker_properties()`, rejet de `StandardOutput` car la valeur observée diffère de la configuration demandée.
- Cause : sous systemd 255.4, les propriétés D-Bus `StandardOutput` et `StandardError` exposent le mode de sortie (ici `append`), pas le chemin du fichier. Le contrôleur comparait incorrectement le résultat à `append:/chemin/worker.log`.
- Confirmation dans le code upstream systemd v255.4 : `src/core/dbus-execute.c`, vtable `StandardOutput` / `StandardError` liée à `bus_property_get_exec_output`. La configuration de chemin est stockée séparément. Référence : https://github.com/systemd/systemd/blob/v255.4/src/core/dbus-execute.c#L1014-L1018.
- L'échec n'indique donc ni un refus de création de l'unité, ni un défaut du fichier journal : il provient du contrat de vérification du contrôleur.

### Correction implémentée sur PR #12

- `benchmarks/s2_executions/systemd_controller.py`, `_worker_properties()` : vérifier `StandardOutput=append` et `StandardError=append`, valeurs de mode effectivement fournies par systemd.
- Le chemin effectif n'est pas abandonné : nouvelle méthode `_verify_worker_stdio()`, appelée après l'authentification readiness v3 et avant de publier le handle.
- `_verify_worker_stdio()` vérifie que le journal existe et est un fichier régulier, que ses permissions restent `0600` sous POSIX, puis que les fd 1 et 2 du PID worker pointent vers le même fichier (comparaison `st_dev`/`st_ino`) et possèdent le bit `O_APPEND` d'après `/proc/<pid>/fdinfo/{1,2}`.
- `benchmarks/s2_executions/tests/test_systemd_controller.py` : la fixture `systemctl show` représente désormais les propriétés comme `append`; tests positifs du chemin configuré et du contrôle des descripteurs ; cas négatifs pour mauvaise cible de fd et absence de `O_APPEND`.
- Commits sur PR #12 : `073c7569e182b68615a45a617568713f604f3659` (contrôleur et tests), `c9eaf06b8617d6e36c6659c95528822cba9f5f29` (format Ruff), `ea6b1ec8144220f54ba806079942d0cd8806de94` (fixture systemd corrigée : `StandardOutput=append`, sans préfixer une seconde fois par `append:`).

### Tests et CI sur le correctif

- Run GitHub Actions `51375090352` : succès 4/4 sur le code HEAD `ea6b1ec8144220f54ba806079942d0cd8806de94`.
- Ubuntu : 498 tests passés, 4 ignorés ; formatage, Ruff, types, contrats d'architecture et tests généraux passés.
- Windows : 425 tests passés, 77 ignorés ; formatage, analyse statique, types, contrats d'architecture et tests passés. Les scénarios systemd/Linux-only sont ignorés sur Windows.
- PostgreSQL integration : succès ; Linux parent-death diagnostic : succès.
- Le test CI parent-death n'est pas le test runtime WSL2 complet de l'unité worker systemd.

### Statut / preuve restante

- Correctif code et tests validés par CI 4/4, mais la sonde runtime WSL2 doit être rejouée sur ce nouveau code.
- C1-C-07 reste **ouvert** jusqu'à la preuve du service worker actif, du handshake readiness réel, des propriétés systemd/cgroup, des fd de journal, de l'arrêt normal et du nettoyage après SIGKILL.
- PR #12 reste ouverte/en brouillon/non fusionnée ; aucun merge ; `main` et PR #14 restent inchangées ; ADR-007 n'est pas accepté en production.

## Diagnostic runtime WSL2 — sonde utilisant un ancien format de StandardOutput (23 décembre 2026)

### Baseline et reproduction

- SHA exécuté en WSL2 : `a5e421dc68913c63e0119dcae39ac711248904de`.
- Environnement déclaré par la sonde : `wsl2`, gestionnaire `user`; prérequis Linux/systemd acceptés.
- Résultat JSON : `result=failure`, `reason=RuntimeError: StandardOutput worker ne cible pas son log_path`, `cleanup_errors=[]`; les objets `normal_shutdown` et `supervisor_sigkill` sont restés vides.
- La sonde avait déjà appelé `spawn_worker` et récupéré un worker vivant avec son identité ; l'échec est survenu lors de la vérification indépendante des propriétés systemd, avant les deux scénarios d'arrêt. `cleanup_errors=[]` ne valide donc pas ici les deux chemins de nettoyage.

### Cause racine confirmée

- `benchmarks/s2_executions/systemd_supervisor_runtime_probe.py`, dans `_start_generation()`, comparait `systemctl show --property=StandardOutput` à `append:<log_path>`.
- systemd 255.4 ne renvoie dans cette propriété que le mode `append`, pas le chemin de destination. Le même contrat avait déjà été corrigé dans `SystemdWorkerController._worker_properties()`, mais la sonde indépendante conservait l'ancienne hypothèse.
- Il s'agit d'un défaut de la sonde et de son assertion, pas d'une preuve que le worker écrit dans un mauvais fichier. La sonde doit néanmoins vérifier elle-même les descripteurs réels avant de poursuivre.

### Correction implémentée sur PR #12

- `benchmarks/s2_executions/systemd_supervisor_runtime_probe.py` : comparer `StandardOutput=append` et `StandardError=append` aux valeurs de mode exposées par systemd.
- Nouvelle fonction indépendante `_verify_worker_log_stdio()` : exige un fichier régulier, possédé par l'utilisateur courant et de mode `0600`; compare `st_dev`/`st_ino` des fd 1 et 2 de `/proc/<pid>/fd` au fichier attendu ; lit `/proc/<pid>/fdinfo/{1,2}` et exige `O_APPEND` ainsi qu'un accès en écriture.
- Appel de cette vérification dans `_start_generation()` avant de déclarer la génération valide et avant les scénarios d'arrêt normal/SIGKILL.
- `benchmarks/s2_executions/tests/test_systemd_supervisor_runtime_probe.py` : 5 cas Linux ajoutés (acceptation du journal privé append, mauvaise cible, absence d'append, absence d'accès écriture, permissions non privées).
- Commits de code/tests et ajustements de formatage : `e3b6a5cb74bba8c09e6d86a79ecbe4d6b2a4b642`, `e9583d7996c5a8307ff3bf151059d90300ecf499`, `05bf72110ab726b54d61b9403e68841cd4d4a555`, `bde13af3b1cf193d33d350c2bcc2ea4e07be48b0`.

### Tests et CI

- Run GitHub Actions final `51377663394`, sur HEAD `bde13af3b1cf193d33d350c2bcc2ea4e07be48b0` : **succès 4/4**.
- Ubuntu : 503 tests passés, 4 ignorés ; formatage, Ruff, types, contrats, tests généraux et tests T-008 S2 réussis.
- Windows : 425 tests passés, 82 ignorés ; formatage, analyse statique, types, contrats, tests généraux et tests T-008 S2 réussis. Les 5 cas /proc Linux ajoutés sont ignorés sous Windows.
- PostgreSQL integration : succès ; diagnostic Linux parent-death : succès.
- Les runs intermédiaires `51377130542` et `51377440066` ont échoué uniquement à `ruff format --check`; les écarts ont été corrigés avant le run final vert. Le run `51377278471` a été interrompu pendant cette séquence de reprise.

### Statut / prochaine preuve

- La correction de la sonde est validée par CI ; elle n'a pas encore été exécutée en WSL2 sur le nouveau HEAD.
- Prochaine étape : synchroniser WSL2 sur le HEAD courant de PR #12, refaire `uv run ruff format --check`, `uv run ruff check`, les tests ciblés du contrôleur/backend/superviseur et `test_systemd_supervisor_runtime_probe.py`, puis relancer la sonde runtime.
- C1-C-07 reste **ouvert** jusqu'au JSON `result=success`, `cleanup_errors=[]`, et vérification détaillée de `normal_shutdown` et `supervisor_sigkill` (unité worker terminale, MainPID nul, PID absent, cgroup vide).
- PR #12 reste ouverte/en brouillon/non fusionnée ; aucun merge ; `main` et PR #14 restent inchangées ; ADR-007 n'est pas accepté en production.


## C1-C-07 — correction de la course de déchargement de l'unité worker (23 décembre 2026)

### Baseline et anomalie confirmée

- Branche : `fix/t008-adr007-controlled-integration`, PR #12, base `spike/t-008-s2-v2-review`.
- Baseline auditée : SHA `84c145ea46c4299d99b7044672745458af0b0c99`.
- La sonde WSL2 sur cette baseline retournait `result=success` et `cleanup_errors=[]`, mais l'unité du superviseur en arrêt normal terminait avec `Result=exit-code`, `ExecMainCode=1`, `ExecMainStatus=1`.
- Le journal montrait `Supervisor.close()` → `Supervisor.kill()` → `handle.alive()` → lecture `systemctl show` en échec, puis une exception de fermeture. Le worker, lui, avait été correctement arrêté : unité `LoadState=not-found`, `Result=success`, `ActiveState=inactive`, cgroup absent et PID absent.
- Gravité retenue : P2. L'anomalie concernait l'observation d'une unité transitoire déjà déchargée, pas un worker encore vivant.

### Cause racine

Après l'arrêt du worker, systemd peut décharger l'unité transitoire avant la dernière lecture de ses propriétés. L'adaptateur interprétait alors le code de retour non nul de `systemctl show` comme une erreur irrécupérable, sans distinguer le cas démontré d'une unité déchargée et d'un cgroup disparu. Le résultat était un arrêt logique du superviseur en échec malgré l'absence effective du worker.

### Correction implémentée sur PR #12

- `benchmarks/s2_executions/systemd_lifecycle.py` : distinction entre erreur d'invocation systemd (`SystemdInvocationError`) et propriétés mal formées/incohérentes.
- Avant d'accepter la disparition, l'adaptateur exige simultanément `LoadState=not-found` et l'absence du cgroup ; il contrôle de nouveau l'absence du cgroup après la requête systemd.
- Cette preuve est appliquée à `alive()`, `active_processes()`, `wait_for_empty()` et `close()`, ainsi qu'au chemin de repli de `terminate()`.
- Si le gestionnaire ne confirme pas `not-found`, si la requête de confirmation échoue ou si le cgroup existe encore (même vide), l'erreur initiale est conservée : aucun état inconnu n'est converti en arrêt réussi.
- `benchmarks/s2_executions/tests/test_systemd_lifecycle.py` : tests ajoutés pour les quatre opérations, la répétition de `close()`, la présence persistante du cgroup et un `LoadState` autre que `not-found`.

### Commits, tests et CI

- Commit de correction code/tests : `4be885106d55a7f9a83c9b27436076bfdf8d5434`.
- Commit de correction du fixture LoadState et HEAD code/tests validé : `9415f8fbdeefe68e818fb8f82ed20dbcdc8d0de6`.
- Fichiers code/tests modifiés : `benchmarks/s2_executions/systemd_lifecycle.py`, `benchmarks/s2_executions/tests/test_systemd_lifecycle.py`.
- GitHub Actions run `51382409261`, HEAD `9415f8fbdeefe68e818fb8f82ed20dbcdc8d0de6` : **succès 4/4** — Ubuntu, Windows, PostgreSQL integration et diagnostic Linux parent-death. Format, Ruff/analyse statique, types, contrats d'architecture, tests généraux et tests T-008 S2 ont réussi sur Ubuntu et Windows.
- Le run intermédiaire `51382294931` sur `4be8851` a été annulé lors de la correction du fixture ; il ne constitue pas une validation.

### Statut et preuve encore exigée

- Correction code/tests validée par CI ; validation runtime WSL2 après correction encore en attente.
- C1-C-07 reste **ouvert** jusqu'à une nouvelle sonde WSL2 confirmant, pour l'arrêt normal, une sortie propre du superviseur (`ExecMainCode=1`, `ExecMainStatus=0`, `Result=success`), et, pour SIGKILL, la terminaison attendue par signal. Dans les deux cas : worker absent, unité/cgroup nettoyés et `cleanup_errors=[]`.
- La CI 4/4 ne remplace pas cette preuve runtime systemd utilisateur.
- PR #12 reste ouverte/en brouillon/non fusionnée ; aucun merge vers `main`. ADR-007 n'est pas accepté en production.


## C1-C-07 — métadonnée systemd MemorySwapMax après arrêt (23 décembre 2026)

- Nouvelle preuve runtime WSL2 sur HEAD documentaire `af42930e501ac323f16dffcb0bd429308b34e587` : format 173 fichiers, Ruff sans erreur, 82 tests ciblés réussis en 0,85 s ; sonde globale `result=success`, `cleanup_errors=[]`, worker arrêté et cgroup vide dans les deux scénarios.
- L'unité du superviseur après arrêt normal reste toutefois `Result=exit-code`, `ExecMainCode=1`, `ExecMainStatus=1`. Le journal fournit la cause exacte : `SystemdPropertyError: MemorySwapMax n'est pas un entier: 'infinity'`, pendant `SystemdServiceWorkerLifecycle.active_processes()`, appelé par `Supervisor.kill()` et `Supervisor.close()`.
- Le scénario SIGKILL est conforme : `Result=signal`, `ExecMainCode=2`, `ExecMainStatus=9`; worker absent et cgroup vide.
- Correction requise : parser `MemorySwapMax=infinity` comme absence de limite (`None`) dans les métadonnées, comme pour `MemoryMax`, tout en conservant l'exigence stricte `MemorySwapMax=0` pour tout worker actif dans `validate_worker_properties()`. Un worker actif avec `infinity` doit toujours échouer fermé.
- Tests de non-régression ajoutés : parsing de `infinity`, rejet d'un worker actif non borné, et nettoyage d'un worker terminal qui expose `MemorySwapMax=infinity`.
- Cette correction sera validée par CI puis par une nouvelle sonde WSL2. C1-C-07 reste ouvert jusqu'à ce que l'unité superviseur s'arrête normalement avec `Result=success`, `ExecMainStatus=0`, tout en gardant le résultat SIGKILL attendu.


### Mise à jour — correctif MemorySwapMax implémenté et CI validée (23 décembre 2026)

- Correction implémentée sur la branche PR #12 dans `benchmarks/s2_executions/systemd_properties.py` : `memory_swap_max_bytes` devient `int | None` et `MemorySwapMax=infinity` est parsé en `None`.
- Le garde-fou de sécurité reste strict : `validate_worker_properties()` exige toujours `memory_swap_max_bytes == 0` pour un worker actif. Un worker actif exposant `infinity` est rejeté.
- Tests ajoutés dans `tests/test_systemd_properties.py` et `tests/test_systemd_lifecycle.py` : parsing terminal de l'infini, rejet en état actif, et nettoyage du worker terminal dont l'unité expose `MemorySwapMax=infinity`.
- Commit code/tests : `4fefd16197e57648dbeb98dbe5a6fac549f88c07`. Commit de formatage exact Ruff : `a18c7f9f179fc568d35cfc191baebf95f6ee9b3f`.
- CI GitHub Actions run `51384492627`, HEAD `a18c7f9f179fc568d35cfc191baebf95f6ee9b3f` : **succès 4/4** — Ubuntu, Windows, PostgreSQL integration et diagnostic Linux parent-death. Format, analyse statique, types, contrats d'architecture, tests généraux et tests T-008 S2 réussis sous Ubuntu et Windows.
- Le run précédent `51384183219` a échoué uniquement parce que Ruff demandait un reformatage dans `test_systemd_lifecycle.py`; ce point est corrigé dans `a18c7f9` et le run final 4/4 confirme le formatage.
- Statut : parsing/correctif et CI validés ; **preuve runtime WSL2 après correction encore en attente**. Ne pas clôturer C1-C-07 avant que l'arrêt normal du superviseur retourne `Result=success`, `ExecMainCode=1`, `ExecMainStatus=0`, et que le scénario SIGKILL reste `ExecMainCode=2`, `ExecMainStatus=9`. Les workers doivent être absents, leurs unités terminales et leurs cgroups nettoyés.


### Preuve runtime WSL2 — nettoyage confirmé, validation des codes de sortie à renforcer (23 décembre 2026)

- Sur HEAD `78fddbf61089ceaabbb20cfb4a2ba1b034e2b12b`, synchronisation WSL2 exacte ; Ruff format : 173 fichiers déjà formatés ; Ruff check : succès ; tests ciblés : 106 passed en 0,94 s.
- Nouvelle sonde : `result=success`, `cleanup_errors=[]). Arrêt normal : superviseur `inactive/dead`, `MainPID=0), processus absent ; worker `inactive/dead`, `MainPID=0), processus absent et `worker_cgroup_processes_after_stop=0). SIGKILL : superviseur `failed/failed), processus absent ; worker `inactive/dead), processus absent et cgroup vide.
- Limite de cette sonde constatée lors de la revue : `UnitState` ne capturait que ActiveState/SubState/MainPID/ControlGroup. Le JSON ne contenait pas `Result`, `ExecMainCode) ni `ExecMainStatus`; il ne permettait donc pas de confirmer le code de sortie normal.
- Renforcement engagé : la sonde doit maintenant lire et valider explicitement `Result`, `ExecMainCode) et `ExecMainStatus) : arrêt normal = `success / 1 / 0) ; SIGKILL = `signal / 2 / 9). Tests unitaires positifs/négatifs ajoutés. C1-C-07 reste ouvert jusqu'à l'exécution WSL2 de cette sonde renforcée.


## C1-C-07 — Conservation des métadonnées de sortie systemd — 23 décembre 2026

- HEAD de départ : `a1c930e433f6549f51eac405a0e7cd2cbcba4f4b`, branche `fix/t008-adr007-controlled-integration`, PR #12 vers `spike/t-008-s2-v2-review`.
- Validation WSL2 rapportée sur ce HEAD : Ruff format (173 fichiers) et Ruff check réussis; 84 tests ciblés réussis. La sonde runtime échoue avec `propriétés systemctl absentes : ExecMainCode, ExecMainStatus, Result`; C1-C-07 n'est donc pas clôturé.
- CI du HEAD `a1c930e433f6549f51eac405a0e7cd2cbcba4f4b`, run `51385927521` : **success, 4/4 jobs** (Ubuntu, Windows, PostgreSQL, Linux parent-death).
- Cause technique : `normal_handle.stop()` demandait l'arrêt systemd avant de lire les propriétés de sortie; une unité transient terminée avec succès peut être déchargée, rendant ces propriétés indisponibles.
- Correction : option opt-in `retain_exit_metadata` qui ajoute `systemd-run --remain-after-exit`; la sonde vérifie `Result/ExecMainCode/ExecMainStatus` à l'état `active/exited`, puis arrête explicitement l'unité et vérifie séparément le cgroup vide. Les propriétés de sortie restent obligatoires pour le superviseur; elles ne sont facultatives que dans les instantanés génériques d'unités workers.
- Le comportement par défaut du launcher reste inchangé (`retain_exit_metadata=False`). Aucun changement à `main`, aucun merge de PR #12.
- Validation encore requise sur le nouveau HEAD : CI complète, puis WSL2 Ruff, tests ciblés étendus et sonde runtime. C1-C-07 reste **ouvert / non accepté en production** jusque-là.


## C1-C-07 — Échec de fermeture worker et correction du contrat de kill — 23 décembre 2026

- HEAD de validation utilisateur : `0b83bfd9ca723cbed0936c69be588b093da83e9b`. WSL2 : Ruff format/check réussis; 131 tests ciblés réussis.
- La sonde runtime a montré `Result=exit-code`, `ExecMainCode=1`, `ExecMainStatus=1` pour le superviseur.
- Le journal révèle la cause directe : `Supervisor.kill()` appelle `WorkerLifecycle.wait()`; `SystemdServiceWorkerLifecycle.wait()` observe un état terminal avec `ExecMainCode=0`; `_popen_returncode()` lève alors une erreur qui remonte par `Supervisor.close()` et `SupervisorDaemon.close()`.
- La fermeture doit conserver `wait()` pour les backends qui récoltent le processus racine (notamment Popen). En revanche, le code 0 de `ExecMainCode` signifie que systemd ne fournit pas de code de terminaison exploitable; ce cas est maintenant identifié par l'exception spécifique `WorkerExitStatusUnavailableError`.
- Correction affinée sur la branche PR : `Supervisor.kill()` conserve `wait()` et son chemin normal de récolte; il ne tolère que `WorkerExitStatusUnavailableError`, puis exige `wait_for_empty()` (unité terminale ET cgroup vide) avant de libérer les réservations. Les timeouts et autres erreurs restent bloquants. `wait_all()` continue à propager l'absence de code de sortie.
- Régression ciblée : le test simule `ExecMainCode=0`, vérifie que `wait()` est bien appelé, puis que le repli n'est accepté que si le confinement est vide. Les tests de contrat de cycle de vie conservent leurs assertions Popen.
- Statut : correction à valider par CI complète et nouvelle sonde WSL2. C1-C-07 reste ouvert; aucune acceptation production ni fusion de PR #12.


## C1-C-07 — preuve runtime WSL2 finale et clôture du point de validation (23 décembre 2026)

- Branche de code : `fix/t008-adr007-controlled-integration`, PR #12 vers `spike/t-008-s2-v2-review`.
- SHA exact validé localement par l'utilisateur : `abdc69ae7de2ee33e7086cd3a068205bf65d8986`.
- Synchronisation WSL2 : branche `validation/t008-c1c-worker-runtime-20261223`, arbre de travail propre avant synchronisation, fetch de `refs/pull/12/head` et vérification stricte du SHA distant avant `git reset --hard`.
- Contrôles locaux : `uv run ruff format --check` — 173 fichiers déjà formatés ; `uv run ruff check` — aucune erreur ; 8 modules de tests ciblés systemd/lifecycle/supervisor/runtime probe — **135 passed en 1,08 s**.
- Sonde réelle WSL2 : `uv run python -m benchmarks.s2_executions.systemd_supervisor_runtime_probe` — `result=success`, `cleanup_errors=[]`, gestionnaire systemd utilisateur.
- Arrêt normal : superviseur `Result=success`, `ExecMainCode=1`, `ExecMainStatus=0`, puis unité `inactive/dead`, `MainPID=0`, superviseur absent. Worker confirmé vivant avant arrêt, puis unité `inactive/dead`, `MainPID=0`, worker absent et `worker_cgroup_processes_after_stop=0`.
- SIGKILL du superviseur : `Result=signal`, `ExecMainCode=2`, `ExecMainStatus=9`; superviseur absent. Worker confirmé vivant avant le signal, puis unité `inactive/dead`, `MainPID=0`, worker absent et `worker_cgroup_processes_after_sigkill=0`.
- Les deux scénarios rapportent les métadonnées de génération, unité, PID et cgroup. La limite mémoire observée est de 536870912 octets (512 MiB) ; le rapport indique `memory_source=cgroup_memory_current`.
- CI GitHub Actions sur le même SHA : run `51393626262`, conclusion `success`, **4/4 jobs** — Ubuntu, Windows, PostgreSQL integration et diagnostic Linux parent-death. URL : https://github.com/Izahba80/SENSORIQ/actions/runs/51393626262.
- **Décision : C1-C-07 est clos pour le périmètre de preuve runtime du backend systemd worker** : démarrage réel, arrêt normal, SIGKILL du superviseur, disparition des workers et vidange des cgroups sont démontrés sur WSL2. L'anomalie `ExecMainCode=0` pendant le nettoyage est traitée par `WorkerExitStatusUnavailableError`, sans supprimer l'appel `wait()` et sans relâcher le contrôle `wait_for_empty()`.
- Cette clôture ne vaut ni acceptation globale de C1/T-008, ni acceptation de l'ADR-007 en production. Les autres constats et gates restent ouverts selon leur statut propre. PR #12 reste draft, ouverte et non fusionnée ; `main` n'a pas été modifiée.


## AUD-01 / C1-C-01 — propagation du contexte d'identité au handle et au RPC (23 décembre 2026)

- Baseline auditée : `c21f518b36929529fcbd120cbb399c4749e4dde9`, branche `fix/t008-adr007-controlled-integration`, PR #12.
- Constat confirmé : l'authentification du propriétaire et le readiness v3 liaient déjà la génération, l'UUID, le PID et l'unité ; toutefois `WorkerHandle` ne conservait pas explicitement la génération, l'unité worker ni le ControlGroup, et le DTO RPC les omettait. Le défaut était une perte de propagation/observabilité après le lancement, pas une absence globale d'authentification.
- Correction code : commit `43dbbb64607f1158f4a60f70ade0001a424ec7d9` — `supervisor.py`, `supervisor_daemon.py`, `supervisor_dispatcher.py`, tests `test_supervisor.py` et `test_supervisor_dispatcher.py`.
- Le daemon transmet l'identité propriétaire à Supervisor. WorkerHandle porte `generation_id`, `supervisor_unit_name`, `unit_name`, `control_group` et un champ `main_pid` capturé une fois à la création du handle. Supervisor.spawn vérifie la cohérence de l'unité et du propriétaire avant publication; le nettoyage est exigé si l'identité reçue est incohérente. Le DTO RPC expose les mêmes champs et rejette une génération discordante.
- Popen conserve le PID et le contexte de génération du daemon, sans inventer d'unité/cgroup systemd. Le backend Windows Job Object n'est pas remplacé.
- CI run `51397830679` a révélé deux fichiers non formatés par Ruff (dans `supervisor.py` et `test_supervisor.py)); la normalisation est effectuée dans le commit qui suit. Le diagnostic Linux parent-death du run est vert ; les autres jobs étaient encore en cours au relevé.
- Statut : **implémenté, validation CI complète en attente** sur le HEAD après normalisation, puis contrôles ciblés WSL2. Ne pas fermer AUD-01/C1-C-01 avant ces preuves. Aucun merge; `main` inchangée.

 
## AUD-01 / C1-C-01 — validation CI finale de la propagation d'identité (23 décembre 2026)

- Baseline : `c21f518b36929529fcbd120cbb399c4749e4dde9`.
- Commits du lot : `43dbbb64607f1158f4a60f70ade0001a424ec7d9` (propagation handle/DTO), `883ec68acdae4d810b839706f0618e7275c548dc` (normalisation Ruff, docstrings et mise à jour des registres), `62f21d8165b76a93659653750b66bfd373d0bc59` (fixtures typées, suppression de B010), `ad530d4c1f30f6c97ce54289d001e528dc35b65a` (formatage Ruff final du test), `7d94a71a8f5780faf0a20c9c1d9e77e5f0dac354` (MainPID capturé et assertion runtime DTO/systemd).
- HEAD code final : `7d94a71a8f5780faf0a20c9c1d9e77e5f0dac354`.
- CI run `51398677521` : **completed / success, 4/4 jobs** — Ubuntu, Windows, PostgreSQL integration, Linux parent-death diagnostic. Ubuntu : **523 passed / 4 skipped** pour T-008 S2 ; Windows : **444 passed / 83 skipped** ; suite générale : Ubuntu **54 passed / 2 skipped** et Windows contrôles équivalents réussis. Ruff format : 173 fichiers ; Ruff check, types et contrats d'architecture réussis.
- `WorkerHandle.main_pid` est capturé à la construction et reste stable si le lifecycle systemd cesse de pouvoir interroger l'unité. Le probe runtime compare maintenant generation_id, supervisor_unit_name, unit_name, main_pid et control_group du DTO RPC aux valeurs systemd réelles.
- **Statut : AUD-01/C1-C-01 implémenté et CI validée.** La preuve runtime WSL2 sur le HEAD final `7d94a71` reste à exécuter par l'utilisateur ; la clôture définitive attend la concordance effective DTO/systemd. C1-C-07 reste clos sur son propre périmètre et son SHA de preuve antérieur.
- Aucun merge vers `main`; PR #12 reste en brouillon.


## Clôture AUD-01 / C1-C-01 — preuve WSL2 (23 décembre 2026)

Cette section remplace explicitement le statut « preuve runtime WSL2 en attente » des entrées précédentes.

- Branche de validation locale : `validation/t008-c1c-worker-runtime-20261223`.
- HEAD exact testé : `d4320cfc26183b017e4e5bdf38b9428c4aa8d88f`; code sous test : `7d94a71a8f5780faf0a20c9c1d9e77e5f0dac354`.
- Synchronisation depuis `refs/pull/12/head` vérifiée sans modification locale préalable; le dépôt était propre et le SHA distant correspondait exactement au SHA attendu.
- Ruff format : 173 fichiers déjà formatés. Ruff check : tous les contrôles réussis.
- Tests ciblés supervisor, dispatcher, backend systemd et runtime probe : **51 passed**.
- Sonde réelle WSL2 : `result=success`, `cleanup_errors=[]`.
- Arrêt normal : worker disparu, unité worker inactive/dead, zéro processus restant dans son cgroup.
- SIGKILL du superviseur : superviseur disparu, worker disparu, unité worker inactive/dead, zéro processus restant dans son cgroup. L'unité du superviseur est correctement signalée failed/signal après SIGKILL.
- Limite mémoire worker observée : 536870912 octets (512 MiB).
- CI du HEAD documentaire `d4320cfc`, run `51399384918` : **completed / success**.
- CI du HEAD code `7d94a71`, run `51398677521` : **success, 4/4 jobs**.
- **Décision : AUD-01 / C1-C-01 fermé** pour la propagation et la concordance d'identité WorkerHandle/DTO RPC/systemd sur les SHA ci-dessus. Cette clôture ne vaut pas acceptation de production de T-008/ADR-007 et ne ferme pas AUD-02 à AUD-06 ni C9/C10.
- PR #12 reste ouverte et en brouillon; aucun merge vers `main`.

## AUD-03 — défaut confirmé de la sonde MemoryMax (23 décembre 2026)

- Baseline examinée : HEAD documentaire `6e7e276449f5f85bd731a99a0395818dcca55019`; sonde `systemd_memory_max_runtime_probe.py` au blob `a26f58bf0cd106feed1888df8286caa486dc9a06`; contrôleur `systemd_controller.py` au blob `9dbcdfd22a753a71cc8fc223bde714bbf9de209e`.
- Contrôles locaux rapportés par l'utilisateur sur la baseline : Ruff format/check réussis; 73 tests systemd ciblés réussis.
- Exécution runtime interrompue avant création du worker : `TypeError` car l'appel à `SystemdWorkerController.start_worker()` omettait `supervisor_identity`, `working_directory` et `log_path`. Il s'agit d'un défaut confirmé de la sonde et d'une incompatibilité avec le contrat API; aucune conclusion sur l'application effective de MemoryMax/OOM n'est possible.
- Correction publiée sur PR #12 : commit `b13e869fe0db3212a7dc8bf441b77121338a290b`. La sonde obtient désormais l'identité réelle via `inspect_supervisor_identity(generation_id)` (systemd + `/proc`), fournit le répertoire de travail absolu et un journal dédié. Les exceptions inattendues sont rapportées dans le JSON et le nettoyage final reste exécuté.
- Test de régression publié : commit `012817df408f83aa2d04f2b4965b817a71021e0c`, vérifiant par AST que l'appel runtime transmet tous les paramètres obligatoires du contrôleur.
- État : **correction de code soumise, non encore validée localement ni par CI**. La sonde MemoryMax n'a pas encore démontré OOM réel. AUD-03 reste ouvert jusqu'à une exécution WSL2 complète avec `status=AVAILABLE`, limites cgroup confirmées, `Result=oom-kill`, worker terminé par la limite et superviseur arrêté proprement.
- PR #12 reste draft/open/unmerged; aucun merge vers `main`.


## AUD-03 — journal privé et conservation des diagnostics de la sonde MemoryMax (23 décembre 2026)

- Exécution WSL2 sur SHA `f407c71cc68f679b668307c1c088cc31b053accb` : Ruff format OK (173 fichiers), Ruff check OK, 74 tests ciblés réussis. La sonde a démarré le superviseur puis échoué pendant la vérification du journal : `SystemdCommandError: le journal du worker doit rester privé (mode 0600)`. Le superviseur a été arrêté proprement. Aucune preuve de démarrage worker ni de limite mémoire/OOM n'a été obtenue par le rapport.
- Le contrôleur `SystemdWorkerController._verify_worker_stdio()` exige un fichier régulier en mode `0600`, puis vérifie que stdout/stderr pointent sur ce fichier et sont ouverts en append. Les fixtures de `test_systemd_controller.py` préparent explicitement le fichier en `0600`; la sonde runtime ne le faisait pas avant de passer `log_path` au contrôleur.
- Le dossier diagnostique annoncé sous `/tmp/sensoriq-memory-probe-upvwzyig` était absent lorsque l'utilisateur l'a inspecté après réouverture de WSL2. Le contenu n'est donc pas récupérable. L'absence ultérieure ne prouve pas que le dossier n'a jamais existé; elle révèle que `/tmp` n'est pas un emplacement de conservation fiable à travers cette séquence d'arrêt/redémarrage.
- Correction publiée sur PR #12 : commit `e8a78e716ab51b09e98a85d773d40c5d00aa02c0`, fichier `benchmarks/s2_executions/systemd_memory_max_runtime_probe.py`. La sonde précrée désormais `worker.log` avec `os.open(O_CREAT | O_EXCL | O_WRONLY, 0600)`, applique `fchmod(0600)` sur POSIX, puis transmet ce chemin au contrôleur. Les diagnostics sont placés sous `~/.cache/sensoriq/diagnostics`, avec répertoires en mode `0700`, afin de survivre à la suppression de `/tmp` tout en restant privés.
- État : correction de code publiée, **non encore validée localement ni par CI**. Le test runtime MemoryMax doit être relancé une seule fois après Ruff/tests et CI. En cas de nouvel échec, le dossier diagnostique persistant doit être conservé et examiné avant toute autre exécution.
- AUD-03 reste **ouvert** : aucune preuve `MemoryMax`, `MemorySwapMax=0`, authentification readiness, ni OOM systemd n'est acquise. PR #12 reste draft/open/unmerged; `main` inchangée; aucune acceptation production d'ADR-007.


## AUD-03 — correction du formatage et de l'import système (23 décembre 2026)

- Validation WSL2 tentée par l'utilisateur sur le HEAD `0885f689fe95131e20efe21385eae6012ea4115b` : la synchronisation était correcte, mais `ruff format --check` a échoué sur une seule ligne de `benchmarks/s2_executions/systemd_memory_max_runtime_probe.py:151`. Ruff check et les tests ciblés n'ont donc pas été exécutés sur ce HEAD.
- Revue du fichier : la sonde appelle `os.name`, `os.open` et `os.fchmod` sans importer le module `os`. Ce défaut additionnel aurait été signalé par l'analyse statique après correction du formatage.
- Correctif publié sur la branche PR #12, commit `023bc10af631d253757aa5734f9c37ce81950cf5` : ajout de `import os` et application du format Ruff à la construction du chemin de diagnostics. Seul le fichier de la sonde est modifié dans ce commit.
- État : correction publiée, **non encore validée localement ni par CI**. La prochaine validation doit commencer par Ruff format/check et les quatre suites ciblées; ne lancer la sonde runtime qu'après réussite de ces contrôles et vérification de la CI.
- AUD-03 reste **ouvert** : aucune preuve runtime de `MemoryMax`, `MemorySwapMax=0` ou d'un OOM systemd n'est acquise. PR #12 reste draft/open/unmerged; `main` inchangée; aucune acceptation production d'ADR-007.


## Clôture de la preuve runtime AUD-03 — MemoryMax / OOM systemd (23 décembre 2026)

### Référence et contrôles préalables

- PR #12, branche `fix/t008-adr007-controlled-integration`; SHA WSL2 exact : `7c2185a74076ff63fd148dba47172a2dd4830d1d`.
- CI GitHub Actions run #1428, ID `51405158380`, sur ce SHA : **success, 4/4 jobs** — Ubuntu, Windows, PostgreSQL integration et Linux parent-death diagnostic.
- Contrôles locaux WSL2 sur le même SHA : Ruff format, **173 fichiers déjà formatés**; Ruff check, **All checks passed**; tests ciblés, **74 passed en 0,82 s**.

### Exécution runtime réelle

Commande exécutée une seule fois par l'utilisateur :
`uv run python -m benchmarks.s2_executions.systemd_memory_max_runtime_probe`.

- Code de sortie : `0`; statut : `AVAILABLE`.
- Superviseur démarré puis arrêté proprement : `supervisor_started=true`, `supervisor_stopped=true`.
- Worker démarré et readiness authentifiée : `worker_started=true`, `readiness_authenticated=true`.
- Limite cgroup observée : `MemoryMax=67108864` octets (64 MiB), vérifiée; `MemorySwapMax=0`, vérifiée.
- La barrière d'allocation confirme `allocation_started=true` et `allocation_completed=false`; le rapport expose `allocation_interrupted_by_oom=true`.
- Propriétés terminales systemd : `ActiveState=failed`, `Result=oom-kill`, `ExecMainStatus=9`, `MemoryMax=67108864`, `MemorySwapMax=0`.
- Confirmation agrégée : `systemd_oom_kill_confirmed=true`, `worker_terminated_by_memory_limit=true`.
- Limite de preuve à conserver : les compteurs `memory.events` du rapport sont à zéro au relevé final et le cgroup n'est plus exposé dans les propriétés terminales (`ControlGroup=""`). Aucun delta positif des compteurs noyau n'est donc revendiqué. La sonde accepte explicitement l'autre voie de preuve : état terminal systemd `oom-kill` et marqueur d'allocation démarrée mais non achevée, sous les limites cgroup préalablement vérifiées.

### Décision et portée

- **La preuve runtime AUD-03 relative à l'application de MemoryMax/MemorySwapMax et à la terminaison OOM par systemd est clôturée sur le SHA ci-dessus, dans l'environnement WSL2 testé.**
- Cette clôture ne constitue pas une preuve de delta des compteurs `memory.events`, ne démontre pas à elle seule le comportement d'un watchdog applicatif fondé sur `memory.current`, et ne ferme pas les autres constats/gates T-008.
- AUD-02/AUD-04/AUD-05/AUD-06, C9/C10 et les validations d'intégration/production restent à traiter selon leurs preuves propres.
- PR #12 demeure ouverte, en brouillon et non fusionnée. Aucun merge vers `main`; ADR-007/T-008 n'est pas accepté globalement en production.


## Revue read-only — chaîne du watchdog systemd et couverture de seuil (23 décembre 2026)

### Faits confirmés sur le HEAD `8e716ceedece2a9e4d4da9666387654ceb6e38c2`

- `benchmarks/s2_executions/systemd_lifecycle.py`, `SystemdServiceWorkerLifecycle.memory_usage_source` (lignes 283–285) identifie la source `cgroup_memory_current`; `memory_usage_mb()` (lignes 390–398) lit le fichier `memory.current` du ControlGroup validé et convertit les octets en Mio. Les erreurs de lecture et les valeurs négatives sont rejetées.
- `benchmarks/s2_executions/supervisor.py`, `Supervisor.spawn()` (autour des lignes 314–318) copie la source du lifecycle dans `WorkerHandle.memory_usage_source`.
- `Supervisor._loop()` (autour des lignes 598–605) échantillonne `handle.lifecycle.memory_usage_mb()` pour les workers vivants et compare la mesure à `mem_limit_mb`. `_enforce_memory()` (autour des lignes 640–673) tue le worker et journalise le mécanisme/la portée, dont `cgroup_memory_watchdog` et `memory.current` pour le backend systemd.
- `SupervisorDaemon.__init__()` transmet bien `mem_limit_mb` à `Supervisor`; le plafond noyau `systemd_worker_memory_max_bytes` reste un paramètre séparé et explicitement obligatoire lorsque le backend systemd est sélectionné.
- Les tests `test_systemd_lifecycle.py` couvrent la lecture d'un compteur `memory.current`, le rejet d'une valeur mal formée et l'identification de la source cgroup.

### Lacune de validation

- Dans `benchmarks/s2_executions/tests/test_supervisor.py`, le `FakeLifecycle.memory_usage_mb()` retourne constamment `0.0`; les cas de test présents couvrent la santé/fermeture du monitor, le décès et le confinement, mais aucun cas ne configure `mem_limit_mb` et ne démontre le déclenchement du seuil mémoire par une mesure cgroup, l'arrêt du worker et la persistance des métadonnées `mechanism=cgroup_memory_watchdog` / `memory_source=cgroup_memory_current`.
- Cette observation est un **gap de test**, pas un défaut fonctionnel démontré : le chemin de lecture et le branchement au monitor sont présents dans le code.
- La sonde MemoryMax/OOM clôturée ci-dessus prouve la limite noyau et la terminaison systemd; elle ne teste pas le watchdog applicatif `mem_limit_mb`.

### Suite proposée — sans modification de code dans cet audit

- Ajouter un test ciblé du monitor avec un lifecycle simulant `memory_usage_source=cgroup_memory_current` et une mesure supérieure à `mem_limit_mb`; vérifier le kill, l'état final de la tâche, les événements du handle et les métadonnées persistées.
- Préserver un test de non-régression Popen où la source reste `process_tree_rss` et le mécanisme `rss_watchdog`.
- Ne pas réexécuter la sonde OOM pour combler cette lacune : ce sont deux mécanismes distincts.


## Correctif de couverture — seuil du watchdog mémoire (23 décembre 2026)

- Revue read-only sur `fc7938530ebdf14212a7fef8753ae6dbb7ffff1b` : le chemin systemd lit bien `memory.current` et le monitor compare la mesure de lifecycle à `mem_limit_mb`; le chemin Popen reste sur `process_tree_rss`.
- Lacune confirmée : aucune régression de `Supervisor._loop()` ne vérifiait le franchissement du seuil, l'arrêt, la finalisation de la tâche et les métadonnées persistées par source mémoire.
- Correctif de test publié dans le commit suivant : `benchmarks/s2_executions/tests/test_supervisor.py`. Le FakeLifecycle accepte maintenant une mesure et une source paramétrables; le test couvre les branches `cgroup_memory_current` → `cgroup_memory_watchdog` et `process_tree_rss` → `rss_watchdog`, le kill, l'erreur persistée, l'événement et la mesure de crête.
- État au moment de cette note : test ajouté, validation WSL2/CI encore en attente. **Mise à jour ultérieure : validation terminée et lacune de couverture fermée**, voir « Clôture de validation — watchdog mémoire par source » ci-dessous. La preuve runtime MemoryMax/OOM est distincte.


## Suivi Ruff — test du watchdog cgroup (23 décembre 2026)

- Premier contrôle WSL2 sur `e24a1e59254867780c95155bfce0bad9407caf18` : Ruff format a signalé deux détails dans `benchmarks/s2_executions/tests/test_supervisor.py` (ligne vide superflue avant le décorateur paramétré et expression lambda à parenthéser). Ruff check et pytest n'ont pas été exécutés lors de cette tentative.
- Correction limitée au formatage du test; aucune logique de watchdog ni de production modifiée. Validation locale WSL2 et CI sur le nouveau HEAD restent requises.


## Clôture de validation — watchdog mémoire par source (23 décembre 2026)

- SHA de code/tests validé sur WSL2 et CI : `37db6933e645548720fd5ec3e574ca2223025ca5` (branche `fix/t008-adr007-controlled-integration`, PR #12).
- Fichier de test modifié : `benchmarks/s2_executions/tests/test_supervisor.py`. Le FakeLifecycle reçoit désormais une mesure et une source configurables. Le test paramétré vérifie les deux chemins : `cgroup_memory_current` → `cgroup_memory_watchdog` et `process_tree_rss` → `rss_watchdog`; il vérifie le kill, l'état final de la tâche, les métadonnées d'erreur persistées, l'événement et la mesure de crête.
- WSL2 sur ce SHA : Ruff format — 173 fichiers déjà formatés; Ruff check — tous les contrôles réussis; **79 tests réussis** sur les quatre fichiers ciblés exécutés.
- Le test ciblé local n'incluait pas `test_systemd_controller.py`; la CI lance toutefois la suite complète `uv run pytest -vv -s benchmarks/s2_executions/tests`, qui inclut ce fichier.
- CI GitHub run `51408120767` sur le même SHA : **success 4/4** — Ubuntu, Windows, PostgreSQL integration et T-008 Linux parent-death diagnostic.
- **Décision : gap de couverture du déclenchement logiciel du watchdog mémoire fermé**, pour les deux sources mesurées et les métadonnées correspondantes. Cette clôture est une preuve de test; elle ne remplace pas la preuve runtime MemoryMax/OOM déjà clôturée sur WSL2 et ne ferme pas à elle seule les autres gates T-008/AUD-03 ni l'intégration/production.
- Aucun changement du comportement applicatif dans ce lot de validation. PR #12 reste draft/open/unmerged; aucun merge vers `main`; ADR-007/T-008 n'est pas accepté globalement en production.


## Revue read-only — AUD-02 et gates C9/C10, état actualisé (23 décembre 2026)

### Référence

- HEAD documentaire audité : `d8ab6505000742ef282c26578801cfd0337abe25`, branche `fix/t008-adr007-controlled-integration`, PR #12 vers `spike/t-008-s2-v2-review`.
- CI de ce HEAD documentaire : run `51408643995`, **success 4/4** (Ubuntu, Windows, PostgreSQL integration, T-008 Linux parent-death diagnostic).
- Revue en lecture seule : aucun code applicatif ni de confinement modifié dans cette tranche.

### AUD-02 — intégration au point d'entrée distribué

- `pyproject.toml:25-26` déclare `sensoriq = sensoriq.cli.main:main`.
- `src/sensoriq/__main__.py:1-5` redirige `python -m sensoriq` vers ce même point d'entrée.
- `src/sensoriq/cli/main.py:54-75` ne déclare que les sous-commandes `info` et `serve`; `main()` (lignes 241-263) les dispatch sans appeler le launcher systemd.
- `_serve()` (lignes 172-238) construit les migrations, le store et l'API puis démarre Uvicorn sur loopback. Aucun appel à `SystemdSupervisorLauncher`, `SupervisorDaemon` ou au RPC n'est effectué par ce chemin.
- `pyproject.toml:44-46` ne déclare pour le wheel que `src/sensoriq` et `migrations`. Le prototype `benchmarks/s2_executions/` n'est pas dans les paquets listés.
- `tests/integration/test_cli_serve.py:18-47` vérifie migrations, API et liaison loopback; il ne vérifie pas le démarrage/arrêt du daemon systemd depuis la CLI produit.
- En parallèle, le prototype existe dans `benchmarks/s2_executions/systemd_supervisor_launcher.py` et `supervisor_daemon.py`; il est exécuté par la probe runtime mais ne constitue pas à lui seul une intégration au point d'entrée distribué.

**Constat confirmé : AUD-02 reste ouvert.** La chaîne du prototype est démontrée séparément; le démarrage de l'application SensorIQ distribuée ne la sélectionne ni ne la démarre. Cette conclusion décrit une frontière d'intégration absente/non démontrée, pas un défaut fonctionnel du prototype.

### C9/C10 — preuves disponibles et limites résiduelles

- La probe `systemd_supervisor_runtime_probe.py` parcourt réellement le launcher, le daemon propriétaire, le RPC et le chemin `Supervisor.spawn()` avec le backend worker systemd. Elle démontre un worker par génération, sa readiness/identité systemd, puis sa disparition et un cgroup vide après arrêt normal du daemon ou SIGKILL de son MainPID. Deux générations sont exécutées successivement.
- La probe `systemd_worker_sigkill_runtime_probe.py` vérifie séparément deux workers systemd et leurs enfants détachés : SIGKILL de A, disparition de son enfant, survie de B, remplacement par un worker dans un cgroup distinct, puis arrêt du superviseur de test supprimant B et son enfant. Cette probe utilise toutefois un superviseur synthétique et appelle directement `SystemdWorkerController`; elle ne couvre pas le chemin réel `SupervisorDaemon/RPC/Supervisor.spawn()`.
- La preuve runtime C1-C-07 consignée plus haut ferme donc l'arrêt normal/SIGKILL du daemon réel et le nettoyage de son worker dans le scénario testé. La probe séparée couvre l'isolation multi-workers et les enfants détachés au niveau du contrôleur, mais pas leur combinaison dans le chemin réel produit.
- Les scénarios runtime suivants ne sont pas démontrés ensemble via le daemon réel : plusieurs workers créés via RPC, créations simultanées/concurrentes, enfants détachés issus du vrai worker, arrêt du gestionnaire systemd utilisateur/de la session, et échecs après création avec absence de tout résidu.
- Point de sémantique à résoudre : les anciens libellés C9/C10 parlent de « scope » et de « launcher ». L'architecture ADR-0010 actuelle est une unité `.service` propriétaire par génération et une unité `.service` par worker, liées par `BindsTo=`/`After=`; il faut donc reformuler explicitement les gates sur cette architecture plutôt que reporter littéralement les critères de l'ancien modèle `.scope`.

**Décision : C9/C10 restent ouverts / partiellement démontrés.** Ne pas extrapoler les preuves isolées vers une acceptation complète. Définir les scénarios résiduels sur le modèle service retenu, puis les exécuter sur le vrai chemin daemon/RPC/worker avant toute clôture.

### Suite d'audit

- AUD-02 confirmé ouvert; aucune intégration produit réalisée dans cette revue.
- C9/C10 partiellement couverts, mais toujours bloquants jusqu'à la preuve des scénarios résiduels et à la clarification de leur formulation sur le modèle `.service`.
- AUD-04, AUD-05 et AUD-06 doivent faire l'objet de revues séparées; ne pas les clore par simple référence aux mêmes probes.
- PR #12 reste ouverte/en brouillon/non fusionnée; aucun merge vers `main`. Aucun changement du chemin Windows Job Object. Aucune acceptation production ADR-007/T-008.


## Revue read-only — AUD-04, AUD-05 et AUD-06 (23 décembre 2026)

### Baseline et CI

- HEAD documentaire de référence : `5de9c202f1bf2a4f539d52a91c210044d9ce2112`; CI run `51409644074`, **success 4/4** (Ubuntu, Windows, PostgreSQL integration, T-008 Linux parent-death diagnostic).
- Baseline runtime historique : C1-C-07 WSL2 validé sur SHA `abdc69ae7de2ee33e7086cd3a068205bf65d8986`. **Attention :** la comparaison de l'historique révèle que des changements fonctionnels du chemin d'identité et du DTO RPC sont intervenus après ce SHA et avant `37db693`; la preuve runtime `abdc69a` ne valide donc pas automatiquement le chemin renforcé actuel. Voir l'erratum ci-dessous.
- Revue en lecture seule : aucun code applicatif ou confinement modifié.

### AUD-04 — preuve end-to-end du prototype systemd

**Constat partiellement réduit; clôture suspendue jusqu'à une nouvelle preuve runtime sur le code renforcé.**

- `benchmarks/s2_executions/systemd_supervisor_runtime_probe.py::_start_generation()` démarre le daemon par `SystemdSupervisorLauncher.start()`, appelle le RPC `ping/status/spawn_worker`, et utilise `worker_backend_mode="systemd"`.
- La sonde contrôle le DTO worker, le nom d'unité, MainPID, ControlGroup, appartenance `/proc/<pid>/cgroup`, propriétés `BindsTo`/`After`, `KillMode=control-group`, `MemoryMax`, `MemorySwapMax=0`, source `cgroup_memory_current` et destination réelle des descripteurs de log.
- La validation WSL2 C1-C-07 documentée précédemment (SHA `abdc69a`) a obtenu `result=success`, `cleanup_errors=[]`, sur le chemin launcher → daemon → RPC → `Supervisor.spawn()` → worker systemd à cette révision. Elle couvrait un worker par génération, l'arrêt normal et le SIGKILL du MainPID daemon, avec worker absent et cgroup vide. Comme les changements d'identité décrits dans l'erratum sont postérieurs à ce SHA, ce résultat reste une preuve historique et doit être rejoué sur le code actuel.
- Cette preuve corrige le constat initial « aucune sonde ne couvre la chaîne du prototype jusqu'au vrai worker ». Elle ne démontre pas l'intégration au point d'entrée distribué `sensoriq` (AUD-02), ni la totalité des scénarios multi-workers/concurrence/session (gates C9/C10).

**Décision AUD-04 : partiellement réduit, mais ouvert jusqu'à la répétition réussie de `systemd_supervisor_runtime_probe` sur le code renforcé (SHA code `37db6933e645548720fd5ec3e574ca2223025ca5`, ou son descendant strictement documentaire). Les résultats WSL2 de `abdc69a` ne suffisent pas à valider les modifications ultérieures de `Supervisor.spawn()`/DTO RPC.**

### AUD-05 — propriété du worker à la disparition de son superviseur / launcher

**Partiellement corrigé, finding résiduel ouvert.**

- Le modèle courant n'utilise plus le modèle de scope historique : le daemon possède une unité `.service` par génération et chaque worker une unité `.service` distincte.
- `SystemdWorkerController.start_worker()` ajoute explicitement `BindsTo=<supervisor_unit>` et `After=<supervisor_unit>` (arguments systemd autour des lignes 515-516). La sonde WSL2 historique contrôlait ces propriétés et observait la disparition du worker après SIGKILL du daemon sur SHA `abdc69a`. Les modifications ultérieures de liaison d'identité n'ont pas encore été revalidées par une nouvelle sonde runtime sur le HEAD de code `37db693`.
- Cela démontre le lien propriétaire **worker service → unité daemon** dans le scénario runtime exécuté sur `abdc69a`; la même preuve doit être répétée sur le code renforcé avant clôture de ce finding.
- En revanche, `SystemdSupervisorLauncher.start()` est un client qui crée le service et retourne un `SystemdSupervisorHandle`. Le handle ne propose que `call()` et `stop()`; `stop()` effectue un shutdown RPC explicite. Aucun `atexit`, finalizer, context manager ou bail/lease observé ne lie la durée de vie du service au processus client. Le comportement après disparition brutale de ce processus n'est pas testé. Le service étant créé comme unité systemd autonome, il existe un risque de daemon résiduel si le client disparaît avant `handle.stop()`; ce risque doit être traité par une décision de propriété/récupération et un test dédié, pas affirmé comme un échec runtime déjà observé.
- L'exigence historique « mort du launcher » doit être redéfinie : le launcher n'est plus le propriétaire de l'unité après son démarrage; systemd possède le daemon, et le daemon possède le cycle de vie des workers. Il faut décider explicitement si la perte du client doit arrêter le daemon ou si le daemon est volontairement persistant et récupérable.

**Décision AUD-05 : partiel / ouvert.** Le lien worker/daemon et la mort du daemon ont été démontrés historiquement pour un worker sur `abdc69a`, mais doivent être rejoués après les changements d'identité. La politique de disparition du client launcher et la récupération/nettoyage d'une génération abandonnée restent également ouvertes. C9/C10 restent bloquants.

### AUD-06 — dépendance du confinement à un PID Popen

**Finding corrigé dans le prototype via séparation de backend.**

- `benchmarks/s2_executions/worker_backend.py` définit le contrat `WorkerBackend.launch(WorkerLaunchSpec) -> WorkerLifecycle`.
- `Supervisor.__init__()` accepte un backend injectable et choisit `PopenWorkerBackend` par défaut; `Supervisor.spawn()` appelle `self.worker_backend.launch(launch_spec)` puis utilise l'interface lifecycle, au lieu d'exiger un `Popen` comme handle commun.
- `PopenWorkerBackend.launch()` conserve l'ancien chemin `confine.launch_confined()` et retourne `PopenWorkerLifecycle`.
- `SystemdWorkerBackend.launch()` utilise `SystemdWorkerController.start_worker()` et retourne `SystemdServiceWorkerLifecycle`; le PID du client `systemd-run` n'est pas le PID worker. Le code et les tests/CI confirment cette séparation d'abstraction; la validation runtime WSL2 après les ajouts de liaison d'identité reste à rejouer.
- Le backend systemd reste opt-in dans le daemon de prototype; Popen est le défaut. L'absence de liaison au point d'entrée distribué demeure AUD-02.

**Décision AUD-06 : clôturé au niveau de la frontière d'abstraction et du code/tests du prototype.** La preuve d'exécution runtime du backend systemd sur le code renforcé reste conditionnée à la sonde demandée pour AUD-04; cette clôture n'implique ni l'intégration du paquet distribué ni l'acceptation production d'ADR-007.

### Matrice d'état des constats après revue

| ID | État actualisé | Portée / limite |
|---|---|---|
| AUD-01 | Clôturé avec portée limitée | Concordance WorkerHandle/DTO/systemd démontrée. |
| AUD-02 | **Ouvert** | CLI distribuée `sensoriq` et wheel non raccordés au launcher/daemon systemd. |
| AUD-03 | Clôturé avec portée limitée | MemoryMax/OOM WSL2, mesure cgroup et test logiciel watchdog par source validés. |
| AUD-04 | **Partiel / ouvert** | Parcours couvert sur SHA historique `abdc69a`; à rejouer sur le code renforcé `37db693`. |
| AUD-05 | **Partiel / ouvert** | BindsTo/After et mort du daemon prouvés; perte du client launcher et récupération d'un daemon abandonné non démontrées. |
| AUD-06 | Clôturé dans le prototype | Backend Popen conservé et backend systemd séparé par WorkerLifecycle. |

- C9/C10 restent ouverts : clarifier leur formulation sur le modèle `.service`, tester la disparition du client/gestionnaire selon la politique retenue, plusieurs workers via RPC, créations simultanées, enfants détachés par le vrai worker et absence d'unités/cgroups résiduels.
- Aucun changement de code dans cette revue. PR #12 ouverte/en brouillon/non fusionnée; `main` inchangée; Windows Job Object préservé; ADR-007/T-008 non accepté globalement en production.


## Erratum — portée de la preuve runtime C1-C-07 après les changements d'identité (23 décembre 2026)

### Comparaison vérifiée

La comparaison GitHub entre le SHA runtime WSL2 `abdc69ae7de2ee33e7086cd3a068205bf65d8986` et le SHA code/tests `37db6933e645548720fd5ec3e574ca2223025ca5` indique 27 commits d'écart et plusieurs changements fonctionnels après la sonde WSL2, dont :

- `43dbbb64607f1158f4a60f70ade0001a424ec7d9` — liaison des handles worker à l'identité systemd de génération.
- `7d94a71a8f5780faf0a20c9c1d9e77e5f0dac354` — conservation et validation du MainPID du worker.
- `supervisor.py` : identité de génération/unité propriétaire/worker/cgroup ajoutée au `WorkerHandle`; validation des métadonnées retournées par le backend dans `Supervisor.spawn()`; nettoyage fail-closed en cas d'identité incohérente.
- `supervisor_daemon.py` : injection de `generation_id` et `supervisor_unit_name` au `Supervisor`.
- `supervisor_dispatcher.py` : contrôle génération et exposition des métadonnées d'identité dans le DTO RPC.
- `systemd_supervisor_runtime_probe.py` : assertions supplémentaires comparant l'identité du DTO RPC avec l'unité systemd et le ControlGroup réel.

Les changements dans `systemd_lifecycle.py` et `systemd_properties.py` sur cet intervalle sont des changements de docstrings; ils ne sont pas qualifiés ici de modifications comportementales. Le probe MemoryMax a également été corrigé pour fournir l'identité owner réelle, un log privé et le contrat complet de `start_worker`.

### Portée exacte des preuves actuelles

- WSL2 sur `abdc69a` : preuve runtime positive de l'ancienne révision du chemin launcher/daemon/RPC/worker.
- WSL2 sur `37db693` : Ruff format (173 fichiers), Ruff check et 79 tests ciblés réussis; **aucune nouvelle exécution de `systemd_supervisor_runtime_probe` n'est consignée sur ce SHA**.
- CI sur `37db693` : run `51408120767`, success 4/4. La CI standard ne lance pas la sonde runtime complète avec un gestionnaire systemd utilisateur.
- Les commits `d8ab650`, `5de9c20` et `a711edf` postérieurs sont documentaires; le code runtime qu'ils embarquent demeure celui de `37db693`.

### Décision corrective

- AUD-04 : **partiellement ouvert** jusqu'à l'exécution WSL2 de la sonde sur le code `37db693` ou un descendant dont les changements code sont identiques.
- AUD-05 : la preuve BindsTo/After et la terminaison worker issue de `abdc69a` est historique; revalidation requise sur le code renforcé. La politique de perte du client launcher demeure une question séparée ouverte.
- AUD-06 : la séparation Popen/systemd est confirmée par le code et les tests/CI dans le prototype; ne pas lui attribuer une preuve runtime postérieure à `abdc69a` avant la nouvelle sonde.
- Aucun résultat WSL2, aucun test et aucune clôture ne sont inventés par cette correction documentaire.


## Clarification — provenance complète de la preuve runtime après AUD-01 (23 décembre 2026)

La note erratum précédente avait comparé seulement abdc69a et 37db693, en omettant la validation intermédiaire du code d'identité renforcé. Cette omission conduisait à tort à demander une nouvelle sonde runtime pour la seule raison de ces changements.

- La clôture AUD-01/C1-C-01, section « Clôture AUD-01 / C1-C-01 — preuve WSL2 », confirme que l'utilisateur a exécuté sous WSL2 la sonde réelle systemd_supervisor_runtime_probe sur le code SHA 7d94a71a8f5780faf0a20c9c1d9e77e5f0dac354, après les changements de liaison WorkerHandle/MainPID/DTO RPC. HEAD documentaire : d4320cfc26183b017e4e5bdf38b9428c4aa8d88f.
- Résultat observé : result=success, cleanup_errors=[]. Arrêt normal et SIGKILL du daemon; worker disparu, unité inactive/dead et cgroup worker vide dans les deux scénarios. 51 tests ciblés ont également passé; CI code 51398677521 : success 4/4.
- La comparaison GitHub 7d94a71...37db693 (20 commits d'écart) montre que les changements non-documentaires postérieurs portent sur systemd_memory_max_runtime_probe.py, tests/test_supervisor.py et tests/test_systemd_memory_max_runtime_probe.py. Aucun changement ultérieur du chemin de lancement worker (Supervisor, daemon, dispatcher, backend, controller, lifecycle, launcher ou sonde supervisor runtime) n'apparaît dans cet intervalle.
- Ainsi, la preuve runtime 7d94a71 demeure pertinente pour le chemin de lancement worker inclus dans 37db693. Les ajouts ultérieurs de watchdog sont couverts par WSL2 (79 tests ciblés) et CI 4/4, sans modifier ce cycle de lancement.
- La demande précédente de rejouer la sonde C1-C-07 pour ces seuls changements est retirée. AUD-04 est clôturé avec portée limitée; AUD-05 reste partiel pour la perte du client launcher et les générations abandonnées; AUD-06 est clôturé au niveau du prototype. C9/C10 restent ouverts pour multi-workers/concurrence/descendants du vrai worker et arrêt du gestionnaire/session.
- Aucune nouvelle preuve n'est inventée; les résultats sont rattachés aux SHA et runs ci-dessus. Aucun merge, aucune acceptation globale de production ADR-007/T-008.


## AUD-07 — échéance IPC trop courte pour les opérations Supervisor (23 décembre 2026)

### Baseline / périmètre

- Dépôt : `Izahba80/SENSORIQ`.
- Branche : `fix/t008-adr007-controlled-integration`; PR #12 vers `spike/t-008-s2-v2-review`, ouverte/en brouillon/non fusionnée.
- HEAD audité : `7cc58d8752078e5e01db5f173b97d3e0dbc96ff7`; CI sur ce HEAD : run `51411234278`, **success 4/4**.
- Revue statique read-only; aucun fichier de code n'a été modifié.

### Finding confirmé

Le délai utilisé pour sonder l'arrivée d'un client est aussi appliqué à toute la transaction RPC, y compris l'exécution du handler et l'envoi de la réponse :

- `benchmarks/s2_executions/supervisor_daemon.py:30` définit `_RPC_POLL_TIMEOUT_SECONDS = 0.5`; `serve_forever()` (lignes 167-175) transmet cette valeur à `UnixSupervisorRpcServer.serve_once(timeout=...)`.
- `benchmarks/s2_executions/supervisor_ipc.py:338-341` calcule `effective_timeout = min(self._timeout, timeout)` puis crée `deadline` **avant** `accept()`.
- La même échéance borne la lecture de la requête (ligne 352), mais le handler synchrone est appelé ensuite (lignes 353-377); enfin `_send_payload(connection, response_payload, deadline)` réutilise cette échéance (ligne 378). `_send_payload()` appelle `_remaining(deadline)` (lignes 178-187), qui lève `SupervisorIpcError` lorsque le délai est expiré (lignes 96-100).
- Le handler `SupervisorRpcDispatcher.__call__()` est synchrone et protégé par un `RLock` (`supervisor_dispatcher.py:83-93`). Pour `spawn_worker`, il appelle `Supervisor.spawn()` (`supervisor_dispatcher.py:147-175`), qui déclenche le backend systemd et attend le handshake readiness.
- Le contrôleur systemd configure par défaut `startup_timeout=15 s` et `cleanup_timeout=10 s` (`systemd_controller.py:67-91`). Ce temps potentiel est incompatible avec l'échéance transactionnelle de 0,5 s imposée par le daemon.
- Le launcher transmet en plus `--rpc-timeout=command_timeout_s` (`systemd_supervisor_launcher.py:300-301)); sa valeur par défaut est 5 s (`systemd_supervisor_launcher.py:157-160`), comme le timeout client par défaut de `UnixSupervisorRpcClient` (`supervisor_ipc.py:416-434)). Cette valeur reste elle-même inférieure au démarrage readiness maximal de 15 s.
- Le dispatcher ne met en cache le résultat d'un spawn qu'après le retour de `Supervisor.spawn()` et la construction du DTO (`supervisor_dispatcher.py:195-199`). Si le démarrage prend plus de 0,5 s, le worker peut donc avoir été créé et enregistré dans le superviseur, alors que l'envoi de sa réponse RPC échoue. Le client finit par expirer à son tour si le serveur ne répond pas. Si le client n'a pas fourni explicitement un `request_id`, le client RPC a généré cet identifiant en interne (`supervisor_ipc.py:438-450)); il ne peut pas nécessairement le réutiliser après une exception de timeout. Un nouvel appel peut donc créer un second worker.
- Le serveur IPC accepte une connexion à la fois et traite le handler dans la boucle principale (`supervisor_ipc.py:329-379), `supervisor_daemon.py:167-189`); le dispatcher sérialise à nouveau les opérations via son verrou. Le backlog socket est de 16 connexions (`supervisor_ipc.py:304-310`), mais aucun test ne vérifie les files d'attente/clients qui se présentent simultanément.

**Conclusion : défaut de contrat temporel confirmé par lecture du code.** Le timeout de polling de 0,5 s ne peut pas servir de budget global pour un handler qui démarre un service systemd, attend readiness, arrête un worker ou exécute `wait_all`. Le risque concret est un effet de bord exécuté sans réponse corrélée reçue par le client, avec possibilité de nouvelle création lors d'une répétition sous un nouvel identifiant.

### Tests existants et lacune

- `tests/test_supervisor_ipc.py` couvre le round-trip, les credentials, les trames invalides et le timeout d'attente d'un client; aucun test ne fait durer le handler au-delà du timeout d'acceptation avant d'envoyer une réponse.
- `tests/test_supervisor_dispatcher.py` couvre l'idempotence par `request_id`, les conflits et la capacité; aucun test ne simule deux clients RPC simultanés ou une opération spawn longue traversant le délai serveur.
- `tests/test_systemd_supervisor_launcher.py` utilise des clients/runners simulés; il ne teste pas les budgets de bout en bout entre accept, exécution readiness, réponse serveur et timeout client.
- Le run CI `51411234278` passe, mais il ne ferme pas ce constat : la CI ne contient pas de scénario runtime systemd et aucun test de handler lent n'est actuellement déclaré dans ces suites.

### Correction à préparer après l'audit

1. Traiter `_RPC_POLL_TIMEOUT_SECONDS` uniquement comme délai de réveil/attente de `accept()`; démarrer une échéance distincte après accept pour lire la trame et envoyer la réponse.
2. Définir un budget de transaction RPC distinct des timeouts de commande systemd; il doit couvrir le `startup_timeout` du worker, les vérifications readiness/identité/journal et la marge de transport, ainsi que les opérations `kill_worker`/`wait_all`.
3. Aligner explicitement les budgets client et serveur; ne pas réutiliser automatiquement `command_timeout_s` (commande systemctl) comme timeout RPC.
4. Garantir qu'un timeout client après effet de bord peut rejouer le **même** `request_id` ou récupérer son résultat sans créer de second worker.
5. Ajouter tests de non-régression : handler dépassant le délai de polling; spawn avec readiness retardée; réponse corrélée après le délai d'accept; deux clients simultanés avec identifiants distincts; replay après timeout et vérification qu'un seul worker a été créé; opération kill/wait longue.

### Statut / dépendances

- **AUD-07 : ouvert, P1.** Aucun correctif applicatif tenté dans cette étape read-only.
- Dépendances : contrat IPC `serve_once`, boucle `SupervisorDaemon.serve_forever`, client `UnixSupervisorRpcClient`, `SupervisorRpcDispatcher`, timeouts du `SystemdWorkerController`.
- Interaction avec C9/C10 : les créations simultanées et les workers multiples ne peuvent être réputés validés avant correction du budget RPC et tests via le vrai chemin daemon/RPC/`Supervisor.spawn()`.
- Aucun changement de `main`, du backend Popen ou du chemin Windows Job Object. ADR-007/T-008 reste non accepté globalement en production.



## AUD-08 — probes runtime systemd obsolètes par rapport au contrat controller (23 décembre 2026)

### Baseline / périmètre

- Dépôt : `Izahba80/SENSORIQ`; branche `fix/t008-adr007-controlled-integration`; PR #12 vers `spike/t-008-s2-v2-review`, ouverte/en brouillon/non fusionnée.
- HEAD audité : `81af7cd3073b9db2d295806852d6531f01c47ae3`; CI run `51412291408`, **success 4/4**.
- Revue statique read-only; aucun code runtime modifié dans cette tranche.

### Incompatibilité de signature confirmée

La signature actuelle de `SystemdWorkerController.start_worker()` dans `benchmarks/s2_executions/systemd_controller.py:445-460` exige les arguments obligatoires suivants : `supervisor_identity`, `working_directory` et `log_path`, en plus de l'unité worker/superviseur, de la commande, de MemoryMax et du handshake readiness.

Trois probes livrent encore l'ancienne forme d'appel et omettent ces trois arguments :

- `benchmarks/s2_executions/systemd_controller_runtime_probe.py:280-290`;
- `benchmarks/s2_executions/systemd_readiness_runtime_probe.py:244-254`;
- `benchmarks/s2_executions/systemd_worker_sigkill_runtime_probe.py:261-271`.

L'appel provoquera un `TypeError` avant le démarrage de l'unité worker. Pour le probe SIGKILL, le `finally` tente ensuite d'arrêter l'unité superviseur synthétique, mais le TypeError n'appartient pas à son tuple d'exceptions gérées et peut remonter sans rapport JSON normalisé.

### Portée des anciens résultats

- Le registre historique rapporte `systemd_worker_sigkill_runtime_probe.py` en `status=AVAILABLE` sous WSL2 sur le commit court `2be0cfd` (section « Résultat runtime — isolation SIGKILL et arrêt superviseur », 15 décembre 2026). Cette preuve est valide pour la version exécutée à cette époque, pas pour la source actuelle qui a depuis évolué.
- Les anciens résultats `status=AVAILABLE` de `systemd_controller_runtime_probe.py` et `systemd_readiness_runtime_probe.py` restent également des preuves historiques du code de leurs commits d'exécution; ils ne démontrent pas l'exécutabilité des probes au HEAD actuel.
- À titre de comparaison, `systemd_memory_max_runtime_probe.py` a été adapté : son appel (`systemd_memory_max_runtime_probe.py:279-296`) passe `supervisor_identity`, `working_directory` et `log_path`. Un test AST dédié dans `tests/test_systemd_memory_max_runtime_probe.py` vérifie son contrat d'appel. Les trois probes ci-dessus n'ont pas de garde-fou équivalent.
- `tests/test_systemd_controller.py` utilise des runners simulés pour contrôler le contrôleur; cela ne valide pas que les scripts runtime lui fournissent encore la signature obligatoire.

**Conclusion : AUD-08 ouvert.** Les anciennes preuves runtime ne doivent pas être présentées comme reproductibles sur le HEAD actuel avant actualisation des probes.

### CI et tests manquants

- Le workflow `.github/workflows/ci.yml:96-139` exécute le diagnostic Linux parent-death avec `systemd_cgroup_probe.py` et le scénario `parent_death`; il ne lance pas ces trois runtime probes.
- Les tests du contrôleur sont simulés et ne valident pas les appels directs des scripts runtime.
- Ajouter des tests AST de contrat pour chaque probe appelant `start_worker()`, ou un helper commun construit à partir de la signature publique; les tests doivent échouer si un argument obligatoire est omis.
- Après correction, exécuter chaque probe WSL2 pertinente sur un SHA exact; enregistrer le JSON et la sortie de chaque scénario, pas seulement le statut AVAILABLE.

### Statut / dépendances

- **AUD-08 : ouvert, P2** (fiabilité des artefacts de preuve; pas un défaut produit du backend lui-même).
- Dépendances : `SystemdWorkerController.start_worker()`, identité propriétaire `SupervisorIdentity`, logs privés, working directory, readiness v3, probes directes du contrôleur.
- Aucun changement du backend Popen, du chemin Windows Job Object ou de `main`. ADR-007/T-008 reste non accepté globalement en production.



## C9/C10 — matrice de couverture runtime actualisée (23 décembre 2026)

| Scénario attendu par ADR-0010 / contrat | Preuve relevée | Portée réelle / état |
|---|---|---|
| Arrêt normal du daemon réel et nettoyage d'un worker systemd | Sonde WSL2 `systemd_supervisor_runtime_probe` sur le code `7d94a71`, result=success, cgroup worker vide. | **Démontré** pour un worker par génération. |
| SIGKILL du MainPID daemon réel et nettoyage de son worker | Même sonde WSL2 `7d94a71`, Result=signal / ExecMainStatus=9, worker absent, cgroup vide. | **Démontré** pour un worker par génération. |
| SIGKILL d'un worker A, son enfant détaché disparaît, worker B survit | Probe synthétique `systemd_worker_sigkill_runtime_probe`, résultat WSL2 historique `status=AVAILABLE` sur `2be0cfd`. | **Historique contrôleur seulement**; le probe direct est obsolète sur le HEAD actuel (AUD-08). |
| Arrêt d'un seul worker sans affecter les autres via le vrai daemon/RPC | Aucune sonde runtime actuelle ne lance deux workers par RPC dans la même génération. | **Non démontré end-to-end.** |
| Créations RPC simultanées/concurrentes | `UnixSupervisorRpcServer` accepte puis traite une requête à la fois; `SupervisorRpcDispatcher` sérialise aussi par `RLock`. Les délais par opération sont désormais distincts du poll d'acceptation, mais plusieurs clients simultanés et le temps d'attente en file ne sont pas testés. | **Non démontré**; reste un gap C9/C10 distinct de la correction du délai de transaction AUD-07. |
| Descendant créé par le vrai `worker.py` nettoyé via l'unité worker réelle | Le hook `--spawn-child-first` existe dans `worker.py:177-181,281-286,450-456` et `Supervisor.spawn()` accepte `spawn_child_first` (`supervisor.py:178-193,268-269`), mais le schéma RPC (`supervisor_rpc.py:143-158`) ne l'autorise pas et le dispatcher (`supervisor_dispatcher.py:149-164`) ne le transmet pas. | **Non démontré dans le vrai chemin daemon/RPC.** Le probe synthétique actuel emploie son propre script worker/child et ne passe pas par `worker.py`. |
| Générations successives | La sonde réelle démarre puis arrête une génération normale, puis démarre une seconde génération pour SIGKILL. | **Démontré séquentiellement**; pas de générations simultanées ni de redémarrage/récupération avec état résiduel. |
| Arrêt du gestionnaire systemd utilisateur / session | Aucun scénario WSL2 actuel trouvé dans les probes ou dans le workflow CI. | **Non démontré.** |
| Disparition brutale du client launcher et récupération du daemon persistant | Pas de lien de durée de vie client observé; `handle.stop()` est explicite. Aucune stratégie/sonde de découverte-récupération d'une génération abandonnée. | **Non démontré**, finding résiduel AUD-05. |
| Nettoyage après démarrage worker partiel/échec readiness sur vrai systemd | Chemins de nettoyage couverts par tests simulés et branches de code; pas de preuve runtime exhaustive au travers du daemon/RPC pour tous les points de panne. | **Partiel**; ajouter des fautes injectées après création d'unité et vérifier unités/cgroups orphelins. |

### Conséquence de séquencement

1. Corriger AUD-07 (budgets RPC) avant de mener les essais multi-clients/concurrence.
2. Corriger AUD-08 : mettre à jour les trois probes directes du controller à sa signature actuelle et ajouter des garde-fous de contrat.
3. Créer une probe intégrée au vrai daemon/RPC qui lance au moins deux vrais workers par génération; permettre un descendant de test issu du vrai `worker.py` sans exposer une option dangereuse en production.
4. Tester l'arrêt individuel A/B, la mort du daemon avec plusieurs workers, deux générations simultanées, puis l'arrêt contrôlé du gestionnaire user/session.
5. Définir la politique explicite de perte du client launcher et de récupération d'une génération persistante avant de clôturer AUD-05/C9/C10.

La CI verte actuelle ne clôt pas ces scénarios : les sondes runtime complètes ne sont pas exécutées par le workflow standard. Aucun changement de code ni aucune nouvelle exécution WSL2 ne sont revendiqués par cette revue.


 
## DOC-03 — synchronisation du statut normatif ADR-0010 / contrat T-008 (23 décembre 2026)

- **Anomalie initiale :** l'en-tête et la section 10 de `docs/T008_SYSTEMD_BACKEND_CONTRACT.md` indiquaient encore que le contrat n'était pas implémenté et que `Supervisor.spawn()`, `WorkerHandle` et le watchdog étaient inchangés. Ces phrases étaient valides à une étape antérieure, mais plus au HEAD courant du prototype.
- **Anomalie initiale :** `docs/adr/0010-systemd-worker-lifecycle.md` conservait des statuts historiques C1-E/C1-G/C1-H affirmant que le backend worker restait Popen, que le vrai worker n'émettait pas readiness v3 ou que la sonde WSL2 n'avait pas été exécutée. Des sections ultérieures avaient corrigé ces éléments sans fournir une synthèse normative unique.
- **Correction documentaire :** les deux documents portent maintenant un statut consolidé daté du 23 décembre 2026 qui distingue explicitement l'implémentation opt-in du prototype T-008, les preuves runtime/CI de portée limitée, l'absence d'intégration dans la CLI/wheel distribués, et les gates AUD-02/AUD-05/AUD-07/AUD-08/C9/C10 qui restent ouvertes.
- **Historique préservé :** les sections de revue datées ne sont pas supprimées; le nouvel état consolidé les supersède lorsqu'elles décrivent un stade antérieur.
- **Décision : DOC-03 corrigé.** Aucun code applicatif modifié; aucune acceptation production ADR-007/T-008 n'est déclarée.


## Correction et validation AUD-07 — délais RPC (23 décembre 2026)

### Baseline, branche et publication

- Baseline documentaire/code avant le lot : `cf9ff2f98cda15ee5e88f555586638108502fc45`; CI run `51414051820`, success 4/4.
- Branche : `fix/t008-adr007-controlled-integration`; PR #12 vers `spike/t-008-s2-v2-review`, toujours ouverte/en brouillon/non fusionnée.
- Correctif final : commit `60df9c24f6ddc30ba35352a972be6b6b74af2f45`. Diff net depuis la baseline : quatre fichiers.
- Historique de publication : `672ea163a81bce06ee0b206d16f713f833a89ea5` a introduit le correctif initial, mais sa CI `51415328547` a échoué à l'étape Ruff format (assertions à reformater); commits suivants annulés/supersédés. Le HEAD final `60df9c2` réapplique le correctif avec le formatage conforme. CI finale à retenir : run `51415741959`, success 4/4.

### Modifications code

- `benchmarks/s2_executions/supervisor_daemon.py` — `SupervisorDaemon.serve_forever()` transmet désormais `accept_timeout=0.5` au poll du socket; il ne réduit plus le budget de transaction RPC à 0,5 s.
- `benchmarks/s2_executions/supervisor_ipc.py` — `UnixSupervisorRpcServer.serve_once()` sépare le délai d'acceptation du délai de lecture de requête et de réponse. L'échéance de réponse est calculée après décodage de l'opération.
- Même module — `_rpc_timeout_for_request()` applique des budgets identiques côté client et serveur : spawn 30 s (15 s startup + 10 s cleanup + 5 s de marge), kill 15 s (10 s cleanup + 5 s), wait_all = `timeout_s + 5 s`; les autres opérations conservent le délai par défaut.
- Le contrat de retry dépend toujours d'un `request_id` stable fourni explicitement lors des appels répétés. Le dispatcher garde en cache le résultat `spawn_worker` par génération et refuse la réutilisation d'un identifiant pour une commande différente. Aucun retry automatique n'est ajouté.

### Fichiers et tests

- `benchmarks/s2_executions/tests/test_supervisor_ipc.py` : test des budgets par opération et test d'un handler `spawn_worker` de 0,1 s, supérieur au poll d'acceptation de 0,01 s, avec réponse corrélée et `request_id` conservé.
- `benchmarks/s2_executions/tests/test_supervisor_daemon.py` : vérifie que le daemon transmet bien le budget du poll via `accept_timeout`.
- Les tests existants `test_supervisor_dispatcher.py::test_spawn_retry_with_same_request_id_returns_cached_result` et le test de conflit d'identifiant couvrent le cache idempotent du spawn; pour le transport, l'appelant doit transmettre le même identifiant explicite au retry.

### Preuves de validation

- WSL2, SHA exact `60df9c24f6ddc30ba35352a972be6b6b74af2f45` : `uv run ruff format --check` — 173 fichiers déjà formatés; `uv run ruff check` — tous les contrôles réussis; tests `test_supervisor_ipc.py` + `test_supervisor_daemon.py` — **22 passés en 0,34 s**.
- GitHub Actions run `51415741959` sur le même SHA : **success 4/4** — Ubuntu, Windows, T-008 Linux parent-death diagnostic, PostgreSQL integration.
- Décision : **défaut de budget RPC corrigé et vérifié pour les transactions individuelles/séquentielles et les opérations spawn/kill/wait couvertes**.

### Limites et statut résiduel

- Le serveur accepte et traite toujours les connexions séquentiellement; le dispatcher conserve son verrou de sérialisation. Le temps d'attente en file et plusieurs clients réellement concurrents restent à tester.
- Pas de preuve WSL2 d'un démarrage worker systemd réel retardé au-delà de 0,5 s sur ce nouveau HEAD; le test IPC utilise un handler lent simulé. La CI standard ne constitue pas une sonde runtime multi-workers.
- **Statut AUD-07 : corrigé avec portée limitée.** Ne pas clôturer C9/C10 : concurrence multi-clients, multi-workers par RPC, descendants du vrai worker, générations simultanées et arrêt user-manager/session restent ouverts.
- Aucun changement de `main`, du backend Popen par défaut ou du chemin Windows Job Object. PR #12 reste draft/open/unmerged; ADR-007/T-008 n'est pas accepté globalement en production.
- Prochaine correction : **AUD-08**, actualiser les trois probes directes du contrôleur à la signature de `SystemdWorkerController.start_worker()` et ajouter les garde-fous de contrat avant leur validation WSL2.

## AUD-08 — correction du déchargement des unités transitoires (23 décembre 2026)

### Baseline et diagnostic runtime

- Baseline examinée : `6788344b79a33b24f2ab51509d7a6ecabbc79cfc`, branche `fix/t008-adr007-controlled-integration`, PR #12 vers `spike/t-008-s2-v2-review`.
- Sur WSL2, les trois probes `systemd_readiness_runtime_probe`, `systemd_controller_runtime_probe` et `systemd_worker_sigkill_runtime_probe` s'interrompent avec `SystemdExitStatusUnavailableError: ExecMainCode=0`.
- Vérification directe des quatre unités du probe SIGKILL : `systemctl show` retourne `exit=0`, `LoadState=not-found`, `ActiveState=inactive`, `SubState=dead`, `MainPID=0`, `ExecMainPID=0`, `ExecMainCode=0`, `ExecMainStatus=0`, `ControlGroup=`.
- Cause confirmée : `SystemdServiceWorkerLifecycle._properties()` ne demandait pas `LoadState`. Le succès de `systemctl show` sur une unité déchargée était donc interprété comme un instantané terminal chargé, avec des propriétés d'exécution remises à zéro. Le chemin de confirmation existant `_unit_is_confirmed_gone()` n'était appelé que si la commande retournait un code non nul.
- Les probes appelaient `wait()` pour vérifier le nettoyage, alors que cette méthode doit fournir un code de sortie. Or le code de sortie peut être indisponible après déchargement de l'unité, même si le cgroup a bien disparu.

### Correction publiée dans ce lot

- `systemd_lifecycle.py` : interroge désormais `LoadState`; `not-found` passe par la double confirmation existante (cgroup absent avant et après la requête `LoadState`). Les états chargés inattendus restent refusés.
- `wait()` et `returncode` conservent une erreur explicite de statut indisponible lorsque l'unité est déchargée; aucune sortie réussie n'est inventée.
- Les trois probes remplacent l'attente de code de sortie après arrêt par `wait_for_empty()`, qui vérifie un état terminal et un cgroup vide, ou une unité déchargée avec cgroup confirmé absent.
- `test_systemd_lifecycle.py` simule le comportement WSL2 observé : `systemctl show` réussi avec `LoadState=not-found`, ainsi que le maintien du refus quand le cgroup existe encore et le statut de sortie indisponible de `wait()`.

### État des preuves et gates

- La disparition de A et de son enfant après SIGKILL, ainsi que la survie de B à ce SIGKILL, sont observées dans l'exécution précédente.
- Les fichiers de diagnostic ont aussi montré l'absence finale des processus A, A2, B et superviseur, mais le probe s'était interrompu et son `finally` avait effectué le nettoyage. Cela ne prouve pas encore que les assertions de nettoyage normal du scénario ont été exécutées.
- Validation locale/Ruff, CI du nouveau SHA et nouvelle exécution WSL2 des trois probes : **en attente**. AUD-08 reste ouvert jusqu'à preuves concordantes.
- PR #12 reste draft/open/unmerged; `main` inchangée; backend Popen par défaut et chemin Windows Job Object préservés. ADR-007/T-008 n'est pas accepté globalement en production.

### Erratum de validation — doubles de tests du cycle systemd (23 décembre 2026)

- Validation WSL2 du premier HEAD corrigé `edced3e28854112ff97f37f93948dae48936a969` : Ruff format a échoué sur un test; Ruff check est passé; 52 tests ont réussi et 3 tests `test_systemd_controller.py` ont échoué.
- Cause : le `FakeRunner` du contrôleur renvoyait un instantané partiel (LoadState, ActiveState, ControlGroup) lorsqu'une requête de lifecycle incluait `LoadState`. Le code de production exige à juste titre les propriétés complètes pour valider le cycle de vie; le double de test ne reflétait plus la requête étendue.
- Correction de test : le `FakeRunner` renvoie maintenant uniquement LoadState pour une requête LoadState isolée, et l'instantané complet du worker pour la requête combinée. Le test de statut indisponible est formaté avec Ruff.
- Le nouveau résultat WSL2 et la CI du HEAD final restent à obtenir; ne pas qualifier AUD-08 de corrigé/clos avant validation.

### Correction Ruff — AUD-08 (23 décembre 2026)

- CI run `51423413818` sur le SHA `fb0aed451026eaf5705ba907c1bf6d33e1b9efd9` : Ubuntu et Windows ont échoué uniquement à l'étape `Format`; PostgreSQL et Linux parent-death ont réussi.
- Les journaux des deux plateformes identifient la même ligne dans `benchmarks/s2_executions/tests/test_systemd_lifecycle.py:282`. Ruff demande de placer l'appel `pytest.raises(...)` sur une seule ligne.
- Correction limitée au formatage de ce test. Aucun changement du comportement applicatif.
- Nouvelle CI et revalidation locale du SHA correctif : en attente. AUD-08 reste ouvert.

### Validation finale WSL2 — AUD-08 (23 décembre 2026)

- HEAD testé : 025cb7ed9bf800eb2ad55ccde154293447c84891; branche fix/t008-adr007-controlled-integration; PR #12 vers spike/t-008-s2-v2-review.
- Validation locale rapportée sur ce SHA : ruff format --check — 175 fichiers déjà formatés; ruff check — tous les contrôles réussis; test_systemd_lifecycle.py + test_systemd_controller.py — **55 tests passés**.
- CI GitHub Actions sur le même SHA : run 51423872155, **success 4/4** (Ubuntu, Windows, PostgreSQL integration, T-008 Linux parent-death diagnostic).
- Probe systemd_readiness_runtime_probe : status=AVAILABLE; readiness authentifiée; PID du pair Unix égal au MainPID; worker et superviseur démarrés puis arrêtés (worker_stopped=true, supervisor_stopped=true).
- Probe systemd_controller_runtime_probe : status=AVAILABLE; deux workers authentifiés dans des cgroups distincts; arrêt indépendant de A; B survit à l'arrêt de A; le SIGKILL du superviseur rend l'unité inactive et supprime B ainsi que son enfant.
- Probe systemd_worker_sigkill_runtime_probe : status=AVAILABLE; SIGKILL de A supprime A et son enfant sans affecter B; un worker de remplacement est authentifié dans un cgroup distinct puis arrêté; l'arrêt normal du superviseur supprime B et son enfant.
- **Décision : AUD-08 corrigé et validé pour les trois scénarios runtime exercés sous WSL2 avec le gestionnaire systemd utilisateur.** La distinction entre statut de sortie inconnu après déchargement et preuve de nettoyage du cgroup est conservée; les probes utilisent wait_for_empty() pour les assertions de nettoyage.
- **Portée non étendue :** ces résultats ne clôturent pas C9/C10, ne prouvent pas la perte/récupération de session ou du user-manager, la concurrence multi-clients, ni les scénarios de descendants réels via le daemon/RPC. Ils ne constituent pas une acceptation de T-008/ADR-007 en production.
- PR #12 reste ouverte/en brouillon/non fusionnée; aucun merge n'est effectué. main reste inchangée au SHA 339f0598287432ad65ba05babea389a684a764b3. Le changement documentaire déclenche une nouvelle CI, à enregistrer séparément.

## Réactualisation read-only — AUD-02 / intégration au produit distribué (23 décembre 2026)

### Baseline et vérification de non-régression

- HEAD examiné : 421aa906a1381f204c717f10712169c151fd1073; branche fix/t008-adr007-controlled-integration; PR #12 vers spike/t-008-s2-v2-review.
- Le constat AUD-02 déjà relevé sur le HEAD documentaire d8ab650 est toujours présent. Les blobs de pyproject.toml, src/sensoriq/cli/main.py, src/sensoriq/__main__.py, tests/integration/test_cli_serve.py et benchmarks/s2_executions/systemd_supervisor_launcher.py sont identiques à ceux du HEAD d8ab650.
- Aucun fichier applicatif n'a été modifié pendant cette revue.

### Constats confirmés

- pyproject.toml:25-26 : le seul script console est sensoriq = sensoriq.cli.main:main.
- pyproject.toml:44-46 : la cible wheel ne contient que src/sensoriq et migrations; benchmarks/s2_executions n'est pas empaqueté.
- src/sensoriq/cli/main.py:54-75 : les sous-commandes sont seulement info et serve. main() (lignes 241-263) ne sélectionne aucun launcher ni daemon systemd.
- src/sensoriq/cli/main.py:172-238 : serve prépare la base metadata, crée l'application FastAPI et lance Uvicorn sur loopback; aucun superviseur d'exécution n'est démarré ou arrêté par ce chemin.
- benchmarks/s2_executions/systemd_supervisor_launcher.py:254-285 : le launcher exécute le module benchmarks.s2_executions.supervisor_daemon avec python -m. Ce module est absent du wheel actuel.
- benchmarks/s2_executions/supervisor_daemon.py:14-27 importe directement les modules du prototype sous benchmarks.s2_executions.
- benchmarks/s2_executions/supervisor.py:16 et worker.py:27 importent psutil au niveau module; pyproject.toml:35 place psutil dans le groupe dev, pas dans les dépendances de runtime. Le module tasks.py importe DuckDB dynamiquement pour les tâches duckdb_bounded; DuckDB est également dans le groupe dev seulement.
- tests/integration/test_cli_serve.py:18-79 couvre migrations, création du propriétaire local, API et serveur loopback; aucun test ne vérifie le démarrage/arrêt du daemon ou du backend systemd depuis la CLI.
- La frontière produit/prototype est donc réelle : la chaîne systemd fonctionne dans le prototype, mais elle n'est ni empaquetée ni sélectionnée par l'application distribuée. Cela ne remet pas en cause les preuves runtime du prototype.

### Décision

- **AUD-02 reste ouvert (P1), confirmé sur le HEAD 421aa906a1381f204c717f10712169c151fd1073.** Il s'agit d'un gap d'intégration et de distribution, pas d'un défaut du prototype systemd.
- Ne pas ajouter simplement benchmarks/ au wheel : cela publierait une arborescence de banc/probes comme runtime produit et ne résoudrait pas la dépendance psutil.
- Proposition de correction à instruire en lot dédié :
  1. Extraire les modules runtime nécessaires vers un paquet produit, par exemple src/sensoriq/execution; conserver les probes, fixtures et outils d'audit dans benchmarks/.
  2. Définir les dépendances runtime de l'exécution : psutil doit être fourni explicitement par le paquet ou un extra d'exécution; DuckDB doit être un extra/runtime dependency si la tâche duckdb_bounded est activée.
  3. Ajouter une commande CLI explicite de gestion du host d'exécution (démarrage, inspection, arrêt/récupération) sans démarrage implicite depuis sensoriq serve.
  4. Définir le stockage privé de l'identité de génération et la politique de récupération du daemon entre deux invocations CLI; le handle courant du launcher est en mémoire.
  5. Ajouter un test d'installation wheel et des tests CLI/launcher, puis une preuve WSL2 du cycle CLI → systemd daemon → RPC → arrêt; conserver Windows Job Object et Popen par défaut.
- La soumission de travaux par l'API et la relation entre la base metadata et la file d'exécution restent à spécifier séparément; démarrer un daemon sans contrat de soumission ne constituerait pas une intégration fonctionnelle.
- Revue read-only : aucune modification du code applicatif, aucun changement de main, aucun merge. ADR-007/T-008 n'est pas accepté globalement en production.
## AUD-02 — lot 1 : extraction du runtime dans le paquet produit (23 décembre 2026)

### Changements publiés

- Branche fix/t008-adr007-controlled-integration; HEAD validé : 6c716322bc751bb755f5f94efaa1bb8241fe1987.
- Le runtime d’exécution est maintenant sous src/sensoriq/execution/ : 28 modules Python runtime plus __init__.py. Cela inclut Supervisor, worker, stockage, gouverneur de ressources, cycle de vie POSIX/Windows, backends Popen/systemd, contrôleur, launcher, readiness, identité et RPC.
- Les 28 chemins de compatibilité correspondants sous benchmarks/s2_executions/ réexportent les modules sensoriq.execution.*; probes, scénarios, rapports et tests restent dans l’espace benchmark.
- Les entrypoints exécutés par subprocess sont maintenant sensoriq.execution.worker et sensoriq.execution.supervisor_daemon.
- psutil>=7.2.2 a été déplacé dans les dépendances runtime de pyproject.toml; uv.lock a été actualisé. DuckDB reste dans le groupe dev; aucun extra/runtime DuckDB n’a été défini dans ce lot.
- Les répertoires de travail par défaut du Supervisor et du launcher sont dérivés du chemin du paquet installé, pas du répertoire courant. Le calcul de racine du dépôt est gardé dans le module benchmark scenarios.py.
- Les accès POSIX optionnels AF_UNIX, geteuid et fchmod sont vérifiés par capacité avant utilisation, préservant les imports et le typage Windows. Le chemin Windows Popen/Job Object reste inchangé.
- tests/test_execution_packaging.py vérifie la localisation du module produit, l’identité des alias de compatibilité, l’import des entrypoints et les chemins par défaut ancrés au paquet. Les attentes des tests Worker/launcher ont été alignées sur les nouveaux entrypoints.

### Preuves

- CI GitHub Actions sur le HEAD 6c716322bc751bb755f5f94efaa1bb8241fe1987, run 51432592900 : **success 4/4**.
- Ubuntu : Format, Ruff, mypy, contrats d’architecture, tests généraux et tests T-008 S2 réussis.
- Windows : Format, Ruff, mypy, contrats d’architecture, tests généraux et tests T-008 S2 réussis.
- PostgreSQL integration : succès.
- T-008 Linux parent-death diagnostic : succès. Le probe cgroup et la sonde parent-death ont terminé avec succès après séparation de la racine benchmark et de la racine du paquet.

### Limites et statut

- **Décision : lot 1 d’AUD-02 livré et validé par CI; AUD-02 reste ouvert (P1).** La commande CLI explicite start/status/stop, la persistance et la reconnexion à une génération existante, l’adoption/récupération après crash du client, ainsi que le contrat de soumission API vers la file ne sont pas implémentés.
- Le wheel n’a pas encore fait l’objet d’une inspection de son archive installée par l’utilisateur. La CI prouve le build et l’import du paquet dans son environnement, mais ne remplace pas la vérification locale uv build --wheel puis l’inventaire des fichiers ZIP.
- DuckDB n’est pas promu en dépendance runtime; un extra d’exécution devra être défini si la capacité duckdb_bounded entre dans le produit.
- Ne pas démarrer le daemon implicitement via sensoriq serve; le contrat de soumission des travaux et le lien entre la base metadata et la file sont préalables.
- Aucune modification de main, aucun merge. Windows Job Object et Popen par défaut sont préservés. Aucune acceptation globale de production ADR-007/T-008.

## Revalidation WSL2 — extraction runtime / archive wheel (23 décembre 2026)

- Synchronisation locale confirmée sur le SHA de code `af6596800c0b41b07e8bee7466d9c85ddb56cd8a`; `git status` ne signalait aucune modification locale.
- Contrôles locaux : `uv run ruff format --check` réussi (205 fichiers), `uv run ruff check` réussi, `uv run mypy` réussi (69 fichiers).
- Tests ciblés (`benchmarks/s2_executions/tests` et `tests/test_execution_packaging.py`) : **539 passés, 4 ignorés, 2 échoués**. Les deux échecs sont les paramètres de `test_configuration_initialization_rejects_unsupported_schema_without_data_loss` dans `test_resource_governor_config_schema.py`; l'insertion SQL utilise les littéraux `10_000` et `6_000`, rejetés par la version SQLite du WSL2 (`unrecognized token: "10_000"`). Le correctif du présent lot remplace seulement ces littéraux du fixture par `10000` et `6000`; il ne modifie pas le runtime.
- `uv build --wheel` a construit `dist/sensoriq-0.0.0-py3-none-any.whl`. L'inspection ZIP n'a pas été exécutée : la commande système `python` est absente dans WSL2. Elle doit être reprise avec `uv run python` pour vérifier les modules runtime, l'absence du package benchmark et la déclaration de `psutil`.
- La CI sur le SHA précédent `af659680` (run `51433263894`) est verte 4/4; elle ne remplace pas la revalidation locale sur le correctif de portabilité.
- **AUD-02 reste ouvert (P1)**. La clôture du lot 1 attend le rerun local des tests, l'inspection réelle du wheel et la CI sur le nouveau commit. CLI de gestion, persistance/récupération/reconnexion et contrat API/file restent hors de ce lot.
- PR #12 reste draft/open/unmerged; `main` reste inchangée; aucune acceptation production ADR-007/T-008.

## Revalidation locale finale — AUD-02 lot 1 (23 décembre 2026)

- Dépôt WSL2 synchronisé et validé sur le commit de correction du fixture 51d3c4c09751007e1d0cda34ce85a27ff9fabeef; arbre local propre.
- Ruff format : **205 fichiers déjà formatés**; Ruff check : **OK**; mypy : **OK, 69 fichiers**.
- Tests ciblés (benchmarks/s2_executions/tests et tests/test_execution_packaging.py) : **541 passed, 4 skipped, 0 failed** en 24,46 s. Les quatre ignorés concernent les scénarios de création suspendue spécifiques à Windows; le défaut des littéraux SQL du fixture a été corrigé sans changement de logique runtime.
- Wheel dist/sensoriq-0.0.0-py3-none-any.whl construit par uv build --wheel, puis inspecté avec uv run python. Vérifications réussies : modules runtime requis présents; aucun fichier/package benchmarks/ distribué; métadonnée Requires-Dist: psutil présente.
- CI GitHub Actions sur le même SHA 51d3c4c09751007e1d0cda34ce85a27ff9fabeef, run **51437582808 : success 4/4** — Ubuntu, Windows, PostgreSQL integration, T-008 Linux parent-death diagnostic.
- **Décision : AUD-02 lot 1 (extraction et packaging du runtime) validé sur WSL2 et CI. AUD-02 global reste ouvert (P1)** : CLI explicite start/status/stop, état durable et reconnexion/récupération des générations/daemon, ainsi que contrat de soumission API vers la file d'exécution non implémentés.
- La construction et l'inspection du wheel ne constituent pas un test complet d'installation/exécution dans un environnement isolé; ce contrôle peut être ajouté aux validations d'intégration ultérieures.
- PR #12 reste draft/open/unmerged; main inchangée; aucun merge et aucune acceptation de production ADR-007/T-008.

## AUD-02 — lot 2 : orchestration CLI et état de génération (implémentation à valider)

- Commandes explicites ajoutées : sensoriq supervisor start/status/stop. Elles sont limitées à Linux + systemd utilisateur; elles n'altèrent pas le chemin Windows Popen/Job Object.
- Nouveau store SQLite local, distinct de la base metadata et de la file des workers. Par défaut, il se trouve sous le répertoire d'état utilisateur platformdirs/SensorIQ/execution/supervisor.sqlite3; le dossier est privé (0700) et le fichier (0600) sous POSIX.
- Réservation atomique via BEGIN IMMEDIATE avant systemd-run; un seul slot de génération non arrêtée est autorisé. Phases persistées : starting, running, stopping, stopped. Un état non résolu bloque tout second démarrage.
- Le launcher reçoit l'identifiant réservé, et connect() réinspecte l'identité systemd, vérifie le PID/cgroup, puis effectue un ping RPC génération-aware avant de réutiliser le daemon.
- stop() tente d'abord shutdown RPC authentifié. Si le socket ne répond pas, il arrête uniquement l'unité construite depuis le generation_id persistant et ne clôt l'état qu'après confirmation de l'unité inactive et du cgroup vide/absent.
- Le daemon n'est toujours pas démarré implicitement par sensoriq serve. Aucun contrat API → file de travaux n'est ajouté dans ce lot.
- Tests ajoutés : persistance entre instances du store, exclusion des démarrages concurrents, transitions d'état, permissions/symlink, reconnexion launcher et cycle CLI start/status/stop. Les contrôles locaux WSL2 et CI sur le nouveau commit sont en attente.
- **AUD-02 reste ouvert (P1)** jusqu'à validation CI + WSL2 du lot 2 et définition/implémentation du contrat API/file. La gestion CLI ne constitue pas une acceptation de production ADR-007/T-008.
- PR #12 reste draft/open/unmerged; main inchangée; aucun merge.

## AUD-02 lot 2 — résultat CI initial et correction de format (23 décembre 2026)

- Commit d'implémentation initial : ed1735ef395d720ce8514e4fc2fb2cb7365ee509; run 51447340406.
- Ubuntu et Windows ont échoué uniquement à l'étape Ruff format --check sur quatre fichiers. Les étapes Ruff check, mypy et pytest de ces deux jobs n'ont donc pas été exécutées. PostgreSQL integration et T-008 Linux parent-death diagnostic ont réussi.
- Correction de formatage sans modification de comportement portée par 66fb29f5519b3e8ff0938fd720df50ada92428a5.
- Les contrôles du nouveau HEAD restent à obtenir; aucune validation CI du lot 2 n'est revendiquée à ce stade.

## AUD-02 lot 2 — corrections de lint et transitions atomiques

- CI du HEAD documentaire précédent a78e5a734288642b336ff45a5f06ed8a726396d7, run 51448151603 : Ubuntu et Windows ont franchi Ruff format, puis échoué à Ruff check; PostgreSQL et T-008 Linux parent-death ont réussi.
- Ruff a signalé S608 sur les requêtes SQL construites par interpolation, E501 dans le message d'erreur CLI, PT018 dans deux assertions et I001 dans le fichier de tests d'état. Les requêtes SQL sont maintenant des chaînes statiques avec paramètres liés; la règle S608 n'est pas désactivée. Les assertions ont été séparées et les autres problèmes corrigés.
- Revue de logique : les transitions du store sont désormais vérifiées sous BEGIN IMMEDIATE contre la phase persistée. running accepte starting/running; stopping accepte starting/running/stopping; stopped accepte starting/running/stopping/stopped. Une transition non autorisée échoue sans modifier l'état.
- Connexions SQLite explicitement fermées via contextlib.closing, y compris après transaction terminée ou erreur.
- Nouveau commit code/documentation : validation CI et exécution WSL2 du nouveau HEAD encore en attente. Aucun résultat de pytest ou mypy n'est revendiqué sur cette correction.
- AUD-02 global reste P1/ouvert. PR #12 reste draft/open/unmerged; main inchangée; aucun merge.

## AUD-02 lot 2 — deuxième gate lint et correction mypy

- CI run 51449889174 sur le HEAD précédent : formatage et Ruff check ont réussi; mypy a échoué uniquement sur le test CLI (Module "sensoriq.cli.main" does not explicitly export attribute "sys"). PostgreSQL et diagnostic Linux parent-death ont réussi; le job Windows était encore en cours au moment de la correction.
- Le test remplace désormais l'accès typé cli_main.sys.platform par un monkeypatch direct de sys.platform. Aucun code produit n'est changé par ce correctif de test.
- La validation mypy, pytest, Windows et CI complète reste en attente sur le nouveau SHA.

## AUD-02 lot 2 — correction de portabilité du test Windows

- CI run 51450206029 sur le HEAD précédent : Ubuntu success, PostgreSQL success, diagnostic Linux parent-death success. Windows : 62 passed, 4 skipped, 1 failed.
- L'unique échec est un test de persistance qui comparait des chemins POSIX littéraux à des chemins normalisés par pathlib sous Windows. Les attentes comparent désormais les valeurs persistées aux conversions Path(...).absolute() de la plateforme courante.
- Aucune modification du runtime n'est associée à ce correctif; la nouvelle matrice CI reste requise.

## AUD-02 lot 2 — validation CI multiplateforme (23 décembre 2026)

- HEAD de code validé : 48da7e5e46f5b895e9c58f2e4dc14d4285ef2b05; CI run **51450658763 : success 4/4**.
- Ubuntu : tests généraux **65 passed / 2 skipped**; tests T-008 S2 **541 passed / 4 skipped**.
- Windows : tests généraux **63 passed / 4 skipped**; tests T-008 S2 **451 passed / 94 skipped** (scénarios POSIX/systemd ignorés sur Windows).
- Ruff format, Ruff check, mypy et contrats d'architecture : réussis sur Ubuntu et Windows. PostgreSQL integration : réussite. Diagnostic Linux parent-death : réussite.
- Les corrections de tests portables sont closes : assertion de chemin adaptée à Path.absolute() et monkeypatch sys.platform typé. Aucun changement de logique runtime Windows/Popen/Job Object.
- **Statut : AUD-02 lot 2 validé par CI; validation WSL2 avec systemd réel encore requise.** Exécuter la CLI réelle start/status/stop et confirmer l'état durable après reconnexion avant de clôturer le lot.
- AUD-02 global reste P1/ouvert : contrat d'intégration API vers file de travaux toujours non défini/implémenté. Aucune acceptation de production.
- PR #12 demeure ouverte, draft et non fusionnée; main inchangée.

## AUD-02 lot 2 — corrections de cohérence d'identité et prévalidation (23 décembre 2026)

- Revue du HEAD code 48da7e5e46f5b895e9c58f2e4dc14d4285ef2b05 : les commandes de reconnexion authentifiaient systemd et le ping RPC mais ne comparaient pas l'identité courante MainPID/ControlGroup à celle persistée. Un changement de processus sous le même generation_id pouvait être réécrit dans le store.
- Le démarrage exigeait XDG_RUNTIME_DIR avant de consulter le store; une nouvelle invocation CLI ne pouvait donc pas se reconnecter à un daemon dont le runtime path était déjà persisté si le shell ne réexportait pas cette variable.
- La phase starting était réservée avant la validation des options/runtime et la création des chemins database/workdir; une erreur locale précoce pouvait laisser un enregistrement bloquant sans lancement systemd.
- Correctifs préparés sur le HEAD documentaire 4f37cf9ffb67dbd49717a8d46408126a8b501cce : garde stricte PID/ControlGroup dans start/status/stop; invariants du store (identité atomique et obligatoire en running); reconnexion start à partir du runtime_dir persisté; prévalidation et création des dossiers avant reserve_start.
- Tests ajoutés pour l'identité persistée altérée, les préconditions sans réservation et la reconnexion sans XDG_RUNTIME_DIR dans le shell. Validation WSL2 et CI du nouveau SHA encore requises.
- AUD-02 lot 2 ne sera pas clos sur la seule CI; preuve WSL2 systemd réelle requise. AUD-02 global reste P1/ouvert tant que le contrat API vers file n'est pas défini et implémenté.
- PR #12 reste ouverte, draft et non fusionnée; main inchangée; aucune acceptation de production.

## AUD-02 lot 2 — ajustement du diagnostic de cohérence du store

- La CI sur d65ac50b26eb19f054e0c0dc3bbc32b839a072b9 a confirmé Ruff format, Ruff check, mypy et les contrats d'architecture.
- Un test de corruption du store a échoué uniquement car le message d'erreur sur une phase running sans PID/ControlGroup ne contenait pas le terme attendu par l'assertion. Le diagnostic est désormais explicite : identité persistée manquante.
- La logique de validation du store n'est pas modifiée. Nouveau run CI complet requis après ce correctif.

## AUD-02 lot 2 — validation CI finale du durcissement (23 décembre 2026)

- HEAD code : 8772d48aad61cc7f9e4cf4a5b0660523710540e8; GitHub Actions run 51453400275 : **success 4/4**.
- Ubuntu : suite générale **68 passed / 2 skipped**; T-008 S2 **541 passed / 4 skipped**.
- Windows : suite générale **66 passed / 4 skipped**; T-008 S2 **451 passed / 94 skipped** (tests POSIX/systemd non applicables ignorés).
- Ruff format : 207 fichiers déjà formatés; Ruff check : succès; mypy : succès, 71 fichiers; import-linter : 4 contrats kept, 0 broken.
- PostgreSQL integration : succès. T-008 Linux parent-death diagnostic : succès.
- Les changements lot 2 ajoutent la comparaison de l'identité PID/ControlGroup persistée dans start/status/stop, les invariants de cohérence du GenerationStateStore, la prévalidation avant reserve_start et la reconnexion à partir du runtime_dir persisté sans dépendre du XDG_RUNTIME_DIR du shell courant.
- Les tests confirment le refus d'une identité différente sans écrasement du store, l'absence de réservation si la prévalidation échoue et la reconnexion par seconde invocation CLI.
- **Statut : lot 2 validé par CI multiplateforme. Validation WSL2/systemd réel encore requise** : démarrer, se reconnecter dans une nouvelle invocation, vérifier status, arrêter et confirmer l'état stopped avec cgroup vidé.
- AUD-02 global reste P1/ouvert jusqu'à preuve WSL2 et définition/implémentation du contrat API vers file de travaux. Aucun lancement implicite du daemon via sensoriq serve.
- PR #12 reste ouverte/draft/non fusionnée; main inchangée; aucune acceptation de production ADR-007/T-008.

## Validation WSL2 multi-worker — 24 décembre 2026

### Révision et correctif
- Branche : `fix/t008-adr007-controlled-integration`; PR #12 vers `spike/t-008-s2-v2-review`, toujours ouverte, en brouillon et non fusionnée.
- HEAD validé : `fa298c87e27a803978dcdac70d82837c8f1df027`.
- Commit code : `a829b3b148e37c1977a80a928784349abee36852` — `src/sensoriq/execution/systemd_lifecycle.py`.
- Commit test : `fa298c87e27a803978dcdac70d82837c8f1df027` — `benchmarks/s2_executions/tests/test_systemd_lifecycle.py`.
- Anomalie observée avant correction : après l'arrêt RPC d'un worker, systemd pouvait décharger l'unité transient avant que le répertoire cgroup disparaisse. Le thread de surveillance traitait alors `SystemdInvocationError: unit has been unloaded` comme une erreur fatale et la fermeture du daemon échouait.
- Correction : `SystemdServiceWorkerLifecycle._unit_is_confirmed_gone()` attend désormais, dans la limite de `command_timeout`, la disparition effective du cgroup avant de confirmer le déchargement. Si le cgroup persiste ou si le délai expire, la confirmation échoue toujours de manière fermée.
- Régression : `test_systemd_lifecycle_waits_for_cgroup_removal_after_unit_unload` couvre la disparition différée; `test_systemd_lifecycle_does_not_accept_unloaded_unit_while_cgroup_exists` conserve le refus lorsqu'un cgroup est encore présent.

### Validation locale WSL2
- Synchronisation vérifiée sur le SHA `fa298c87e27a803978dcdac70d82837c8f1df027`; dépôt propre avant reset.
- Ruff format : 2 fichiers déjà formatés.
- Ruff check : succès.
- Tests ciblés lifecycle + helpers du probe : **58 passed**.
- Suite complète `benchmarks/s2_executions/tests` : **556 passed, 4 skipped** (quatre tests confinement suspendus explicitement pour Windows).
- Vérification préalable : aucune unité `sensoriq-supervisor-*.service` ou `sensoriq-worker-*.service` encore chargée.
- Probe `benchmarks.s2_executions.systemd_supervisor_multi_worker_runtime_probe` : **`result=success`**, environnement WSL2, gestionnaire systemd utilisateur, **`cleanup_errors=[]`**.
- Arrêt individuel : deux workers présents dans une génération; après RPC `kill_worker`, premier PID disparu, unité inactive/dead, cgroup à **0 processus**; le second worker est resté `active/running`; le statut RPC a confirmé `worker_count=2` et `alive_worker_count=1`.
- Arrêt du daemon : daemon disparu; unité du second worker inactive/dead; second PID disparu; cgroup du worker survivant à **0 processus**. Le rapport indique `surviving_worker_gone=true` et `surviving_worker_cgroup_processes=0`.
- Le répertoire temporaire du probe a été supprimé après succès; aucune erreur de nettoyage n'a été rapportée.

### CI GitHub Actions
- Run **#1498**, ID `51537919485`, associé au HEAD `fa298c87e27a803978dcdac70d82837c8f1df027` : **success 4/4**.
- Jobs réussis : `check (ubuntu-latest)`, `check (windows-latest)`, `PostgreSQL integration`, `T-008 Linux parent-death diagnostic`.
- Sur Ubuntu et Windows, les étapes Format, Analyse statique, Types, Contrats d'architecture, Tests généraux et Tests du prototype T-008 S2 sont toutes terminées avec succès; PostgreSQL et diagnostic Linux également.
- Trace CI : https://github.com/Izahba80/SENSORIQ/actions/runs/51537919485.

### Décision de statut et limites
- **C9/C10 : preuve runtime réussie pour le scénario multi-worker testé** (arrêt individuel, survie du second worker, fermeture du daemon et vidange des deux cgroups). Cette preuve ne clôt pas automatiquement toutes les dimensions de C9/C10 : descendants détachés, concurrence répétée, générations successives et isolation inter-générations restent à couvrir dans la matrice.
- **AUD-05 : partiel / ouvert**. La preuve de nettoyage du daemon et du worker survivant progresse, mais la récupération après crash du daemon, la perte du processus launcher/client et les cas de fin de session/user-manager ne sont pas tous démontrés.
- **AUD-02 : ouvert**. Les contrats CLI/API/file, la persistance et la récupération durable du daemon ainsi que l'inspection du wheel installé restent à traiter.
- Cette validation est limitée au prototype/spike T-008 S2 et à l'environnement WSL2 observé. Elle ne vaut ni acceptation globale d'ADR-007, ni autorisation de production.
- PR #12 demeure ouverte, en brouillon et non fusionnée; aucune modification de `main` ni fusion n'est effectuée.

## C9/C10 — créations RPC simultanées (24 décembre 2026)

### Implémentation de la sonde intégrée
- HEAD code de référence : `8f457ecfd891e8b3a4b20a089bb7b701456864e4`; branche `fix/t008-adr007-controlled-integration`; PR #12 vers `spike/t-008-s2-v2-review`, ouverte/en brouillon/non fusionnée.
- Commits du lot : `b8ec597afc6e90b755c1be26fe712117fcfb90ca`, `94f707fb9ad1e0f7f9efb99e9b70bbc7dce586e8`, `955bd8de1e45b4d0fcc3d2792939496266bbdfd1`, `6e98de6f5f2d6b973abb821b972b0d6729aff7da`, `18195ddebd5a3d0d476b62f0e27ac969d6c22d5c`, `58590b18f21eee39f4fd9a482395d5e00f3c8c2e`, `1ebdbf54c93926735bc3070b1498c228ad100045`, `8f457ecfd891e8b3a4b20a089bb7b701456864e4`.
- Fichiers : `benchmarks/s2_executions/systemd_supervisor_multi_worker_probe_utils.py`, `benchmarks/s2_executions/systemd_supervisor_multi_worker_runtime_probe.py`, `benchmarks/s2_executions/tests/test_systemd_supervisor_multi_worker_runtime_probe.py`.
- La sonde démarre deux clients RPC indépendants, chacun authentifié par `SystemdSupervisorLauncher.connect()`; une barrière synchronise les deux appels `spawn_worker` vers la même génération. Elle vérifie l'unicité UUID/PID/unité/cgroup et confirme trois workers au total (le worker initial et les deux créés concurremment).
- Le worker initial est ensuite arrêté via RPC; les deux workers créés concurremment doivent rester vivants. L'arrêt normal du daemon doit ensuite faire disparaître les deux processus et vider leurs cgroups.
- Chaque unité/cgroup worker est ajouté au registre de nettoyage dès réception et validation de son identité RPC, afin qu'un échec ultérieur de vérification puisse encore déclencher un nettoyage ciblé.
- Le protocole RPC et le code de production ne sont pas élargis : aucun paramètre test-only de création d'enfant n'est exposé.

### Tests et CI
- Tests ajoutés au helper : clients distincts, barrière de démarrage commune, identités/cgroups distincts, enregistrement de nettoyage et refus de libellés dupliqués.
- GitHub Actions run #1504, ID `51539822922`, sur le SHA code `8f457ecfd891e8b3a4b20a089bb7b701456864e4` : **success 4/4** — Ubuntu, Windows, PostgreSQL integration, diagnostic Linux parent-death.
- Ubuntu : Format, Ruff check, mypy, import-linter, tests généraux et T-008 S2 tous réussis; T-008 S2 : **558 passed, 4 skipped**.
- Windows : mêmes contrôles tous réussis; T-008 S2 : **468 passed, 94 skipped** (tests dépendant de primitives Linux/POSIX/systemd ignorés sur Windows).
- Trace CI : https://github.com/Izahba80/SENSORIQ/actions/runs/51539822922.

### Statut
- **Implémentation et CI : validées.**
- **Preuve runtime WSL2 : en attente.** Aucun résultat de création simultanée sur systemd réel n'est revendiqué à ce stade.
- C9/C10 restent ouverts jusqu'à la preuve WSL2; même après succès, cette sonde ne couvrira pas à elle seule les descendants détachés du vrai `worker.py`, l'arrêt du user-manager/session, les générations simultanées ou les scénarios de crash/récupération client/daemon.
- AUD-05 reste partiel/ouvert; AUD-02 reste ouvert. La validation demeure limitée au prototype/spike, sans acceptation production d'ADR-007/T-008.
- PR #12 reste ouverte/en brouillon/non fusionnée; aucun changement de `main`.


### Preuve runtime WSL2 — créations RPC simultanées (24 décembre 2026)

- Révision testée localement : HEAD documentaire synchronisé sur `8ed5b39fb0a519eea67fda9d3fc82ce09ca4ece9`; code concurrent de référence `8f457ecfd891e8b3a4b20a089bb7b701456864e4`.
- Ruff format : 3 fichiers déjà formatés; Ruff check : succès.
- Tests ciblés de la sonde : **15 passed**.
- Suite complète `benchmarks/s2_executions/tests` : **558 passed, 4 skipped** (quatre tests de confinement suspendus explicitement sur cette plateforme).
- Vérification préalable : aucune unité Supervisor/worker SensorIQ encore chargée.
- Probe `benchmarks.s2_executions.systemd_supervisor_multi_worker_runtime_probe` : **`result=success`**, environnement **WSL2**, manager systemd utilisateur, **`cleanup_errors=[]`**.
- Deux clients RPC indépendants ont commencé leurs demandes à **0,0002 s** d'écart; le daemon a rapporté trois workers vivants au total (worker initial + deux workers concurrents) et `all_worker_identities_distinct=true`.
- Après l'arrêt RPC du worker initial : `alive_worker_count=2`; les deux workers concurrents sont restés `active/running`, chacun avec un PID, une unité et un cgroup distincts.
- Après l'arrêt normal du daemon : `all_concurrent_workers_gone=true`, `all_concurrent_worker_cgroups_empty=true`; chaque worker concurrent est `inactive/dead`, PID nul et cgroup à **0 processus**. Le daemon a également disparu.
- CI du code concurrent : run #1504 / ID `51539822922`, SHA `8f457ecfd891e8b3a4b20a089bb7b701456864e4`, **success 4/4** (Ubuntu, Windows, PostgreSQL, diagnostic Linux).
- **Décision :** preuve WSL2 acquise pour deux créations RPC simultanées dans une génération, arrêt indépendant du worker initial et nettoyage des deux workers concurrents lors de l'arrêt du daemon. Cette preuve ne couvre pas à elle seule les descendants détachés du vrai `worker.py`, les générations simultanées/successives, les crashs daemon/client ni la fin de session/user-manager.
- C9/C10 progressent mais restent ouverts pour les dimensions non couvertes. AUD-05 reste partiel/ouvert; AUD-02 reste ouvert.
- Validation limitée au prototype/spike T-008 S2; aucune acceptation production d'ADR-007/T-008. PR #12 reste ouverte/en brouillon/non fusionnée; aucun changement de `main`.


## C9/C10 — isolation entre deux générations systemd simultanées (24 décembre 2026)

### Sonde, tests et CI
- Branche : `fix/t008-adr007-controlled-integration`; PR #12 vers `spike/t-008-s2-v2-review`.
- Révision du code testée localement : `404b3216e7cf8bf5793b343be4b812c4855029fd`.
- Fichiers ajoutés : `benchmarks/s2_executions/systemd_supervisor_multi_generation_runtime_probe.py` et `benchmarks/s2_executions/tests/test_systemd_supervisor_multi_generation_runtime_probe.py`.
- Le scénario démarre deux générations Supervisor indépendantes, chacune avec un worker systemd, puis contrôle l'unicité des IDs de génération, UUID workers, PID, unités et cgroups. Il arrête la première génération et vérifie que la seconde reste active, joignable par RPC et que son worker reste vivant; il arrête ensuite la seconde.
- Ruff format : **2 fichiers déjà formatés**; Ruff check : **succès**.
- Tests ciblés : **12 passed**; suite complète `benchmarks/s2_executions/tests` : **570 passed, 4 skipped** (quatre tests de confinement suspendus explicitement).
- GitHub Actions run #1509, ID `51545552865`, sur le SHA final `404b3216e7cf8bf5793b343be4b812c4855029fd` : **success 4/4**. Ubuntu : 68 tests généraux réussis / 2 ignorés et T-008 S2 **570 passed / 4 skipped**; Windows : 66 tests généraux réussis / 4 ignorés et T-008 S2 **480 passed / 94 skipped**; PostgreSQL : 11 passed / 1 skipped; diagnostic Linux parent-death réussi. Format, Ruff, mypy et contrats d'architecture réussis sur les deux plateformes.
- Trace CI : https://github.com/Izahba80/SENSORIQ/actions/runs/51545552865.

### Preuve runtime WSL2 — résultat du 24 décembre 2026
- Dépôt synchronisé et vérifié sur le SHA `404b3216e7cf8bf5793b343be4b812c4855029fd`; précontrôle : aucune unité SensorIQ supervisor/worker encore chargée.
- Probe `benchmarks.s2_executions.systemd_supervisor_multi_generation_runtime_probe` : **`result=success`**, environnement **WSL2**, systemd user manager, **`cleanup_errors=[]`**.
- Deux générations réellement simultanées ont été observées. IDs : `d3ef2e0a51c848ea9a906c90af1df087` et `75cc290334ea4aab9bb4c78d800bda92`.
- Les deux daemons ont chacun été confirmés `active/running`, joignables par `ping` et `status`; chaque génération avait exactement un worker vivant (`worker_count=1`, `alive_worker_count=1`, `monitor_failed=false`).
- Le rapport confirme `generation_ids_distinct`, `supervisor_units_distinct`, `supervisor_pids_distinct`, `supervisor_cgroups_distinct`, `worker_uuids_distinct`, `worker_units_distinct`, `worker_pids_distinct`, `worker_cgroups_distinct` et l'unicité croisée des unités/PID/cgroups daemon-worker.
- Après arrêt de la génération A (`d3ef...`) : daemon et worker A disparus, unités `inactive/dead`, cgroup daemon à **0 processus**, cgroup worker à **0 processus**.
- La génération B (`75cc...`) est restée active : daemon `active/running`, ping/status RPC conformes, worker `active/running`, PID inchangé et cgroup à **1 processus**.
- Après arrêt de B : daemon et worker B disparus, unités `inactive/dead`, cgroups daemon et worker à **0 processus**.
- **Décision : preuve runtime acquise pour l'isolation de deux générations simultanées avec arrêt normal et nettoyage séquentiel.** Cette sonde ne couvre pas les générations successives après redémarrage du manager, les crashs daemon/client, la fin de session/user-manager ni les descendants détachés du vrai `worker.py`.
- C9/C10 progressent; garder ouverts les scénarios non couverts. AUD-05 reste partiel/ouvert; AUD-02 reste ouvert. La validation reste limitée au prototype/spike T-008 S2 et n'emporte aucune acceptation de production ADR-007/T-008.
- PR #12 reste ouverte, en brouillon et non fusionnée; `main` inchangée.


## C9/C10 — descendant worker dans une session POSIX distincte (24 décembre 2026)

### Implémentation de la sonde et CI
- Branche : `fix/t008-adr007-controlled-integration`; PR #12 vers `spike/t-008-s2-v2-review`.
- Commits du lot : `8872564b3eaef721056060f523695c24e4fe8ecb` (tâche synthétique, sonde runtime et tests); `4b66b81a5bacba6b7af61ee7d22da74f03443c0a` (tri initial des imports); `f2952f12747b6bc3721b6be826810b774c10ab5f` (séparation des groupes d'imports).
- Fichiers : `src/sensoriq/execution/tasks.py`, `benchmarks/s2_executions/systemd_supervisor_worker_descendant_runtime_probe.py`, `benchmarks/s2_executions/tests/test_systemd_supervisor_worker_descendant_runtime_probe.py`.
- La tâche synthétique existante `ignore_cancel` accepte désormais `detach_child=true` uniquement avec `spawn_child=true` et sur POSIX; elle lance le fils avec `start_new_session=True`. Le comportement existant est inchangé par défaut. Aucun paramètre de lancement ni opération RPC n'a été ajouté.
- La sonde démarre le daemon et le worker via le vrai chemin Supervisor/RPC, met en file la tâche `ignore_cancel`, puis vérifie que le descendant est leader de sa propre session POSIX tout en partageant exactement le ControlGroup systemd du worker.
- Le test runtime arrête le worker par `kill_worker` et exige la disparition du PID worker et du PID descendant, un état terminal pour l'unité worker et un cgroup à **0 processus**. Il vérifie aussi que le daemon reste joignable après l'arrêt du worker, puis ferme normalement le daemon.
- Tests unitaires : validation de la session distincte, du cgroup partagé et des configurations invalides; le test réel de création POSIX est ignoré sur Windows.
- GitHub Actions run #1513, ID `51548355526`, sur le HEAD `f2952f12747b6bc3721b6be826810b774c10ab5f` : **success 4/4** — Ubuntu, Windows, PostgreSQL et diagnostic Linux.
- Ubuntu : tests généraux **68 passed / 2 skipped**; T-008 S2 **579 passed / 4 skipped**.
- Windows : tests généraux **66 passed / 4 skipped**; T-008 S2 **488 passed / 95 skipped** (le test de création en session POSIX est ignoré sur Windows).
- PostgreSQL : **11 passed / 1 skipped / 3 deselected**. Format, Ruff, types et contrats d'architecture réussis sur Ubuntu et Windows.
- Trace CI : https://github.com/Izahba80/SENSORIQ/actions/runs/51548355526.

### Statut de preuve runtime
- **Implémentation et CI : validées.**
- **Preuve runtime WSL2 : en attente.** Le scénario doit encore démontrer sous systemd réel que le descendant, désormais leader d'une session séparée, reste dans le cgroup worker avant arrêt, puis disparaît avec le worker après `kill_worker`; le cgroup worker doit être vide et le daemon doit rester joignable.
- C9/C10 restent ouverts jusqu'à cette preuve runtime et aux autres dimensions non couvertes (descendants multiples/arbres plus profonds, descendants qui changent de cgroup, fin de session/user-manager et répétitions).
- AUD-05 reste partiel/ouvert; AUD-02 reste ouvert. Cette validation reste limitée au prototype/spike T-008 S2 et ne vaut pas acceptation de production ADR-007/T-008.
- PR #12 demeure ouverte/en brouillon/non fusionnée; `main` inchangée.


## C9/C10 — descendant worker détaché dans une session POSIX distincte : preuve runtime WSL2 (24 décembre 2026)

### Révisions et validation locale
- Branche PR : `fix/t008-adr007-controlled-integration`; PR #12 vers `spike/t-008-s2-v2-review`, ouverte, en brouillon et non fusionnée.
- HEAD documentaire synchronisé et testé : `20b2fb152f88f53a25139f8ea051cc11c31189f6`; code de la sonde : `f2952f12747b6bc3721b6be826810b774c10ab5f`.
- Dépôt propre avant synchronisation; aucune unité `sensoriq-supervisor-*.service` ou `sensoriq-worker-*.service` n'était chargée avant l'exécution.
- Ruff format : **3 fichiers déjà formatés**; Ruff check : **succès**.
- Tests ciblés `test_systemd_supervisor_worker_descendant_runtime_probe.py` : **9 passed**.
- Suite complète `benchmarks/s2_executions/tests` : **579 passed, 4 skipped**. Les quatre tests ignorés sont explicitement suspendus pour Windows dans `test_confinement.py`.

### Preuve runtime réelle — WSL2 / systemd user manager
- Probe exécuté : `uv run python -m benchmarks.s2_executions.systemd_supervisor_worker_descendant_runtime_probe`.
- Résultat global : **`result=success`**, environnement **WSL2**, gestionnaire **user**, **`cleanup_errors=[]`**.
- Génération : `1a2780402c6a460b84eb1e173e7ff8e6`; worker UUID : `c1cd46fbfccf4bc4abce2384a5e90d52`.
- Worker PID : **2301**, session ID : **2301**. Descendant PID : **2313**, session ID : **2313**; `child_is_session_leader=true`. Le descendant est donc devenu leader de sa propre session POSIX, distincte de celle du worker.
- Avant l'arrêt, le descendant et le worker partagent exactement le même ControlGroup systemd worker; le cgroup contient **2 processus**. Cela établit que le changement de session POSIX n'a pas fait sortir le descendant de l'unité/cgroup du worker.
- Arrêt via RPC `kill_worker` : `killed=true`, `worker_gone=true`, `detached_descendant_gone=true`; l'unité worker devient `inactive/dead`, MainPID nul et cgroup worker à **0 processus**.
- Après l'arrêt du worker, le daemon reste joignable : RPC ping `ok=true`; status `monitor_failed=false`, `shutdown_requested=false`, `alive_worker_count=0`. Le compteur `worker_count=1` conserve l'entrée du worker arrêté dans l'état du superviseur, sans worker vivant.
- Arrêt final du daemon : `daemon_gone=true`; unité finale `inactive/dead`, MainPID nul, cgroup daemon à **0 processus**.
- Aucun résidu systemd ni erreur de nettoyage n'a été signalé.

### CI
- CI #1513, run ID `51548355526`, sur le code `f2952f12747b6bc3721b6be826810b774c10ab5f` : **success 4/4** (Ubuntu, Windows, PostgreSQL, diagnostic Linux parent-death). Ubuntu T-008 S2 : **579 passed / 4 skipped**; Windows T-008 S2 : **488 passed / 95 skipped**.
- CI #1514, run ID `51548740880`, associée au HEAD documentaire `20b2fb152f88f53a25139f8ea051cc11c31189f6` : **success**.
- Traces : https://github.com/Izahba80/SENSORIQ/actions/runs/51548355526 et https://github.com/Izahba80/SENSORIQ/actions/runs/51548740880.

### Décision et portée
- **Preuve runtime acquise pour ce scénario précis :** un descendant du vrai worker, devenu leader d'une session POSIX séparée mais resté dans le ControlGroup systemd du worker, est supprimé avec le worker par l'arrêt de son unité; le cgroup est vide et le daemon reste opérationnel jusqu'à son arrêt normal.
- C9/C10 progressent, mais restent **ouverts** pour les dimensions non démontrées : arbres de descendants plus profonds ou multiples, déplacement d'un descendant vers un autre cgroup, crash du superviseur/daemon ou du client launcher, générations successives après redémarrage du manager, fin de session/user-manager et répétitions/stress.
- AUD-05 reste **partiel / ouvert**; AUD-02 reste **ouvert**. Cette preuve ne vaut pas validation globale de ces constats.
- Validation limitée au prototype/spike T-008 S2 et à l'environnement WSL2 observé; **aucune acceptation de production d'ADR-007/T-008**.
- PR #12 demeure ouverte, en brouillon et non fusionnée; `main` reste inchangée.


## C9/C10 — arbre de descendants détachés sur deux niveaux : preuve runtime WSL2 (24 décembre 2026)

### Implémentation, révisions et CI
- Branche : `fix/t008-adr007-controlled-integration`; PR #12 vers `spike/t-008-s2-v2-review`, ouverte, en brouillon et non fusionnée.
- HEAD code validé : `04b950d35547930924960ccd84c187fe47de4706`.
- Commits du lot : `7732939ba19ffa4c34932be17ed01d0a7e9eeb3e` (extension de la tâche synthétique), `6e9ac5ef90693af53da10973566553d34d00335f` (sonde process-tree), `46e3bcfa2ac290e754171d635ca36dc9ff6266a5` (tests du validateur et du lancement), `15a5eaca193db98fc9a66889c40f8221b7170fc7` (assertion du parseur PPID), `1d512644a839ed0bc9bbe1226a6624bb62a0bbfb` (format Ruff de la sonde), `04b950d35547930924960ccd84c187fe47de4706` (Ruff tasks.py).
- Fichiers : `src/sensoriq/execution/tasks.py`, `benchmarks/s2_executions/systemd_supervisor_worker_descendant_runtime_probe.py`, `benchmarks/s2_executions/tests/test_systemd_supervisor_worker_descendant_runtime_probe.py`.
- La tâche synthétique `ignore_cancel` peut, uniquement avec `spawn_child=true` et `detach_child=true`, créer deux branches dans des sessions POSIX distinctes; chaque branche crée ensuite une feuille dans une autre session POSIX. L'option est désactivée par défaut et ne modifie ni le contrat RPC ni le backend.
- La sonde valide les PID/PPID réels depuis `/proc`, l'ordre parent/enfant, l'unicité des PID, le fait que chaque descendant est leader de sa propre session et l'appartenance de tous les processus au ControlGroup worker.
- CI #1522, run ID `51550744085`, sur le HEAD `04b950d35547930924960ccd84c187fe47de4706` : **success 4/4** (Ubuntu, Windows, PostgreSQL, diagnostic Linux parent-death).
- Ubuntu : T-008 S2 **587 passed / 4 skipped**. Windows : T-008 S2 **495 passed / 96 skipped**. PostgreSQL : **11 passed / 1 skipped / 3 deselected**. Format, Ruff, types et contrats d'architecture réussis sur Ubuntu et Windows.
- Les exécutions CI intermédiaires #1520 (`51550413377`) et #1521 (`51550591869`) ont révélé respectivement un écart Ruff format puis trois écarts Ruff check. Ces points ont été corrigés avant le HEAD validé; elles ne sont pas comptées comme validation.
- Trace CI finale : https://github.com/Izahba80/SENSORIQ/actions/runs/51550744085.

### Validation locale et preuve runtime WSL2 — 24 décembre 2026
- Dépôt synchronisé sur le SHA exact `04b950d35547930924960ccd84c187fe47de4706`; dépôt propre avant synchronisation.
- Ruff format : **3 fichiers déjà formatés**; Ruff check : **All checks passed**.
- Tests ciblés `test_systemd_supervisor_worker_descendant_runtime_probe.py` : **17 passed**.
- Suite `benchmarks/s2_executions/tests` : **587 passed, 4 skipped** (tests confinement explicitement suspendus sur cette plateforme).
- Précontrôle systemd : aucune unité `sensoriq-supervisor-*.service` ou `sensoriq-worker-*.service` résiduelle.
- Probe `benchmarks.s2_executions.systemd_supervisor_worker_descendant_runtime_probe` : **`result=success`**, environnement **WSL2**, systemd user manager, **`cleanup_errors=[]`**.
- Génération : `3b27dec9f82f40748a5ed5af77d194ea`; PID superviseur **2703**; worker UUID `e7288e0ac1224bcaada440af4a1ef730`; PID worker **2713**, session ID **2713**.
- Arbre observé : branche **2724** (PPID 2713, session ID 2724), feuille **2726** (PPID 2724, session ID 2726), branche **2725** (PPID 2713, session ID 2725), feuille **2727** (PPID 2725, session ID 2727). Les quatre descendants sont chacun leaders d'une session POSIX distincte.
- Tous les quatre descendants et le worker partagent exactement le ControlGroup systemd worker. Le cgroup contient **5 processus avant arrêt**; la sonde a contrôlé les liens parent/enfant via `/proc`, en plus des PID publiés par la tâche.
- Après RPC `kill_worker` : worker disparu; les quatre descendants sont tous confirmés disparus (`all_detached_descendants_gone=true)); unité worker `inactive/dead`, MainPID nul; cgroup worker à **0 processus**.
- Le daemon demeure joignable après l'arrêt du worker : ping `ok=true`; status `monitor_failed=false`, `alive_worker_count=0`, `shutdown_requested=false`.
- Arrêt final : `daemon_gone=true`; unité daemon `inactive/dead`, MainPID nul; cgroup daemon à **0 processus**. Aucun résidu ni erreur de nettoyage n'a été signalé.

### Décision et limites
- **Preuve runtime acquise pour un arbre de deux niveaux de descendants détachés :** deux enfants directs du worker, chacun ayant un enfant, tous dans des sessions POSIX distinctes mais dans le même ControlGroup systemd. L'arrêt de l'unité worker supprime les cinq processus et vide le cgroup; le daemon reste opérationnel jusqu'à son arrêt normal.
- C9/C10 restent **ouverts** pour les dimensions non démontrées : arbres plus profonds ou de taille variable, descendant migrant vers un autre cgroup, processus qui s'échappe réellement de l'unité, crash du daemon/superviseur ou du client launcher, générations successives après redémarrage du manager, fermeture de session/user-manager et stress/répétitions.
- AUD-05 reste **partiel / ouvert**; AUD-02 reste **ouvert**. La preuve est limitée au prototype/spike T-008 S2 et à WSL2; **aucune acceptation de production d'ADR-007/T-008**.
- PR #12 reste ouverte, en brouillon et non fusionnée; `main` reste inchangée.
