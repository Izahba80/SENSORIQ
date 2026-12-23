# Note de passation — T-008 S2

## État courant — PR #12 / T-008 (actualisé au 23 décembre 2026)

- **Branche / PR :** fix/t008-adr007-controlled-integration, PR #12 vers spike/t-008-s2-v2-review, ouverte, en brouillon et non fusionnée.
- **HEAD de code avant cette mise à jour documentaire :** af6596800c0b41b07e8bee7466d9c85ddb56cd8a; CI run 51433263894, **success 4/4** (Ubuntu, Windows, PostgreSQL integration, Linux parent-death diagnostic).
- **AUD-02 — lot 1 :** runtime déplacé dans src/sensoriq/execution/; 28 alias de compatibilité restent sous benchmarks/s2_executions/; probes/scénarios/rapports restent dans benchmarks. psutil est désormais une dépendance runtime.
- **Validation d’extraction :** CI 51431508508 success 4/4 sur le runtime typé; ajustements package-root/benchmark et test de packaging validés sur HEAD 6c716322, CI 51432592900 success 4/4.
- **Revalidation WSL2 sur af659680 :** Ruff format (205 fichiers), Ruff check et mypy (69 fichiers) réussis; tests ciblés 539 passés / 4 ignorés / 2 échoués à cause de littéraux SQL SQLite `10_000`/`6_000` dans un fixture. Correctif de portabilité limité au fixture inclus dans le présent lot; rerun local et CI sur le nouveau SHA requis.
- **AUD-02 reste ouvert (P1).** La commande CLI start/status/stop, la persistance/reconnexion de génération, l’adoption/récupération du daemon et le contrat API/file de travaux restent à faire. L’inspection réelle du wheel construit reste également à exécuter dans WSL2.
- **AUD-03 : clôturé avec portée limitée.** MemoryMax/OOM WSL2 sur 7c2185a; watchdog applicatif cgroup/RSS testé sur 37db693; aucun delta positif de memory.events n’est revendiqué.
- **AUD-08 : clôturé avec portée limitée.** Trois probes runtime WSL2 readiness/controller/SIGKILL sur 025cb7e.
- **AUD-04 : clôturé avec portée limitée** au prototype et à un worker par génération. **AUD-05 : partiel/ouvert** — politique de perte du client launcher et récupération d’une génération abandonnée à définir. **AUD-06 : clôturé** au niveau de la séparation des backends dans le prototype.
- **AUD-07 : corrigé avec portée limitée** — budgets RPC individuels/séquentiels validés; concurrence multi-clients reste ouverte. **C9/C10 : partiellement démontrés, non clôturés** — restent multi-workers via RPC réel, concurrence, descendants du vrai worker, générations simultanées et arrêt user-manager/session.
- **T-008/ADR-007 demeure un prototype opt-in, non accepté en production.** Popen reste le défaut et Windows Job Object est préservé.
- **main :** 339f0598287432ad65ba05babea389a684a764b3, inchangée. Aucun merge.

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


## Mise à jour de passation — 14 décembre 2026

Cette section fait foi par rapport aux consignes de validation immédiate plus anciennes qui figurent plus haut dans cette note.

### Référence et résultats confirmés
- HEAD de référence avant la présente mise à jour documentaire : `a0ebf16ae1d21b0b355af24256a4196eb194978c`.
- Dernier commit de correction du code READINESS-06B : `091c7f5fb01e8b55c1847bf15cb84a28be0b7d6e`. Le commit `a0ebf16` a ensuite actualisé la passation.
- CI #540 / run ID `49406963034` : **success, 4/4 jobs**, sur le commit `a0ebf16`. Jobs : Windows, Ubuntu, PostgreSQL integration et Linux parent-death diagnostic. https://github.com/Izahba80/SENSORIQ/actions/runs/49406963034
- Ubuntu WSL2 : **40 tests readiness ciblés réussis**; Ruff format/check réussis. Mypy (39 fichiers) et lint-imports (4 contrats, 0 cassé) avaient aussi été validés dans les contrôles locaux précédents.
- Windows : **20 tests réussis, 20 ignorés comme prévu** pour les cas nécessitant les primitives socket Unix; Ruff format/check, mypy (39 fichiers) et lint-imports (4 contrats, 0 cassé) réussis.

### Statut exact de READINESS-06B
Le contrôle des credentials du pair via SO_PEERCRED et la vérification du PID déclaré sont implémentés et leurs tests ciblés passent sur les plateformes applicables. Cela valide le composant isolé, **pas son intégration au cycle de vie de l'exécution**. Il n'existe toujours pas de preuve que `Supervisor.spawn()` utilise le transport, le bootstrap systemd et la vérification du cgroup ensemble.

SO_PEERCRED authentifie l'identité noyau du pair; il ne prouve pas son appartenance au cgroup attendu. Cette dernière vérification doit rester explicite. Le GID est collecté mais aucune politique de comparaison n'est définie.

### Travail restant — ordre impératif
1. Faire une cartographie en lecture seule des responsabilités, PID et transitions entre `Supervisor.spawn()`, `WorkerHandle`, `worker.py`, `systemd_scope_bootstrap.py`, `confine.py` et le stockage des résultats.
2. Résoudre AUD-01 (identité launcher/worker) avant de décider comment raccorder le protocole readiness.
3. Définir le propriétaire du scope et démontrer les gates C9/C10 avec systemd réel : mort du superviseur, mort du launcher, disparition du scope et de tous les descendants.
4. Examiner AUD-03 : mesurer la mémoire au niveau cgroup avec `memory.current` et appliquer la limite validée `memory.max`.
5. Traiter AUD-04 et AUD-06 avec des tests de cycle de vie réels; conserver la protection Windows Job Object.
6. Après chaque correction : tests ciblés, contrôles statiques, tests Windows/Ubuntu, puis CI complète sur le dernier commit.

### Décision de fusion
AUD-01 à AUD-06 restent **ouverts** et C9/C10 restent **bloquants**. La CI #540 verte ne lève aucun de ces risques. Ne pas fusionner vers `main` avant les preuves end-to-end, la revue finale des différences et l'accord explicite de l'utilisateur.


## Cartographie du cycle de lancement — 14 décembre 2026

Revue en lecture seule du code et des tests sur le HEAD précédent `5d5b45586f4e7589ff563f1e99f3449af8f613df` :

- Le chemin courant de `Supervisor.spawn()` lance directement `python -m benchmarks.s2_executions.worker`. Le `Popen` est stocké dans `WorkerHandle`; liveness, wait, kill et mesure RSS utilisent son PID.
- Sous POSIX, `_posix.spawn()` crée une nouvelle session. Le worker installe PR_SET_PDEATHSIG avant le travail; son gestionnaire tue le groupe de processus. Un descendant qui crée sa propre session/groupe peut échapper à ce mécanisme.
- `systemd_scope_bootstrap.py` sait vérifier le scope et `memory.max`, puis faire `execvpe()` en conservant son PID. Il n'est actuellement pas appelé par `Supervisor.spawn()`.
- `confine.launch_confined()` attache et valide le PID initial renvoyé par `Popen`, puis le libère; ce contrat est à réexaminer si le processus initial devient un launcher.
- Le probe systemd possède sa propre chaîne supervisor → launcher → client systemd-run → worker + enfant détaché. Il n'est pas le chemin de production.
- Les tests `test_systemd_scope_bootstrap.py` sont explicitement isolés : aucun scope réel n'est créé; les appels systemd et fichiers cgroup sont simulés.
- Le watchdog courant utilise `tree_rss_mb(popen.pid)` (psutil). Le chemin de production observé ne lit pas `memory.current`.

### Décision de conception à prendre avant toute modification
Ne pas raccorder READINESS-06B avant d'avoir défini les identités et responsabilités distinctes : processus superviseur, processus launcher, PID du worker après bootstrap/exec, unité/scope systemd et conteneur de confinement. Il faut aussi définir qui demande l'arrêt du scope quand le superviseur ou le launcher disparaît et comment le superviseur retrouve le vrai worker pour liveness, statistiques, mémoire, arrêt et récupération des résultats.

Cette cartographie confirme les risques AUD-01 à AUD-06, mais ne les ferme pas. Elle ne démontre ni C9 ni C10. Aucune modification de code n'a été faite; préserver le chemin Windows Job Object pendant la conception.


## Passation — correction exacte de Ruff I001, 15 décembre 2026

Le diagnostic CI #550 a montré que Ruff 0.17.6 ne demandait pas de réordonner les imports : il demandait seulement de supprimer une deuxième ligne vide entre les imports et `MEMORY_LIMIT_BYTES`. Cette correction ciblée est poussée dans `4e9792a2b78fef99bdb05f0821d8d892b28fb25a`.

Validation en attente au moment de cette note :
- CI principale #551, run ID `49548332251`.
- Diagnostic Linux parent-death #111, run ID `49548332056`.

Ne pas considérer le correctif comme validé avant lecture des résultats Windows, Ubuntu et PostgreSQL. Après succès Ruff, vérifier que mypy, lint-imports et les deux suites pytest s'exécutent réellement et passent. Les constats AUD-01 à AUD-06 et les gates C9/C10 restent ouverts; aucun merge vers `main`.


## État de référence CI #554 — 15 décembre 2026

- Branche : `spike/t-008-s2-v2-review`.
- HEAD : `83a5d7969152875cfb41a98e3e48b4186fdecca2`.
- CI #554 / run ID `49548447237` : **success, 4/4 jobs** — Ubuntu, Windows, diagnostic Linux parent-death et intégration PostgreSQL.
- Ubuntu et Windows ont terminé avec succès Format, Ruff check, mypy, lint-imports, suite pytest et tests T-008 S2.
- PostgreSQL integration : succès.
- Détail : https://github.com/Izahba80/SENSORIQ/actions/runs/49548447237.

### Ce que cette CI ne prouve pas

Le diagnostic Linux de #554 lance `systemd_cgroup_probe.py` et le scénario `parent_death`; il ne lance ni `systemd_service_owner_probe.py` ni `systemd_scope_lifecycle_probe.py`. C9/C10 restent donc ouverts.

Le probe `systemd_service_owner_probe.py` doit être exécuté sur un hôte Linux disposant d'un gestionnaire systemd utilisateur fonctionnel. Il teste la mort forcée du MainPID/launcher et la suppression par systemd du worker et de son enfant détaché. Il ne valide pas encore la mort du superviseur de production ni l'intégration à `Supervisor.spawn()`.

### Étape suivante

1. Exécuter le probe de propriété du service systemd et conserver son rapport.
2. Construire un test indépendant de mort du superviseur, avec vérification de la disparition du launcher, du worker et de l'enfant détaché.
3. Définir les responsabilités et identifiants de chaque processus avant d'intégrer le bootstrap systemd au superviseur.
4. Ne pas fermer AUD-01 à AUD-06 ni fusionner vers `main` avant preuves end-to-end, tests Windows/Linux, CI verte sur le dernier commit et accord explicite.

## Diagnostic du probe systemd service-owner — 15 décembre 2026

- Exécution WSL2 sur HEAD `9a5c969` : les marqueurs du dossier de diagnostic confirment le démarrage du launcher, du worker et d'un enfant détaché (`start_new_session=True`). Le test de mort n'a pas été atteint.
- Le journal du service anciennement inspecté (`sensoriq-service-owner-3732.service`) révèle une erreur `IndexError: list index out of range` dans un autre launcher de diagnostic; ce service n'était pas celui de l'exécution courante (PID différents). Il ne permet pas de conclure sur le test courant.
- Test indépendant d'un service temporaire WSL2 : `KillMode=control-group`, `MemoryMax=67108864` et `ControlGroup` sont correctement appliqués.
- Cause du défaut dans le probe : l'utilisation de `systemctl show --value` supposait l'ordre des propriétés demandé. L'environnement retourne `MemoryMax` avant `KillMode`, inversant leur interprétation.
- Correctif poussé : commit `97225eaa1351be944e13ca83f61e840b064133dc`. Le probe lit désormais les propriétés nommées, les analyse par clé et conserve les valeurs dans le rapport en cas d'échec.
- Ce correctif n'est pas encore validé par exécution réelle ni par CI. Relancer le probe sur le nouveau HEAD et attendre une CI verte avant de tirer une conclusion.
- AUD-05 et C9/C10 restent ouverts; aucune preuve de mort du superviseur de production. Aucun merge vers `main`.


## Passation actualisée — service-owner validé et CI #560 verte — 15 décembre 2026

### Référence exacte
- Branche : `spike/t-008-s2-v2-review`.
- HEAD : `5f9d7f495b6d207e6b3761c62f1047e7a2d96b0c`.
- Probe WSL2 `benchmarks/s2_executions/systemd_service_owner_probe.py` : résultat utilisateur `status=AVAILABLE`.
- Le rapport confirme : service transient créé; MainPID égal au launcher; `KillMode=control-group` et `MemoryMax=67108864` vérifiés; SIGKILL du launcher; service arrêté; worker et enfant détaché placés dans le cgroup puis disparus.
- CI #560 / run ID `49553702789` : **success, 4/4 jobs** — Ubuntu, Windows, PostgreSQL integration, Linux parent-death diagnostic. Format, analyse statique, types, contrats d'architecture, tests et tests T-008 S2 réussis sur Ubuntu et Windows. https://github.com/Izahba80/SENSORIQ/actions/runs/49553702789.
- Diagnostic Linux #113 / run ID `49553702782` : succès. Attention : ce workflow ne lance pas le probe service-owner; il valide ses propres sondes systemd/cgroup et le scénario `parent_death`. https://github.com/Izahba80/SENSORIQ/actions/runs/49553702782.

### Interprétation technique
La preuve WSL2 établit qu'un service systemd utilisateur configuré avec `KillMode=control-group` élimine son worker et son enfant détaché quand son MainPID est tué par SIGKILL. C'est une preuve système réelle, distincte des tests simulés et du job de diagnostic CI.

Elle ne prouve pas encore que le superviseur de production de SensorIQ crée et possède ce service, ni que la mort indépendante du superviseur de production entraîne automatiquement le nettoyage du service. Le raccordement à `Supervisor.spawn()` reste absent.

### Travail restant — ordre conservé
1. Définir les identités et responsabilités du superviseur, launcher, worker et unité systemd.
2. Démontrer via le chemin de production la mort du superviseur et celle du launcher, avec disparition du service, worker et descendants.
3. Intégrer le bootstrap et la propriété systemd au cycle de vie de production seulement après définition du contrat et tests.
4. Revoir le watchdog RSS psutil au regard de `memory.current` et `memory.max`.
5. Traiter AUD-01 à AUD-06 individuellement, préserver Windows Job Object et exécuter les tests de régression multiplateformes.

### Décision
AUD-01 à AUD-06 restent ouverts; C9/C10 restent bloquants. CI #560 est verte, mais ne couvre pas les tests de propriété systemd de production. **Ne pas fusionner vers `main`** avant preuve end-to-end, revue finale et accord explicite.


## Validation Windows locale et CI #562 — 15 décembre 2026

Référence : commit testé `b4c4d6efdc7f41e95ef8f6d34862afb2d87754b2`, branche `spike/t-008-s2-v2-review`.

- Synchronisation Windows réussie jusqu'à `b4c4d6e`; dépôt propre (`git status --short` vide).
- Tests ciblés `uv run pytest benchmarks/s2_executions/tests -v` : **121 passed, 25 skipped**. Les skips sont attendus pour les tests Linux-only (`SO_PEERCRED`, `PR_SET_PDEATHSIG`) et une contrainte de thread Linux.
- `just check` : format Ruff 123 fichiers, Ruff check, mypy 39 fichiers, lint-imports 4 contrats / 0 cassé, puis suite générale **42 passed, 3 skipped**. Les skips généraux sont liés au bundle web non construit (1) et à l'absence de `SENSORIQ_TEST_POSTGRES_URL` (2); PostgreSQL est couvert par le job CI dédié.
- CI #562 / run ID `49554394279` sur `b4c4d6e` : **success, 4/4 jobs** — Windows, Ubuntu, PostgreSQL integration et diagnostic Linux parent-death. Les étapes T-008 S2 sont réussies sur les deux OS. https://github.com/Izahba80/SENSORIQ/actions/runs/49554394279.
- Le job de diagnostic Linux ne lance pas `systemd_service_owner_probe.py`; le résultat WSL2 `status=AVAILABLE` de ce probe reste une preuve manuelle distincte.

## Reprise de la cartographie d'architecture — lecture seule

- `Supervisor.spawn()` lance directement `python -m benchmarks.s2_executions.worker`; le `Popen.pid` dans `WorkerHandle` est actuellement le PID du worker, pas celui d'un launcher séparé.
- Le handle porte un UUID technique `worker_id` et un `worker_label` distinct; les tests d'identité confirment l'absence de collision de ces identifiants et artefacts entre superviseurs.
- `systemd_scope_bootstrap.py` sait vérifier son cgroup et `memory.max`, puis `execvpe()` le worker en conservant le PID; le chemin de production `Supervisor.spawn()` ne l'appelle pas.
- `confine.launch_confined()` attache et valide le PID du `Popen` initial. Si un launcher distinct est introduit, le contrat d'identité et le PID à confiner devront être explicités.
- Le watchdog utilise encore la somme RSS psutil échantillonnée; aucun suivi `memory.current` n'est fait dans le chemin de production examiné.

### Ordre de travail restant

1. Définir le contrat d'identité/propriété : superviseur, processus initial/launcher, worker après éventuel `exec`, unité systemd et conteneur.
2. Définir qui crée, possède, retrouve et arrête l'unité systemd si le superviseur ou le launcher meurt.
3. Concevoir des tests réels du chemin de production pour C9/C10 : mort indépendante du superviseur, mort du launcher, puis disparition vérifiée du service, du worker et de tous descendants.
4. Intégrer le bootstrap systemd seulement après ces décisions et tests; examiner ensuite l'utilisation de `memory.current` / `memory.max`.
5. Préserver le chemin Windows Job Object et refaire les tests de régression multiplateformes après chaque modification.

AUD-01 à AUD-06 restent ouverts; C9/C10 restent bloquants. Pas de merge vers `main` sans preuve end-to-end, CI verte sur le dernier commit, revue finale et accord explicite.


## Décision d'architecture Linux systemd — 15 décembre 2026

Décision retenue : exécuter le superviseur Linux comme unité persistante systemd utilisateur (`systemd --user`) et chaque worker dans une unité `.service` transitoire dédiée. Cette décision vise le profil Linux de service; Windows conserve son Job Object. Elle n'est pas encore implémentée ni validée.

### Contrat proposé
- Unité stable du superviseur : `sensoriq-supervisor.service`; systemd possède le cycle de vie du processus superviseur.
- Chaque worker possède un nom d'unité unique par exécution/génération et déclare `BindsTo=sensoriq-supervisor.service` + `After=sensoriq-supervisor.service`.
- Chaque worker utilise `KillMode=control-group`; les descendants, même s'ils créent une nouvelle session POSIX, restent dans le cgroup de l'unité sauf déplacement explicite par un mécanisme privilégié.
- Le bootstrap vérifie l'unité et le cgroup, puis `execvpe()` le worker sans changer le PID. Contrat recherché : MainPID systemd == PID du bootstrap avant exec == PID du worker après exec.
- `worker_id` UUID, PID, nom d'unité et label utilisateur sont des identités distinctes.
- Le handle de production devra référencer l'unité systemd et son état, pas seulement un objet `Popen`. Le watchdog devra lire `memory.current` et `memory.max` du cgroup.
- Si systemd user n'est pas disponible, le profil service doit refuser explicitement le mode garanti ou annoncer un mode dégradé; pas de fallback silencieux présenté comme équivalent.

### Pourquoi BindsTo + After
La documentation systemd précise que cette combinaison lie l'état actif de l'unité worker à celui du superviseur, y compris si le superviseur s'arrête de manière inattendue. `PartOf=` seul ne propage que stop/restart. Référence : https://www.freedesktop.org/software/systemd/man/latest/systemd.unit.html. Le comportement exact doit être démontré sur WSL2/systemd user, notamment après SIGKILL du MainPID du superviseur et avec une éventuelle politique Restart explicite.

### Prochaine séquence — prototype uniquement
1. Ajouter un probe indépendant qui crée son propre service superviseur et des unités workers transitoires liées; ne pas toucher à `Supervisor.spawn()` dans cette phase.
2. Vérifier propriétés systemd nommées, MainPID stable bootstrap/worker, ControlGroup, `BindsTo`, `After`, `KillMode=control-group`, limites mémoire et appartenance de tous les descendants.
3. Tester arrêt normal, SIGKILL superviseur, SIGKILL worker, arrêt du gestionnaire utilisateur et redémarrage éventuel du superviseur avec génération d'unités distincte.
4. Exiger disparition de chaque unité worker et de tous ses processus/cgroup avant de déclarer C9/C10 validés.
5. Après preuves seulement, concevoir l'intégration de `Supervisor.spawn()`, du handle, de `confine.py` et du watchdog; préserver Windows Job Object et relancer CI/tests multiplateformes.

État actuel : décision prise; prototype à construire. AUD-01 à AUD-06 ouverts, C9/C10 bloquants. Ne pas fusionner vers `main` sans preuve end-to-end, CI verte sur le dernier commit, revue finale et accord explicite.


## Prototype de dépendance systemd et état CI — 15 décembre 2026

Prototype disponible sur la branche : `benchmarks/s2_executions/systemd_supervisor_dependency_probe.py`.

Il crée des services de test temporaires uniquement. Il vérifie trois cas : arrêt normal du superviseur, SIGKILL du MainPID superviseur et SIGKILL du MainPID worker. Il inspecte les propriétés nommées `BindsTo`, `After`, `MainPID`, `ControlGroup`, `KillMode`, `MemoryMax`; contrôle que bootstrap et worker conservent le même PID via `execvpe()`; vérifie `memory.max` et le placement d'un enfant détaché ayant créé une nouvelle session.

### Corrections et CI
- CI #567 (`49558141686`) : échec Format Ruff sur le probe; formatage corrigé.
- CI #568 (`49558302700`) : Ruff F841 sur trois variables inutilisées; déclarations supprimées.
- HEAD code : `b3e8fed132a1eab51b5abe34d9d62048be388a98`.
- CI #569 (`49558436569`) : **success, 4/4 jobs** — Ubuntu, Windows, PostgreSQL et diagnostic Linux. Toutes les étapes Format, Ruff, mypy, lint-imports, tests généraux et T-008 S2 ont réussi sur les deux OS. https://github.com/Izahba80/SENSORIQ/actions/runs/49558436569.
- Diagnostic Linux #116 (`49558436557`) : succès; ce workflow n'exécute pas le nouveau probe de dépendance.

### Précisions de conception
La convention est affinée : chaque génération du superviseur doit posséder un nom d'unité distinct, par exemple `sensoriq-supervisor@<generation>.service`; les unités workers dépendent de cette instance exacte par `BindsTo=` et `After=`. Ne pas utiliser un nom fixe partagé entre générations si cela peut lier par erreur des workers anciens à un superviseur redémarré.

Le probe actuel n'a pas encore été exécuté sur WSL2 et ne teste qu'un worker par superviseur. L'arrêt/reconnexion du gestionnaire, plusieurs workers et les politiques de redémarrage restent à valider. La CI #569 ne prouve donc pas le comportement runtime systemd. C9/C10 restent ouverts.

### Étape immédiate à réaliser sous WSL2
Dans le clone Linux `~/SENSORIQ_T008_LINUX`, synchroniser la branche puis lancer :

```bash
git pull --ff-only origin spike/t-008-s2-v2-review
uv run python benchmarks/s2_executions/systemd_supervisor_dependency_probe.py
```

Transmettre la sortie complète, en particulier le JSON `SYSTEMD_SUPERVISOR_DEPENDENCY_PROBE`. En cas d'échec, conserver le répertoire de diagnostic affiché; ne pas nettoyer manuellement les marqueurs avant analyse. Ne pas modifier `Supervisor.spawn()` avant cette preuve runtime.

État : probe commité, CI verte; exécution WSL2 encore requise. Aucun merge vers `main`.


## Résultat runtime WSL2 — probe de dépendance systemd — 15 décembre 2026

Après synchronisation de `spike/t-008-s2-v2-review` au commit `9b17a61`, l'utilisateur a exécuté `uv run python benchmarks/s2_executions/systemd_supervisor_dependency_probe.py`. Rapport : `status=AVAILABLE`, manager `user`.

Résultats :
- Arrêt normal du superviseur : superviseur et worker inactifs; worker et enfant détaché supprimés.
- SIGKILL du MainPID superviseur : unité superviseur inactive; unité worker stoppée par `BindsTo=+After=`; worker et enfant détaché supprimés.
- SIGKILL du worker : unité worker inactive; worker et enfant détaché supprimés; superviseur toujours actif.
- Dans les trois cas : MainPID superviseur vérifié; PID bootstrap conservé par `execvpe()` et égal au MainPID worker; dépendances `BindsTo`/ `After` correctes; `KillMode=control-group`; cgroups distincts et placement worker/enfant vérifiés; limite `MemoryMax=67108864` et fichier `memory.max` concordants.

Conclusion : le prototype prouve désormais sous WSL2 que la dépendance worker → instance superviseur nettoie le cgroup worker après arrêt normal ou SIGKILL du superviseur, et que l'arrêt du worker nettoie ses descendants sans arrêter le superviseur.

Limites : un seul worker par superviseur; arrêt du gestionnaire utilisateur, redémarrage/générations concurrentes et politique Restart de production non testés. Ce n'est pas encore le chemin de production : `Supervisor.spawn()`, `WorkerHandle`, `confine.py` et le watchdog ne sont pas intégrés à systemd. AUD-01 à AUD-06 et C9/C10 de production restent ouverts. Ne pas merger vers `main`.

Prochaine étape : revue en lecture seule du probe et formalisation du contrat d'intégration production avant toute modification de `Supervisor.spawn()`. Préserver le chemin Windows Job Object.


## Revue d'intégration production — résultats et contraintes — 15 décembre 2026

Revue en lecture seule des modules de lancement et de confinement après validation WSL2 du prototype :

- `Supervisor.spawn()` construit la commande worker et appelle `confine.launch_confined()`; le retour est un `Popen`.
- `WorkerHandle` dépend directement de `Popen` pour PID, liveness, attente, arrêt et surveillance.
- `confine.launch_confined()` exige le protocole spawn/attach/contains/resume. Ce modèle correspond au Job Object Windows (processus suspendu avant exécution) et au groupe POSIX, mais pas au cycle de vie d'une unité systemd lancée par le gestionnaire.
- `_posix.Containment` conserve un PGID et utilise `killpg`; les descendants qui quittent le groupe peuvent s'échapper.
- `_win.Containment` utilise un Job Object avec `KILL_ON_JOB_CLOSE`; préserver ce chemin sans changement fonctionnel.
- `systemd_scope_bootstrap.py` vérifie un scope et `memory.max`; le nouveau contrat runtime validé est basé sur une unité `.service` transitoire, donc ce bootstrap ne doit pas être raccordé sans adaptation.
- Le watchdog utilise toujours `tree_rss_mb(popen.pid)` (psutil), pas `memory.current`.
- `worker.py` possède encore le mécanisme optionnel `PR_SET_PDEATHSIG`; sa coexistence avec la propriété systemd doit être décidée explicitement.

Conséquence : ne pas essayer de faire passer le processus worker systemd pour le `Popen` du client `systemd-run`. Concevoir un backend de cycle de vie Linux systemd et un handle abstrait qui représente une unité worker (nom unique, génération, MainPID, ControlGroup, UUID, état), tandis que le backend Windows conserve Popen + Job Object. Le démarrage Linux doit vérifier les propriétés systemd nommées et l'appartenance réelle du PID au cgroup avant de déclarer le worker prêt. Le watchdog Linux doit lire `memory.current` et `memory.max`.

Ordre : formaliser ce contrat et les transitions start/ready/alive/wait/stop/cleanup; définir la politique de génération et de redémarrage; ajouter tests unitaires simulés puis tests runtime systemd réels (plusieurs workers, démarrage concurrent, arrêt superviseur, SIGKILL, arrêt worker, redémarrage/génération, gestionnaire utilisateur); ensuite seulement intégrer le chemin Linux. Garder le chemin Windows Job Object intact et exécuter ses tests de régression.

Aucun code de production n'a été modifié. AUD-01 à AUD-06 et C9/C10 de production restent ouverts. Pas de merge vers `main`.


## Contrat backend systemd formalisé — 15 décembre 2026

Nouveau document : `docs/T008_SYSTEMD_BACKEND_CONTRACT.md` (commit initial `0239f17`). Il décrit le modèle handle abstrait, l'identité génération/unité/worker UUID, le démarrage systemd fail-closed, la vérification du MainPID et du ControlGroup, les opérations de cycle de vie, le watchdog cgroup et les tests d'acceptation.

Points impératifs :
- Ne jamais traiter le Popen de `systemd-run` comme le processus worker.
- Linux systemd : handle basé sur unité, génération, MainPID, ControlGroup et UUID.
- Windows : préserver Popen suspendu + Job Object + vérification + reprise.
- POSIX PGID : profil distinct si conservé, pas d'équivalence avec cgroup.
- Lire `memory.current`/`memory.max` sous Linux systemd; RSS psutil peut rester diagnostic.
- Politique PDEATHSIG à clarifier; le lien systemd est le propriétaire de cycle de vie.
- Échec de démarrage : arrêt explicite et vérification état terminal, aucun handle partiel déclaré prêt.

Aucun changement de production. Prochaine étape : revue du contrat, puis concevoir/implémenter l'interface de handle et les tests de régression avant raccordement systemd. Couvrir plusieurs workers, concurrence, générations successives, arrêt du gestionnaire utilisateur et redémarrage avant de fermer les critères production. AUD-01 à AUD-06 et C9/C10 restent ouverts; pas de merge vers `main`.


## Passation — abstraction du cycle de vie worker — 15 décembre 2026

### Référence et validation
- Branche : `spike/t-008-s2-v2-review`.
- HEAD : `1aee5028fcbb93150af8aff5d04b5cf7c312e1d9`.
- CI #586 / run ID `49562160403` : **success, 4/4 jobs** — Ubuntu, Windows, PostgreSQL integration et diagnostic Linux parent-death. Les contrôles statiques, types, contrats d'architecture et tests T-008 S2 sont passés sur Windows et Ubuntu. https://github.com/Izahba80/SENSORIQ/actions/runs/49562160403.

### Changements livrés
- Nouveau `benchmarks/s2_executions/lifecycle.py` : `WorkerLifecycle` et adaptateur `PopenWorkerLifecycle`.
- `WorkerHandle` expose maintenant `lifecycle`, pas `popen`.
- `Supervisor` délègue liveness, wait, terminate, PID et close à l'adaptateur.
- Scénarios, faux superviseur et test de confinement migrés.
- Tests ajoutés pour l'attente, le code de sortie, la liveness et la terminaison.
- Le diagnostic parent-death Linux a réussi après migration du faux superviseur.

### Ce qui n'est pas encore fait
- Le backend Popen est toujours le seul backend actif.
- `confine.launch_confined()` utilise encore le modèle spawn → attach → contains → resume; aucun backend systemd n'y est branché.
- Le watchdog utilise toujours RSS psutil; il n'utilise pas encore `memory.current`.
- Les probes systemd restent des expériences distinctes du chemin de production.
- AUD-01 à AUD-06 et C9/C10 restent ouverts. Aucun merge vers `main`.

### Prochaine étape
1. Rechercher et éliminer les usages Popen résiduels hors de l'adaptateur et du confinement, ou les justifier explicitement.
2. Définir les états et erreurs du cycle de vie systemd : création, validation, prêt, vivant, attente, arrêt et nettoyage.
3. Ajouter un backend systemd simulé avec tests du contrat commun; vérifier échec partiel et nettoyage fail-closed.
4. Préserver le chemin Windows Job Object et exécuter les tests multiplateformes après chaque évolution.
5. Ne raccorder systemd à `Supervisor.spawn()` qu'après validation du contrat et des tests runtime réels C9/C10.


## Passation — réconciliation du modèle systemd — 15 décembre 2026

### Validation du code de référence
- Branche : `spike/t-008-s2-v2-review`.
- Commit code validé : `0da73f4b5e0943667ff023c07f7432d8524ffe84`.
- CI run `49618356155` : **success, 4/4 jobs** (Ubuntu, Windows, PostgreSQL integration, Linux parent-death diagnostic); diagnostic dédié `49618356375` : success.

### Corrections documentaires
- ADR-0010 et le plan `docs/design/T-008-S2-systemd-test-plan.md` décrivaient encore le prototype `.scope`/launcher. Ils sont maintenant alignés sur la décision retenue : superviseur dans une unité systemd persistante et unité `.service` transitoire par worker, avec `BindsTo`, `After`, `KillMode=control-group`, `Restart=no` et contrôle du cgroup.
- Le prototype `.scope` reste une preuve exploratoire, pas le backend à intégrer.
- La notation erronée de `KillMode` dans le contrat de backend a été corrigée.

### État technique inchangé
- `WorkerLifecycle` et `PopenWorkerLifecycle` sont présents; le superviseur utilise encore le backend Popen.
- `Supervisor.spawn()` utilise encore `confine.launch_confined()`; aucun service worker systemd n'est créé en production.
- Le watchdog mesure encore l'arbre RSS psutil, pas `memory.current`.
- Backend Windows Job Object à préserver.
- AUD-01 à AUD-06 et C9/C10 restent ouverts. Aucun merge vers `main`.

### Prochaine étape
1. Définir le contrat commun complet du handle (PID worker, état, wait, arrêt, mémoire et fermeture) et ses transitions.
2. Ajouter un contrôleur systemd injectable et les tests simulés de démarrage, readiness, échec partiel et nettoyage fail-closed.
3. Démontrer runtime multi-workers, concurrence, générations successives, arrêt superviseur/gestionnaire utilisateur et limites mémoire.
4. Intégrer seulement après ces preuves; garder le chemin Windows Job Object inchangé et valider CI sur le dernier commit.


## Passation — lifecycle abstrait et CI #— 15 décembre 2026

### Référence validée
- Branche : `spike/t-008-s2-v2-review`.
- Commit code validé : `71e0e5752ff087d6919a817b395cc1cc5805d111`.
- La dernière référence obsolète `handle.containment` dans `test_confinement.py` a été remplacée par `handle.lifecycle.active_processes()`.
- CI principale run `49632512189` : **success, 4/4** (Ubuntu, Windows, PostgreSQL, diagnostic Linux parent-death). https://github.com/Izahba80/SENSORIQ/actions/runs/49632512189.
- Diagnostic strict parent-death run `49632512196` : success. https://github.com/Izahba80/SENSORIQ/actions/runs/49632512196.

### État du code
- `WorkerLifecycle` définit l'API backend-neutral du worker : PID/code retour, alive/wait, terminate, contains/active_processes, memory_usage_mb et close.
- `PopenWorkerLifecycle` encapsule encore le backend actuel Popen + confinement.
- `WorkerHandle` expose `lifecycle` uniquement; ne pas réintroduire un accès direct à `containment` ou `popen` dans les consommateurs.
- Les scénarios et doubles de test ont été migrés; les tests lifecycle vérifient délégation de terminaison, fermeture et diagnostics.

### Ce qui reste explicitement non réalisé
- Aucun backend systemd de production; aucun raccordement à `Supervisor.spawn()`.
- Pas de mesure mémoire cgroup `memory.current` dans le chemin actif; le backend Popen utilise encore RSS psutil.
- Les preuves runtime systemd existantes restent des probes indépendants; elles ne valident pas l'intégration de production.
- AUD-01 à AUD-06 restent ouverts et C9/C10 bloquants. Pas de merge vers `main`.

### Prochaine tâche technique
Construire d'abord le contrôleur systemd isolé et injectable, sans modifier `Supervisor.spawn()` : runner systemctl/systemd-run simulable, lecteur cgroup abstrait, validation stricte des propriétés systemd, vérification MainPID/ControlGroup, readiness, arrêt/attente, mémoire et nettoyage fail-closed après échec de création ou validation. Ajouter des tests unitaires déterministes qui couvrent les erreurs et les appels exacts. Ensuite seulement, exécuter les probes runtime sur WSL2 pour plusieurs workers, concurrence, générations, arrêt du gestionnaire utilisateur et enforcement mémoire. Préserver Windows Job Object.

La CI #49632512189 valide le commit code ci-dessus; les deux commits documentaires qui suivent devront eux aussi passer la CI avant d'être considérés comme référence complète. Aucun merge vers `main` sans preuves C9/C10, revue finale et accord explicite.


## Passation — backend lifecycle systemd isolé — 15 décembre 2026

### Référence code validée
- HEAD code : `bdf967fe50074acfaa1d45e1d39a827489adafa8`.
- CI run `49635796975` : **success, 4/4 jobs** — Ubuntu, Windows, PostgreSQL integration et diagnostic Linux parent-death. https://github.com/Izahba80/SENSORIQ/actions/runs/49635796975.
- Format, analyse statique, types, contrats d'architecture et tests T-008 S2 réussis sur les deux plateformes.

### Ce qui vient d'être ajouté
- `benchmarks/s2_executions/systemd_lifecycle.py` fournit un adaptateur isolé `SystemdServiceWorkerLifecycle` pour une unité worker systemd `.service`.
- Le runner systemctl est injectable; les commandes sont transmises sans shell.
- L'adaptateur lit les propriétés par nom et contrôle, pour un worker actif, le ControlGroup exact, `KillMode=control-group`, la valeur `MemoryMax` attendue, et les dépendances `BindsTo` + `After` vers l'unité superviseur attendue.
- Il expose PID/MainPID, liveness, code de sortie, wait, stop, appartenance PID/cgroup, nombre de processus et mémoire cgroup via `memory.current`.
- Les tests couvrent aussi le cas où systemd libère ControlGroup après la terminaison de l'unité.
- Le contrat `WorkerLifecycle` reste commun; le backend Popen continue d'encapsuler le confinement actuel.

### Limites à ne pas oublier
- Le nouvel adaptateur **n'est pas branché** à `Supervisor.spawn()`; il ne crée pas lui-même l'unité worker.
- Pas encore de contrôleur `systemd-run`/création de service, de readiness end-to-end ni de nettoyage fail-closed après échec partiel de démarrage.
- Le watchdog de production utilise toujours le backend Popen/RSS psutil; `memory.current` n'est pas encore la métrique active.
- Les probes WSL2 valident des prototypes indépendants, pas le chemin production.
- AUD-01 à AUD-06 et C9/C10 production restent ouverts. Ne pas merger dans `main`.

### Étape suivante recommandée
1. Ajouter les tests manquants de l'adaptateur (erreurs systemctl, timeout, lecture cgroup refusée/disparue, unité inactive/failed).
2. Implémenter le contrôleur de création d'unité worker systemd avec nom unique par génération, `Type=exec`, `Restart=no`, `KillMode=control-group`, `MemoryMax`, `BindsTo` et `After`; échec de validation = stop + attente terminale, sans handle prêt.
3. Tester runtime plusieurs workers, concurrence, générations successives, arrêt du gestionnaire utilisateur et enforcement mémoire sous WSL2.
4. Concevoir ensuite le raccordement production à `Supervisor.spawn()`, `WorkerHandle`, confinement et watchdog. Préserver le chemin Windows Job Object et refaire la CI multiplateforme.
5. Ne fermer AUD/C9/C10 qu'avec preuves du chemin de production.

La CI #49635796975 valide le HEAD code `bdf967fe`; les commits documentaires qui suivent doivent aussi être validés par une CI complète avant d'être considérés comme la nouvelle référence de passation.


## Passation — tests d'erreurs systemd lifecycle — 15 décembre 2026

- Commit de tests validé : `61538b790f89c77c793c6021d566c6900e24242f`.
- Tests ajoutés : échec de commande systemctl, timeout de wait, fichier `cgroup.procs` invalide et compteur `memory.current` non numérique.
- CI run `49636772941` : **success, 4/4 jobs** — Ubuntu, Windows, PostgreSQL et diagnostic Linux parent-death. https://github.com/Izahba80/SENSORIQ/actions/runs/49636772941.
- Une première exécution a révélé RUF043 dans deux motifs de test; les chaînes de motifs ont été corrigées et la CI finale est verte.

### État
- Adaptateur systemd lifecycle isolé, propriétés actives validées contre l'unité superviseur, ControlGroup, KillMode et MemoryMax.
- Tests d'erreur système et de timeout ajoutés.
- Pas encore de contrôleur de création/configuration d'unité worker; pas de raccordement à `Supervisor.spawn()`; le watchdog actif reste Popen/RSS.
- AUD-01 à AUD-06 et C9/C10 production restent ouverts. Aucun merge vers `main`.

### Prochaine étape
Concevoir le contrôleur de création d'unité worker transient : nom unique par génération, paramètres systemd contrôlés, validation post-création, MainPID/ControlGroup et readiness. Toute erreur doit déclencher un arrêt explicite et attendre l'état terminal; aucun handle partiel ne doit être publié. Tester ces scénarios avec un runner injecté avant de relier le backend au superviseur.


## Passation — contrôleur de création worker systemd — 15 décembre 2026

### Référence validée
- Commit code : `0176e49c71f78b6eea3155b14fe59bc95f807032`.
- CI run `49638238292` : **success, 4/4 jobs** — Ubuntu, Windows, PostgreSQL et diagnostic Linux parent-death. https://github.com/Izahba80/SENSORIQ/actions/runs/49638238292.

### Code ajouté
- `benchmarks/s2_executions/systemd_controller.py` : `SystemdWorkerController.start_worker()`.
- Démarre un service worker transitoire sans shell, avec `Type=exec`, `Restart=no`, `KillMode=control-group`, `MemoryMax`, `BindsTo` et `After`.
- Vérifie que l'unité superviseur est active avant de lancer le worker.
- Attend l'état actif puis valide MainPID, ControlGroup distinct, propriétés systemd, présence MainPID dans `cgroup.procs`, appartenance `/proc/<pid>/cgroup` et `memory.max`.
- Retourne un `SystemdServiceWorkerLifecycle` uniquement après validation complète.
- En cas d'échec après lancement, effectue stop + attente d'état terminal; aucun handle partiel n'est retourné.
- Tests déterministes dans `tests/test_systemd_controller.py` couvrent le chemin valide et les refus/échecs.

### Limites
- Pas de création d'unité superviseur par ce contrôleur; l'unité superviseur doit être déjà active.
- Pas de branchement à `Supervisor.spawn()`; le backend Popen reste le seul backend de production.
- Les tests actuels sont simulés; l'exécution réelle WSL2 de ce nouveau contrôleur reste à faire.
- AUD-01 à AUD-06 et C9/C10 de production restent ouverts. Aucun merge vers `main`.

### Prochaine étape
Créer un probe WSL2 isolé : démarrer une unité superviseur de test, lancer deux workers via le contrôleur, vérifier les cgroups/limites/PID, arrêter un seul worker, puis tester arrêt normal et SIGKILL du superviseur. Exiger disparition des unités, workers et descendants. Tester aussi l'échec de démarrage et le nettoyage. Ne pas toucher à `Supervisor.spawn()` avant ces preuves.


## Passation — probe runtime du contrôleur systemd — 15 décembre 2026

- Nouveau script : `benchmarks/s2_executions/systemd_controller_runtime_probe.py`.
- Il crée un superviseur systemd temporaire et deux workers via `SystemdWorkerController`; chaque worker lance un enfant détaché.
- Il vérifie l'identité MainPID, ControlGroup, appartenance cgroup, compte de processus et mémoire; arrête le worker A et vérifie que B reste actif; envoie ensuite SIGKILL au superviseur et vérifie la disparition de B et de son enfant.
- Les unités et fichiers sont uniques/temporaires; aucune configuration systemd globale n'est modifiée.
- Commit code `83da9c40ec3e3347ac37c5a744ba42f87bbf4b1b`; CI `49639196406` : **success, 4/4 jobs**. https://github.com/Izahba80/SENSORIQ/actions/runs/49639196406.

### Action WSL2 requise
Dans `~/SENSORIQ_T008_LINUX`, exécuter :

```bash
git pull --ff-only origin spike/t-008-s2-v2-review
uv run python benchmarks/s2_executions/systemd_controller_runtime_probe.py
```

Transmettre la sortie complète, notamment le JSON `SYSTEMD_WORKER_CONTROLLER_PROBE`. Si le statut est `FAILED`, conserver le dossier de diagnostic indiqué et ne pas le supprimer. Ne pas lancer d'autres probes en parallèle.

### État
- Le contrôleur et le probe sont isolés; aucun raccordement à `Supervisor.spawn()`.
- Le probe runtime est seulement ajouté/validé par CI; son exécution réelle WSL2 reste à faire.
- AUD-01 à AUD-06 et C9/C10 de production restent ouverts. Aucun merge vers `main`.


## Résultat WSL2 — contrôleur systemd à deux workers — 15 décembre 2026

Exécution utilisateur confirmée sur le commit `79dd2e163de4fbcce96bdafac200f81f9ae5b6cf` :
`uv run python benchmarks/s2_executions/systemd_controller_runtime_probe.py`

**Résultat : `status=AVAILABLE`, code 0.**

- Superviseur user systemd démarré et identifié par MainPID.
- Deux workers créés dans des ControlGroup distincts.
- Pour chaque worker : MainPID égal au PID du handle, deux processus actifs, enfant détaché confirmé dans le cgroup.
- Arrêt indépendant de A : A et son enfant disparaissent; B et son enfant restent actifs.
- SIGKILL du superviseur : unité superviseur inactive; B et son enfant disparaissent.
- Mesures memory.current observées : A 8.746 Mio; B 8.574 Mio.

La preuve est consignée dans `docs/QUALITY_REVIEW.md`. Le commit de documentation est `7af9fb24c32d8322e77703afe68a114d8b74fff9`.

### Étape technique suivante
Étendre le probe runtime sans modifier `Supervisor.spawn()` :
1. arrêt normal d'un superviseur avec deux workers;
2. SIGKILL du worker A et de son enfant, tout en confirmant que B survit;
3. générations successives avec noms d'unités différents;
4. enforcement réel de `MemoryMax` avec une unité de stress isolée et une limite prudente, puis lecture de `memory.events`/état terminal;
5. vérification du nettoyage de toutes les unités, y compris en cas d'échec.

Ne pas raccorder le backend tant que ces preuves ne sont pas disponibles et que le démarrage/propriété de l'unité superviseur n'est pas intégré. Le probe actuel n'est pas encore une preuve de readiness applicative authentifiée. Le backend Windows Job Object et le chemin Popen restent inchangés.

AUD-01 à AUD-06 et C9/C10 restent ouverts. Aucun merge vers `main`.


## Passation — contrat readiness .service — 15 décembre 2026

- CI du commit précédent `d49fe1e` confirmée **4/4** (run `49641711091`).
- Le codec readiness est identifié comme dernier consommateur explicite du vocabulaire `.scope`. Migration ciblée prévue/réalisée vers protocole v2 : `worker_unit`, suffixe `.service`.
- Le codec seul n'authentifie pas l'appartenance cgroup du pair. Au futur point d'intégration, après réception de la trame, le PID noyau `SO_PEERCRED` devra être vérifié via `SystemdServiceWorkerLifecycle.contains(peer.pid)`; ne pas se limiter à l'égalité entre PID déclaré et PID du pair.
- Aucun raccordement à `Supervisor.spawn()` ni merge vers `main`.

 
## Passation — READINESS-07 liaison systemd — 15 décembre 2026

- HEAD : `2032f47099968d44d463a5a7a1e2c5c041a3ecff`.
- CI du HEAD précédent `152a97a0` : **success, 4/4**; le nouveau HEAD attend sa propre CI.
- Ajout de `readiness_systemd.py` et de ses tests. La validation croise maintenant le jeton/instance, le PID kernel `SO_PEERCRED`, le nom de l'unité .service, le MainPID systemd, l'état actif et l'appartenance au cgroup.
- Cette fonction reste isolée : aucun branchement production à `Supervisor.spawn()` ou au worker.
- Suite : valider CI, puis test runtime réel avec socket Unix + worker systemd; compléter les scénarios multi-workers et enforcement mémoire. C9/C10 et AUD-01 à AUD-06 restent ouverts. Pas de merge vers `main`.


## Correctif CI READINESS-07 — 15 décembre 2026

- Run `49648306255` échoué sur Ubuntu et Windows pendant Ruff check : I001, deux S106, deux S101 dans `test_readiness_systemd.py`.
- PostgreSQL et le diagnostic Linux parent-death ont réussi.
- Correctif appliqué dans `40b8e6cc`; nouvelle CI à surveiller. Ne pas lancer le probe WSL2 avant validation de cette révision.


## Passation — correction Ruff I001 READINESS-07 — 15 décembre 2026

- CI run `49648913471` sur le HEAD documentaire précédent : **2/4 jobs réussis**. Échecs Ubuntu et Windows limités à Ruff `I001` dans `benchmarks/s2_executions/tests/test_readiness_systemd.py`; PostgreSQL et le diagnostic Linux parent-death réussissent.
- Analyse des logs : Ruff 0.17.6 exige que `import pytest` soit contigu aux imports du package `benchmarks`; une ligne vide séparatrice persistait malgré le correctif précédent.
- Correctif appliqué directement sur la branche dans `cb5a8dcd1329808294b077d0030707a94766a73b` : suppression de cette ligne vide uniquement.
- À faire : vérifier la nouvelle CI complète sur ce commit; ne pas déclarer la correction validée avant 4/4 jobs verts.
- Le probe WSL2 socket/readiness reste en attente de CI verte. Aucun branchement à `Supervisor.spawn()`; AUD-01 à AUD-06 et C9/C10 restent ouverts. Aucun merge vers `main`.


## Passation — correction test PID readiness — 15 décembre 2026

- CI run `49650008256` : Windows et Ubuntu échouent chacun sur un seul test readiness; Ruff, PostgreSQL et le diagnostic Linux parent-death réussissent.
- Le test de divergence PID utilisait une fixture qui changeait simultanément le PID déclaré et le PID kernel simulé. Il ne testait donc pas la divergence qu'annonçait son nom.
- Correctif sur la branche : commit `3a6aebc94a13655c5e91850debd464ddc86a1019`. Le payload annonce maintenant 4243 et les credentials kernel 4242; le contrôle testé est bien celui du codec PID.
- Attendre une CI complète 4/4 avant de reprendre le probe runtime WSL2. Aucun changement production ni raccordement à `Supervisor.spawn()`; pas de merge vers `main`.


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


## Passation — correction Ruff imports probe readiness — 15 décembre 2026

- CI run `49653775593` sur le HEAD documentaire `305b061a` : Ubuntu et Windows échouent sur trois erreurs Ruff `F401` dans `benchmarks/s2_executions/systemd_readiness_runtime_probe.py` : imports inutilisés `signal`, `ReadinessMessage`, `encode_message`.
- PostgreSQL et le diagnostic Linux parent-death réussissent; le formatage Ruff passe. Les deux échecs sont donc limités à l'analyse statique.
- Imports supprimés dans le commit `827720a99a182317c0b88a92bb892ca191ad44e8`; aucune logique du probe modifiée.
- Fiche qualité mise à jour. Attendre une nouvelle CI complète 4/4 sur le HEAD documentaire courant avant de lancer le probe WSL2.
- Aucun raccordement production à `Supervisor.spawn()`, aucun merge vers `main`; AUD-01 à AUD-06 et C9/C10 restent ouverts.


## Résultat WSL2 — readiness systemd end-to-end — 15 décembre 2026

- HEAD testé : `193e353` (`spike/t-008-s2-v2-review`); CI de cette révision confirmée verte par l'utilisateur avant le probe.
- Commande exécutée : `uv run python benchmarks/s2_executions/systemd_readiness_runtime_probe.py`.
- Résultat : `status=AVAILABLE`, code 0, `readiness_authenticated=true`.
- `SO_PEERCRED` a retourné le PID 5253, égal au MainPID systemd et au PID worker annoncé.
- Authentification réussie du jeton, de l'instance, de l'unité worker et de l'appartenance cgroup.
- Arrêt vérifié du worker et du superviseur temporaire; mémoire cgroup observée : 3.4921875 MiB.

### Étape suivante — compléter les preuves d'isolation

Étendre le probe runtime du contrôleur pour couvrir, sans modifier `Supervisor.spawn()` :
1. arrêt normal du superviseur avec deux workers et descendants;
2. SIGKILL du worker A et de son enfant, B doit rester actif;
3. générations successives avec noms d'unités uniques;
4. test d'enforcement `MemoryMax` prudent et isolé, vérifié par `memory.events`;
5. nettoyage de toutes les unités en cas de succès comme d'échec.

Le backend systemd reste expérimental et non branché à la production. Le chemin Windows Job Object/Popen reste inchangé. AUD-01 à AUD-06 et C9/C10 restent ouverts; aucun merge vers `main`.


## Correctif CI — formatage du probe SIGKILL worker — 15 décembre 2026

- La CI `49657620705` a échoué sur Windows et Ubuntu à `ruff format --check`, à cause de trois expressions lambda dans `systemd_worker_sigkill_runtime_probe.py`.
- Le diagnostic Linux parent-death et l'intégration PostgreSQL ont réussi.
- Formatage corrigé dans le commit `8cbe84a5f7427079ed2ee48d7b0e94639e06b000`.
- Attendre une CI complète verte sur ce commit avant de lancer le probe dans WSL2.


## Résultat runtime — isolation SIGKILL et arrêt superviseur — 15 décembre 2026

- HEAD testé sous WSL2 : `2be0cfd`, branche `spike/t-008-s2-v2-review`.
- Probe : `systemd_worker_sigkill_runtime_probe.py`; résultat `status=AVAILABLE`, code 0.
- Worker A tué par SIGKILL : son unité devient inactive et le worker ainsi que son enfant détaché disparaissent.
- Worker B et son enfant restent actifs après le SIGKILL de A.
- Une deuxième génération utilise un cgroup distinct et s'arrête proprement.
- L'arrêt normal du superviseur arrête worker B et supprime son enfant.
- Cette preuve runtime ne constitue pas encore une intégration au `Supervisor.spawn()` de production.

### Étape suivante — test réel de MemoryMax

- Probe ajouté : `benchmarks/s2_executions/systemd_memory_max_runtime_probe.py`, commit `6c62437f97cbf5b4539a3dc3da5d4c358b8fc9a2`.
- Le probe demande une limite de 64 MiB et fait toucher 128 MiB au worker isolé; il exige un incrément de `oom` et `oom_kill` dans `memory.events`, ainsi que `Result=oom-kill` dans systemd.
- **Validation en attente** : CI complète sur le nouveau HEAD, puis exécution WSL2. Ne pas lancer le probe avant le succès de la CI.
- Si le test échoue, garder le répertoire de diagnostic et transmettre le rapport complet.

AUD-01 à AUD-06 et C9/C10 restent ouverts; pas de branchement production ni de merge vers `main`.


## Correctif Ruff du probe MemoryMax — 15 décembre 2026

- CI #49660532387 : échec Windows et Ubuntu à `ruff format --check`, une seule ligne à reformater (ligne 216 du nouveau probe). PostgreSQL et le diagnostic Linux parent-death ont réussi.
- Correctif direct sur la branche : `40be0de1777d17016985270e6559fd2d5a2c9ae3`.
- Attendre la CI complète verte sur le nouveau HEAD. Ne pas exécuter `systemd_memory_max_runtime_probe.py` avant cette validation.


## Reprise — probe MemoryMax

Le probe WSL2 a confirmé l'allocation effective de 128 MiB, mais a révélé une sortie anticipée dès le marqueur `allocation_completed`. Correction poussée sur la branche d'audit : la surveillance continue désormais jusqu'à l'OOM kill, à l'arrêt du worker ou au délai maximal. Le rapport d'échec mesure aussi l'arrêt du superviseur après le nettoyage. Prochaine étape : CI sur le nouveau commit, puis relancer le probe sous WSL2. La limite cgroup de 64 MiB était bien configurée, mais son enforcement par OOM kill reste à démontrer.


## Passation — diagnostic MemoryMax et correction du critère — 15 décembre 2026

- Sur le HEAD `b74e42d`, le probe WSL2 a observé `memory.max=64 MiB`, `memory.events.oom=1`, `memory.events.oom_kill=0`, et l'unité worker en état `failed` avec `Result=oom-kill` / `ExecMainStatus=9`. Le superviseur est bien arrêté.
- Le probe était trop strict : il n'acceptait que le compteur `oom_kill` et ignorait la confirmation explicite de systemd combinée à l'événement cgroup `oom`.
- Correctif poussé : `6ef1e1f1197de3e80a6f3de59570fc939220714f`. Le critère combine désormais état terminal + `Result=oom-kill` + incrément de `oom` ou `oom_kill` dans le cgroup.
- Tests ajoutés dans `benchmarks/s2_executions/tests/test_systemd_memory_max_runtime_probe.py`, commit `d67881a1e84ca8f986e367afdc790b9be08a55df`; ils vérifient le cas corroboré et deux refus nécessaires.
- La CI du commit antérieur `b74e42d` était verte (run `49662225418`, success), mais ne valide pas encore ces nouveaux commits.
- **Prochaine action** : attendre une CI complète verte sur le HEAD courant, puis relancer le probe WSL2 corrigé. Ne pas considérer le gate MemoryMax clos avant ces deux validations.
- Le backend systemd reste expérimental et n'est pas branché à `Supervisor.spawn()`. AUD-01 à AUD-06 et C9/C10 restent ouverts; aucun merge vers `main`.


## Passation — CI #702 et correction Ruff S101 — 15 décembre 2026

- CI #702, run `49665152807`, sur `1fb719f183ccad023d8ef9b3b1ec19aa3386ec67` : Windows et Ubuntu en échec à `ruff check` pour trois violations S101 dans le nouveau test MemoryMax. Ce n'est pas une divergence de comportement entre systèmes.
- Les deux builds web et formatages sont passés; PostgreSQL et le diagnostic Linux parent-death sont verts. Les vérifications Python en aval ont été ignorées.
- Correction poussée sur la branche : `ac91391a697178907c6242d3b03c8c4f334d60bb`. Les tests utilisent désormais `unittest.TestCase` et ses assertions, en conservant les trois scénarios (positif corroboré et deux négatifs).
- Étape suivante : vérifier CI complète sur le nouveau HEAD. Si elle est verte, exécuter les tests ciblés puis le probe MemoryMax sous WSL2.
- Aucun branchement du backend systemd à `Supervisor.spawn()`; aucun merge vers `main`.


## Passation — CI #703, format Ruff — 15 décembre 2026

- Run `49666188194` sur `ac91391a697178907c6242d3b03c8c4f334d60bb` : Windows et Ubuntu échouent au contrôle `ruff format --check`. La cause est uniquement la mise en forme de trois appels `assertTrue/assertFalse` dans le test MemoryMax; le remplacement de `assert` a bien supprimé les violations S101.
- PostgreSQL et diagnostic Linux parent-death sont verts. Audit npm, lint et build frontend sont verts sur les deux OS.
- Format corrigé sur la branche, commit `7aef867fb67dfee5c9c95239ebf54ff8779a8b0c`. Attendre une CI complète verte avant de poursuivre la validation Python et WSL2.



## Passation — preuve MemoryMax runtime validée — 16 décembre 2026

### Résultats confirmés
- HEAD du probe : `180bc700735b7e771dab11ddc6338e959fd89ca9`; dépôt WSL2 propre après `git pull --ff-only`.
- `systemd_memory_max_runtime_probe.py` retourne `status=AVAILABLE`.
- `MemoryMax=64 MiB` et `MemorySwapMax=0` sont tous deux vérifiés; `memory.swap.max=0`.
- Le worker a commencé l'allocation de 128 MiB, mais ne l'a pas terminée.
- systemd rapporte `ActiveState=failed`, `Result=oom-kill`, `ExecMainStatus=9`; le rapport confirme `worker_terminated_by_memory_limit=true`.
- Le superviseur temporaire est arrêté.
- Les compteurs `memory.events` sont nuls dans le rapport final parce que le cgroup a été supprimé; la preuve repose sur le marqueur d'allocation interrompue et l'état OOM terminal systemd, avec les deux limites vérifiées.

### CI
- CI #734, run `49819913081`, sur le commit `180bc700735b7e771dab11ddc6338e959fd89ca9` : succès 4/4 (Windows, Ubuntu, PostgreSQL, diagnostic Linux T-008).
- Diagnostic parent-death #218, run `49819913086` : succès.

### Étape suivante
1. Reprendre l'audit architectural restant et traiter AUD-01 à AUD-06 un par un, sans raccorder prématurément le backend systemd à `Supervisor.spawn()`.
2. Maintenir C9/C10 comme gates bloquants tant que la chaîne de production et ses scénarios de mort/cleanup ne sont pas démontrés.
3. Après consolidation des constats et preuves, faire une revue finale de la branche et de sa CI avant toute proposition de merge.

Le résultat MemoryMax est limité à l'environnement WSL2 testé. Le prototype systemd n'est toujours pas le backend de production; le chemin Popen/Windows Job Object reste inchangé. Aucun merge vers `main` sans approbation explicite.


## Intégration du correctif de sécurité Vite — 17 décembre 2026

- PR #8 (`fix/web: patch critical Vite security advisory`) fusionnée par squash dans `spike/t-008-s2-v2-review` uniquement.
- Commit de merge : `f1f6e9bb34b89ce4001eb37652a7fbbe236c48fe`.
- Correctif : Vite 7.3.7 → 7.3.8 dans `web/package.json` et `web/package-lock.json`, pour GHSA-p4f5-76q4-ffq7 / CVE-2026-140097.
- Le même PR contient le correctif Ruff du probe `benchmarks/s2_executions/systemd_scope_launcher_sigkill_probe.py`.
- La CI PR #8 avait été validée 4/4 avant fusion. La CI déclenchée sur le commit de merge est en attente au moment de cette note (run CI 50149306690 et diagnostic Linux 50149306660) : ne pas la déclarer verte avant lecture des résultats.
- Aucun merge vers `main`; PR #5, #6 et #7 n'ont pas été modifiées. La branche `spike/t-008-s2-memory-admission` n'a pas été modifiée par cette opération.
- Suite : attendre la CI du commit de merge, puis reprendre l'audit de l'admission mémoire sur sa branche dédiée.


## Décision de périmètre climatique et environnemental — 17 décembre 2026

Le périmètre fonctionnel cible de SensorIQ Next inclut désormais cinq familles de données retenues :
1. stations météorologiques et hydrologiques ;
2. données satellitaires ;
3. données de réanalyse climatique ;
4. données de modèles climatiques ;
5. données agricoles et environnementales.

Les capacités visées couvrent l'acquisition/intégration, la préparation et le traitement, le contrôle qualité climatique, l'analyse scientifique et Big Data, l'IA, le système expert et la restitution.

La fiche de référence est `docs/roadmap/CLIMATE_ENVIRONMENT_SCOPE.md`. Le périmètre est enregistré pour planification ; les tâches détaillées, formats, connecteurs et critères d'acceptation restent à définir lors de la revue G0/T-010. Les identifiants T-001 à T-010 ne sont pas renumérotés et aucun développement climatique n'est engagé par cette note. Le socle commun, la provenance, l'immuabilité des sources et la validation scientifique restent obligatoires.

Cette décision ne change pas la priorité de la séance : poursuivre l'audit T-008 S2, sans modifier `main`, les branches isolées ni les PR existantes sans accord explicite.


## Admission mémoire T-008 S2 — incrément A1 validé en CI — 17 décembre 2026

- Branche de travail isolée : `feat/t008-memory-admission-a1`; HEAD validé : `c13ae5c202f141a0d8e33e85b3f04fc9e19abeef`.
- PR #10 : https://github.com/Izahba80/SENSORIQ/pull/10 ; ouverte en brouillon vers `spike/t-008-s2-memory-admission`, non fusionnée.
- Nouvelle façade `benchmarks/s2_executions/submission.py` : `SubmissionService.submit()` estime la tâche avant insertion et refuse une estimation individuelle supérieure au budget configuré.
- `benchmarks/s2_executions/store.py` persiste `estimated_bytes` et `heavy`, les transmet dans `Claim` et ajoute une migration SQLite additive pour les bases existantes.
- Les 13 points de soumission de `benchmarks/s2_executions/scenarios.py` passent par `Run.submit()`. Le budget de 60 % de la mémoire disponible est figé au démarrage du run dans `benchmarks/s2_executions/report.py`; les appels autonomes de tests figent aussi un budget à la construction de `Run`.
- CI run `50158668761` sur le HEAD ci-dessus : succès 4/4 (Windows, Ubuntu, PostgreSQL, diagnostic Linux parent-death).
- Suite T-008 S2 : Ubuntu 242 réussis / 2 ignorés ; Windows 219 réussis / 25 ignorés. Les ignorés correspondent aux capacités spécifiques à l'OS.
- Les premiers cycles CI ont détecté des défauts de format/import, de convention de nommage d'exception et de compatibilité du constructeur `Run`; ils ont été corrigés avant le run final vert.
- Limite de l'incrément : le précontrôle A1 compare une estimation individuelle au budget total. Il ne réserve pas encore la somme des ressources concurrentes et n'est pas encore branché à `run_claim()` / `Supervisor`. A2/A3 restent nécessaires. Le traitement de la mémoire persistante des imports NumPy/DuckDB reste ouvert.
- Aucun merge effectué. `main`, PR #5/#6/#7 et la branche d'audit de base n'ont pas été modifiés par cette implémentation.
- Étape suivante : audit A2 de `benchmarks/s2_executions/resource_governor.py` (zéro octet, annulation interruptible, délais de verrouillage bornés), puis tests ciblés avant l'intégration A3.


## Passation — T-008 S2 A2/A3 et tranche E2E A4 validées — 20 décembre 2026

### Référence de branche et PR
- Branche isolée : fix/t008-adr007-controlled-integration.
- HEAD code validé : 9283976aa31151b4d16f137f119a4a3d903d0598.
- PR #12 : https://github.com/Izahba80/SENSORIQ/pull/12 ; brouillon, ouverte vers spike/t-008-s2-v2-review, non fusionnée.
- main reste inchangée.

### A2 — contrat du gouverneur mémoire
- resource_governor.py accepte les réservations de zéro octet, conserve le créneau heavy indépendamment de la taille, rend l'attente interruptible et borne les tentatives de verrou SQLite au délai restant.
- owner_id est obligatoire pour SQLiteResourceGovernor.acquire() afin que chaque réservation durable soit récupérable par propriétaire.
- La migration de l'ancien schéma estimated_bytes > 0 conserve les réservations existantes tout en autorisant zéro.
- Exception d'annulation : ResourceAdmissionCancelledError.
- CI run 50636571322 : succès 4/4 (Windows, Ubuntu, PostgreSQL, diagnostic Linux parent-death).

### A3 — intégration worker/superviseur
- Le worker attend la readiness heartbeat, puis acquiert la réservation avant record_run() et avant l'appel de la tâche.
- L'annulation utilisateur durant l'attente est distinguée de la perte de propriété ; aucune tâche n'est lancée avant l'admission.
- En mode admission mémoire, un processus worker ne traite qu'une tâche. Supervisor.start_pool() et son réconciliateur remplacent les workers ponctuels lorsque des lignes restent en file.
- Le budget mémoire figé par Run est transmis au superviseur et aux workers.
- La réservation n'est pas libérée au retour de la fonction de tâche : le superviseur doit prouver que le processus racine est mort et que le confinement est vide, puis appeler release_owner().
- Le scénario E2E de contention vérifie que les réservations et créneaux heavy reviennent à zéro après vidange du pool.
- CI runs 50639638683 (HEAD d2424ee) et 50640089884 (HEAD 330bb50) : succès 4/4.

### A4 — couverture multiprocessus ajoutée
- test_three_real_workers_serialize_heavy_admission_and_release_after_completion : trois vrais workers, deux admissions lourdes simultanées ; la troisième demande attend, est ensuite admise et finit avec succès.
- test_cancellation_of_third_real_worker_during_heavy_admission_releases_no_lease : la troisième demande est annulée durant l'attente ; elle n'obtient ni réservation ni ligne run_log, et les deux autres tâches finissent.
- test_killing_an_admitted_worker_releases_owner_after_containment_is_empty : tue un worker après admission réelle, vérifie la mort du processus et le confinement vide avant la libération de l'owner ; l'exécution inachevée est ensuite finalisée orphaned sans SHA de résultat.
- Les trois scénarios vérifient l'absence de réservation persistante après nettoyage.
- CI run 50641643503 sur le HEAD 9283976aa31151b4d16f137f119a4a3d903d0598 : success, 4/4 jobs (Windows, Ubuntu, PostgreSQL integration, diagnostic Linux parent-death). Les suites de tests du prototype T-008 S2 ont réussi sur les deux OS.

### Limites et suites encore ouvertes
- Les estimations de tâches excluent la mémoire résidente permanente du worker et des imports (ex. NumPy/DuckDB). Le budget A2/A3 ne représente donc pas encore toute la consommation RSS du processus ; il faut mesurer/traiter cette base mémoire avant d'affirmer une garantie globale de RAM.
- La libération release_owner() est prouvée dans le cas où le superviseur reste vivant et confirme la fin du worker. La récupération après crash/redémarrage du superviseur nécessite toujours une identité OS durable et une preuve indépendante de confinement vide.
- Le backend systemd n'est toujours pas raccordé à Supervisor.spawn() ; le chemin Popen/Windows Job Object reste actif. C1, AUD-01 à AUD-06 et les gates runtime C9/C10 restent ouverts.
- Aucune tâche n'est déclarée reprenable. Le stale heartbeat reste fail-closed et n'autorise aucune relance implicite.
- A2/A3 et la tranche E2E A4 sont validées dans le spike ; cela ne constitue pas une acceptation finale d'ADR-007 ni une autorisation de mise en production.
- Aucun merge vers main sans accord explicite.


## Passation — RSS de base worker intégré à l'admission mémoire — 20 décembre 2026

### Référence validée
- Branche : \`fix/t008-adr007-controlled-integration\`.
- Commit code validé : \`9a8cd70cf3fa142da21d82ff28d9e6f051e988e1\`.
- PR #12 : https://github.com/Izahba80/SENSORIQ/pull/12 ; brouillon, ouverte vers \`spike/t-008-s2-v2-review\`, non fusionnée.
- CI run \`50643876347\` : succès 4/4 (Windows, Ubuntu, PostgreSQL integration, diagnostic Linux parent-death).

### Socle mémoire désormais inclus dans la réservation
- \`worker.py\` mesure \`psutil.Process().memory_info().rss\` après les préimports, l'initialisation du gouverneur et l'ouverture de la connexion SQLite, avant le premier claim.
- La valeur est publiée dans les statistiques sous \`worker_baseline_rss_bytes\`.
- \`run_claim()\` demande désormais \`claim.estimated_bytes + worker_baseline_bytes\` au gouverneur. Le processus gouverné ne traite qu'une tâche ; la réservation reste attachée à son \`owner_id\` jusqu'à la mort confirmée et au confinement vide.
- Une mesure RSS invalide fait quitter le worker avant toute réclamation. Si le socle plus l'estimation dépasse le budget, l'admission est refusée avant \`run_log\` et avant l'appel de la tâche, avec le code \`resource.admission_rejected\`.
- Les tests unitaires couvrent l'addition socle + estimation, une mesure valide, une mesure invalide et le refus avant exécution quand le total excède le budget.
- Les tests multiprocessus utilisent un budget synthétique de 512 Mio pour laisser place aux RSS de base réels des trois workers tout en testant séparément le plafond de deux tâches lourdes.

### Pool de workers : échec de démarrage borné
- Un slot de pool ne peut plus respawn indéfiniment des workers qui échouent avant leur premier claim.
- Après trois sorties consécutives sans tâche réclamée, \`wait_all()\` signale l'échec du slot. La tâche reste \`queued\` et son \`claim_count\` reste à zéro.
- Le progrès est déterminé à partir de l'attribution SQL conservée dans \`execution\`, pas seulement à partir du fichier de statistiques du worker.
- CI run \`50642776268\` : succès 4/4 (Windows, Ubuntu, PostgreSQL, diagnostic Linux parent-death).

### Limites et précautions restantes
- Le RSS est une mesure de processus propre à la plateforme, pas une preuve de consommation physique exacte. Les pages partagées peuvent être comptées dans le RSS de plusieurs workers ; le budget peut donc réserver de façon conservatrice. Les estimations de tâches restent des estimations, et non une garantie absolue de RAM.
- Le budget applicatif ne remplace pas les limites OS (cgroups v2 sous Linux, Job Objects sous Windows).
- La récupération des réservations après crash/redémarrage du superviseur exige toujours une identité OS durable et une preuve indépendante que le confinement est vide.
- Le backend systemd n'est pas raccordé à \`Supervisor.spawn()\`. C1, AUD-01 à AUD-06 et les gates runtime C9/C10 restent ouverts.
- Le heartbeat périmé ne prouve pas la mort du worker. Aucune tâche n'est déclarée reprenable et aucune reprise implicite n'est autorisée.
- A2/A3 et la tranche E2E A4 sont validées dans ce spike ; cela ne constitue ni l'acceptation finale d'ADR-007 ni une autorisation de mise en production. Aucun merge vers \`main\` sans accord explicite.


## Passation — audit C1 systemd après validation A2/A3 — 20 décembre 2026

- Branche auditée : `fix/t008-adr007-controlled-integration`; HEAD : `2b4f036a2d6acf2e0a5cd2c76f6d841396b963b7`.
- PR #12 reste ouverte en brouillon vers `spike/t-008-s2-v2-review`; aucun merge vers `main`.
- L'audit C1 est effectué en lecture seule. Aucun code de lancement, confinement, readiness ou watchdog n'a été modifié.
- Composants existants : contrôleur service transient, lifecycle adapter, parseur de propriétés, readiness SO_PEERCRED/cgroup et probes runtime WSL2. Les probes WSL2 documentées ont fourni des preuves de prototype (2 workers isolés, arrêt individuel, SIGKILL superviseur, readiness authentifiée et enforcement MemoryMax).
- Le backend systemd demeure non raccordé à `Supervisor.spawn()`. Le chemin actif reste Popen + `confine.launch_confined()`; Windows conserve son Job Object.
- Blocage technique immédiat : `SystemdServiceWorkerLifecycle` n'implémente pas `WorkerLifecycle.wait_for_empty()`, pourtant appelé par `Supervisor.kill()`, `wait_all()` et `close()`. Le controller retourne par ailleurs un handle après validation systemd/cgroup, sans appeler le bridge readiness authentifié.
- Autres gaps : pas de service superviseur persistant/génération gérée; watchdog non branché à `memory.current`; cleanup post-échec controller ne vérifie que l'état terminal; sémantique `alive()/wait()/close()` à aligner; runtime probes WSL2 non exécutés dans la CI principale.
- AUD-01 à AUD-06 restent ouverts ou partiellement réduits par les preuves de prototype; C9/C10 de production restent bloquants.
- CI du HEAD examiné : run `50644220017`, succès 4/4. Cette CI ne valide pas les probes runtime systemd utilisateur ni l'intégration de production.

### Prochain lot C1
1. Corriger et tester la conformité du lifecycle systemd au protocole commun, notamment `wait_for_empty()` et l'état terminal.
2. Prouver que le cleanup d'échec de démarrage laisse un cgroup vide.
3. Raccorder readiness authentifiée au contrôleur avant publication du handle.
4. Concevoir la propriété durable de l'unité superviseur par génération, puis seulement adapter `Supervisor.spawn()`.
5. Brancher le watchdog cgroup et ajouter les gates runtime nécessaires.
6. Préserver intégralement le chemin Windows Job Object.

Aucun raccordement ni merge vers `main` engagé par cette passation.


## Passation — C1-A cycle de vie systemd

C1-A implémente l'alignement du contrat WorkerLifecycle côté systemd : wait_for_empty, états transitoires cohérents, attente réellement non bornée quand wait(None) est demandé, détection fail-closed des cgroups manquants/incomplets, inventaire récursif des sous-cgroups et garde de close(). Le contrôleur vérifie maintenant que le cgroup d'un démarrage partiel est détruit ou vide avant de considérer le nettoyage réussi.

Les tests ajoutés couvrent les états transitoires/inconnus, le cgroup absent alors que l'unité est active, le fichier cgroup.procs manquant, les sous-cgroups, la condition terminale requise pour wait_for_empty, le refus de fermeture active/non vide et le nettoyage partiel. À exécuter et confirmer par CI avant d'entamer C1-B.

Limites conservées : les tests ici sont des contrats simulés ; C1-A ne prouve pas l'intégration du backend systemd dans le Supervisor de production. C1-B (readiness authentifiée avant publication du handle) et les étapes C1-C/C1-D restent ouvertes.


### Statut C1-A après CI

C1-A est validé au niveau du contrat simulé. Run 50647982197 sur le commit e13f8dd1a3d28221aa6346aa12b8790a682ffb12 : succès 4/4. Les tests systemd lifecycle/controller passent sous Windows et Ubuntu ; les suites complètes affichent respectivement 280 passed / 31 skipped et 307 passed / 4 skipped. PostgreSQL : 11 passed / 1 skipped / 3 deselected.

La limite reste explicite : aucun de ces tests simulés ne prouve le chemin réel systemd dans Supervisor.spawn(). Prochain lot recommandé : C1-B, authentification readiness avant publication du handle. C1-C/C1-D, AUD-01 à AUD-06 et C9/C10 restent ouverts.


## Passation — C1-B readiness authentifiée

C1-B est implémenté sur la branche fix/t008-adr007-controlled-integration. SystemdWorkerController.start_worker() ne retourne plus de handle après la seule validation systemd/cgroup : il exige une trame readiness authentifiée avant la publication du handle. Le contrôle lie le jeton et l'instance à l'unité attendue, au PID kernel SO_PEERCRED, au MainPID systemd et à l'appartenance cgroup ; un contrôle final vivant/PID/cgroup est réalisé avant retour. Si l'authentification échoue ou dépasse le délai, aucun handle n'est rendu et le nettoyage d'échec est appelé.

Les quatre probes qui démarrent via SystemdWorkerController ont reçu les paramètres de readiness et utilisent un socket Unix à usage unique, avec jeton et instance propres à chaque tentative.

Validation CI du code C1-B : run 50649940752 sur le commit 102bcad6a626e3d99bf7ef0d8546cd81d1bee919, succès 4/4 :
- Windows : 285 passed / 32 skipped.
- Ubuntu : 313 passed / 4 skipped.
- PostgreSQL : 11 passed / 1 skipped / 3 deselected.
- Diagnostic Linux parent-death : success.

Limite importante : l'intégration readiness du contrôleur prototype est testée, mais le backend systemd n'est toujours pas intégré dans Supervisor.spawn(). Les tests du controller utilisent un receiver simulé ; la vraie socket SO_PEERCRED est testée sur Linux et les probes systemd runtime ne sont pas toutes exécutées par la CI standard. Ce résultat ne clôt donc pas C1 de production.

### Prochain audit : C1-C — identité et propriété systemd par génération

Examiner le cycle de vie du superviseur, le modèle WorkerHandle, l'identité d'exécution et la capacité à attribuer de façon durable un service worker à une génération du vrai superviseur. Définir le contrat avant de modifier Supervisor.spawn(). Le backend Popen/Windows Job Object doit rester inchangé et testable. C1-D (watchdog memory.current, gates runtime) ainsi que C9/C10 restent ouverts.

La PR #12 reste en brouillon, ouverte et non fusionnée. Aucun changement à main.


## Passation — audit C1-C identité et propriété systemd

Audit du 20 décembre 2026 réalisé en lecture du code et des contrats ADR-0010 / T008_SYSTEMD_BACKEND_CONTRACT.

Constats vérifiés :
- Supervisor n'a pas de generation_id ni de supervisor_unit ; WorkerHandle ne transporte pas unit_name/generation_id/MainPID/ControlGroup.
- Les UUID worker sont uniques, mais la génération du pool est un compteur par slot en mémoire, non persisté et non utilisé pour nommer les unités.
- La readiness lie instance/token/PID/unité, mais pas explicitement generation_id.
- SystemdWorkerController reçoit supervisor_unit de l'appelant. Son contrôle vérifie état et cgroup, mais pas que MainPID est le processus Python qui exécute le moteur Supervisor ni que son propre cgroup correspond à celui du service.
- Les probes systemd testent des processus synthétiques ; elles n'instancient pas le vrai Supervisor sous une unité propriétaire systemd.

Blocage d'architecture : les scénarios construisent Supervisor comme objet in-process. Un service systemd propriétaire par génération nécessite que le moteur Supervisor soit réellement le MainPID de ce service. Une unité transitoire séparée sans IPC, ou un nom d'unité passé sans vérification PID/cgroup, ne suffit pas et serait une fausse preuve de propriété.

Modèle recommandé pour respecter ADR-0010 : processus Supervisor autonome par génération, MainPID d'une unité utilisateur persistante/transitoire à durée de vie contrôlée, avec canal IPC local authentifié pour les commandes venant du processus client. Avant le backend, définir SupervisorIdentity immuable (generation_id, unit_name, MainPID, ControlGroup, UID, heure de démarrage PID), le nommage unit generation+worker UUID, puis étendre WorkerHandle et readiness avec generation_id. L'alternative d'un processus applicatif déjà MainPID d'un service existant ne permet pas naturellement une unité propriétaire indépendante par objet Supervisor ; elle devrait être explicitement choisie et documentée si retenue.

Aucun code C1-C n'a été modifié dans cet audit, car l'ajout isolé d'un UUID ou d'un nom systemd ne créerait pas la relation de propriété exigée. Prochaine séquence :
1. définir le contrat de l'hôte/daemon et de son IPC ;
2. implémenter et tester SupervisorIdentity + vérification MainPID/cgroup/starttime ;
3. relier génération et worker UUID aux handles, noms d'unités et readiness ;
4. seulement ensuite, intégrer le backend systemd dans le point de création des workers, en conservant Windows Popen/Job Object inchangé.

C1-A et C1-B demeurent validés sur CI 4/4 (run code 50649940752). La CI doc du dernier commit sera vérifiée séparément. PR #12 reste brouillon et non fusionnée ; main demeure intacte.


## Passation — A3-132, garde-fous de schéma SQLite restaurés (22 décembre 2026)

- Baseline avant correction : `41db70b9eb4bc1d75714c24c050fba02f1a0a83c`.
- HEAD code validé : `3193f568cb750d85360df0e68ec47c989fec3b93`.
- Finding corrigé : **A3-132 P2** — le constructeur A3 n'appliquait plus la validation stricte A2 sur la table `resource_governor_config`.
- `SQLiteResourceGovernor._validate_configuration_schema()` vérifie désormais colonnes/types/nullabilité/PK, contraintes CHECK, déclencheurs, index, valeurs par défaut, colonnes générées, options de table, clés étrangères et collations avant la lecture de configuration. Échec fermé et rollback dans la transaction d'initialisation.
- Tests nouveaux : six fonctions, sept cas effectifs couvrant schéma sans PK/CHECK, trigger, DEFAULT, CHECK supplémentaire, FK et collation non standard ; préservation de la base vérifiée.
- Fichiers : `benchmarks/s2_executions/resource_governor.py`, `benchmarks/s2_executions/tests/test_resource_governor_config_schema.py`, `benchmarks/s2_executions/tests/test_resource_governor_migration_schema.py` (formatage).
- CI run `51167313123` : **success, 4/4 jobs** (Windows, Ubuntu, PostgreSQL integration, T-008 Linux parent-death diagnostic).
  - Windows : suite générale 54 pass / 2 skip ; T-008 S2 335 pass / 32 skip.
  - Ubuntu : suite générale 54 pass / 2 skip ; T-008 S2 363 pass / 4 skip.
  - PostgreSQL : 11 pass / 1 skip / 3 deselected.
  - Les 7 cas effectifs de `test_resource_governor_config_schema.py` passent sur Windows et Ubuntu.
- Détail : `docs/QUALITY_REVIEW.md`, section A3-132.
- PR #12 reste ouverte, brouillon, non fusionnée ; `main` inchangée.
- Les gates T-008 d'intégration système (C1-C, C9/C10, preuve runtime complète) restent ouvertes : A3-132 ne signifie pas acceptation production.
- CI : https://github.com/Izahba80/SENSORIQ/actions/runs/51167313123.


## Passation — A3-83 et migration A3-132 (22 décembre 2026)

- Branche : `fix/t008-adr007-controlled-integration`, PR #12 vers `spike/t-008-s2-v2-review`.
- Baseline : `781f36fd60439920b5c4e93876a53454e7e11a6c`.
- SHA code validé : `3193f568cb750d85360df0e68ec47c989fec3b93`.
- **A3-132 :** migration SQLite de `resource_reservation` fail-closed, contrôle des structures et dépendances, refus des tables temporaires préexistantes, reconstruction transactionnelle et rollback sûr. Le schéma `resource_governor_config` est également validé avant lecture.
- Suites A2 migration schema/failures/atomicity portées et adaptées à A3 ; test additionnel de préservation de `resource_reservation_next`.
- **A3-83 :** redaction des URL de connexion, champs `connection_string` / `database_url` et messages d'exception.
- Fichiers : `benchmarks/s2_executions/resource_governor.py`, trois fichiers de tests migration, `test_resource_governor_config_schema.py`, `src/sensoriq/adapters/logging.py`, `tests/unit/test_logging.py`.
- CI code `51167313123` : 4/4 ; Ubuntu 363/4, Windows 335/32, PostgreSQL et diagnostic Linux réussis. CI documentaire `51167999063` : 4/4.
- La parité des tests A2 hors migration reste à traiter ; C1-C et C9/C10 restent ouverts. PR #12 non fusionnée, `main` inchangée.


## Passation — correctifs systemd et concurrence SQLite (22 décembre 2026)

- Baseline de ce lot : `f86da12ce899086eae54648fc0c4e79018f2f630`.
- HEAD code validé : `4e8aa92dd02269bca97af94fb30af8a957fd22c3`.
- CI code `51176665829` : **success 4/4** (Windows, Ubuntu, PostgreSQL, T-008 Linux parent-death).
- Windows : suite générale 54 pass / 2 skip ; T-008 S2 347 pass / 32 skip.
- Ubuntu : suite générale 54 pass / 2 skip ; T-008 S2 375 pass / 4 skip.
- PostgreSQL : 11 pass / 1 skip / 3 deselected.
- Le timeout de `systemd-run` déclenche désormais une découverte bornée de l'unité, son arrêt, l'attente d'état terminal et la vérification du cgroup vide.
- `ExecMainCode` est lu et traduit en code de retour Popen : sortie normale positive, signal négatif ; métadonnées inconnues ou incohérentes refusées.
- `PopenWorkerLifecycle.close()` devient idempotent après fermeture du Job Object.
- L'initialisation SQLite réessaie les erreurs de verrou transitoire sur `BEGIN IMMEDIATE`, pendant cinq secondes maximum ; le test concurrent passe désormais sur Windows et Ubuntu.
- Les tests timeout, apparition différée, arrêt en échec, échéance commune, signaux, données de sortie invalides et fermeture Popen sont verts sur les deux OS.
- Détail : `docs/QUALITY_REVIEW.md`, section « T-008 — nettoyage des timeouts systemd, codes de sortie et verrou SQLite ».
- PR #12 reste draft/non fusionnée ; `main` inchangée.
- **C1-C demeure ouvert** : backend systemd non raccordé au vrai `Supervisor.spawn()`. **C9/C10 demeurent ouverts** : preuve runtime de disparition de l'unité et de tous les descendants après mort du superviseur/launcher. Ce lot n'emporte aucune acceptation de production T-008.
- CI : https://github.com/Izahba80/SENSORIQ/actions/runs/51176665829.


## Passation — identité systemd du superviseur (22 décembre 2026)

- Branche `fix/t008-adr007-controlled-integration`, PR #12 vers `spike/t-008-s2-v2-review`, ouverte et en brouillon.
- Baseline du lot : `61024122a321b01213091dbb329ee3424939bee1`.
- SHA code/tests : `c070c3b2cc84287fa8afb2d6adcf96db85804be2` ; correction de format Ruff : `a4fd505e361e7e49888480514543c8d6b8490b44`.
- Fichiers : `benchmarks/s2_executions/supervisor_identity.py` (nouveau) et `benchmarks/s2_executions/tests/test_supervisor_identity.py`.
- `SupervisorIdentity` immuable relie génération UUID, nom unité, MainPID, ControlGroup v2, UID et heure de démarrage PID. `capture_current_supervisor_identity()` confirme que le processus appelant est bien le MainPID actif de l'unité, vérifie le cgroup/UID et relit le starttime pour détecter une réutilisation de PID pendant l'inspection.
- Tests : succès identité conforme ; rejet MainPID, cgroup, PID réutilisé, génération non canonique et UUID worker invalide.
- Run CI `51179205484` : **success 4/4**. Windows général 54/2, T-008 S2 352/36 ; Ubuntu général 54/2, T-008 S2 384/4 ; PostgreSQL 11/1/3 deselected ; diagnostic Linux parent-death réussi. Ruff, analyse statique, typage et contrats d'architecture verts.
- Détail : `docs/QUALITY_REVIEW.md`, section « C1-C — identité du superviseur vérifiée ».
- **Limites explicites :** identité non branchée à `Supervisor.spawn()` ; aucun daemon/IPC ; `WorkerHandle` et readiness ne transportent pas encore explicitement la génération. Les tests d'identité sont simulés et ne sont pas une preuve runtime de production.
- Suite : ajouter `generation_id` au protocole readiness et aux tests, puis concevoir le daemon/IPC avant tout raccordement systemd. Le backend Popen/Windows Job Object reste inchangé.
- PR #12 reste brouillon, non fusionnée ; `main` inchangée. C9/C10 et l'acceptation production ADR-007 restent ouverts.
- CI : https://github.com/Izahba80/SENSORIQ/actions/runs/51179205484.

## Passation — readiness systemd version 3 validée (22 décembre 2026)

- Branche `fix/t008-adr007-controlled-integration` ; PR #12 vers `spike/t-008-s2-v2-review`, ouverte, en brouillon et non fusionnée.
- Baseline de la tranche : `6776bdfd79906e1f4644e46bb3f11a7d01286c27`. SHA final code/tests : `abb7c39f1ea85d03831c1a2805de97dfac9b3010`.
- Commits intermédiaires : `f2256f685d46a732e2930400973407af64fb43c7` (readiness v3), `acba65d62560202c4343edbc5a8cbcda517aae79` (Ruff imports/annotations), `d1ebb2c80b3a789ffa47dc9f477a9d684082f3b8` (test helper), `abb7c39f1ea85d03831c1a2805de97dfac9b3010` (Ruff SIM105).
- `ReadinessMessage` exige désormais `generation_id` et `worker_uuid`; le protocole v3 contrôle les deux UUID, les noms d'unités canoniques, le token/instance, le PID kernel et le cgroup systemd. Le contrôleur reçoit les deux identifiants et vérifie les noms des unités superviseur/worker avant tout lancement.
- Quatre probes runtime ont été adaptées (contrôleur, readiness, mémoire, SIGKILL) ; les tests couvrent les générations croisées, UUID worker, rejet du protocole v2 et cohérence MainPID/cgroup.
- **CI `51182240129` : success 4/4** sur le SHA final : Windows général 54/2, T-008 S2 362/36 ; Ubuntu général 54/2, T-008 S2 394/4 ; PostgreSQL 11/1/3 deselected ; diagnostic Linux parent-death réussi. Static analysis, Ruff et typing verts.
- CI : https://github.com/Izahba80/SENSORIQ/actions/runs/51182240129.
- **Mise à jour de l'état C1-C :** la génération est maintenant portée par le protocole readiness et l'authentification du worker du contrôleur systemd autonome. Le constat historique « readiness ne transporte pas la génération » est corrigé au niveau composant.
- **Limites encore ouvertes :** l'identité du vrai processus moteur Supervisor n'est pas encore propriétaire d'une unité systemd durable ; aucun daemon/IPC authentifié ; pas de `SystemdWorkerHandle` branché à `Supervisor`; probes systemd utilisateur réelles WSL2 non exécutées par ce CI. Le backend Popen/Windows Job Object reste inchangé.
- Suite retenue : conception du daemon Supervisor par génération + IPC authentifié ; définir un handle systemd dédié ; tests runtime Linux/WSL2 avant toute intégration au moteur.
- PR #12 reste brouillon et non fusionnée ; `main` n'est pas modifiée. C9/C10 et l'acceptation production ADR-007 restent ouverts.

## Passation — audit read-only du daemon/IPC systemd (22 décembre 2026)

- Baseline audité : `72da1724db61b0f70610cc94561ea66307670a04`, branche `fix/t008-adr007-controlled-integration`, PR #12 brouillon vers `spike/t-008-s2-v2-review`.
- Revue read-only : `Supervisor.spawn()` appelle directement `confine.launch_confined()` et construit `PopenWorkerLifecycle`; `Supervisor` vit dans le processus appelant. `SystemdWorkerController` n'est pas appelé par `Supervisor`.
- `worker.py` n'envoie pas de readiness systemd v3. Le ready event du worker correspond au thread Heartbeat d'une tâche ; les probes systemd utilisent des workers synthétiques. Le lancement du vrai entrypoint worker n'est donc pas encore validé.
- Aucun serveur/client IPC ni daemon propriétaire par génération n'existe à ce SHA. `WorkerHandle.worker_id` est déjà un UUID technique réutilisable comme worker_uuid, mais pas lié à generation_id ou unit_name.
- Point positif : `SystemdServiceWorkerLifecycle` respecte structurellement `WorkerLifecycle`; les méthodes de monitoring/kill/wait de Supervisor consomment déjà cette abstraction. Il faut un launcher backend injectable, pas réécrire les invariants de vie.
- Prochaine tranche retenue : daemon réel = MainPID de `sensoriq-supervisor-<generation_id>.service`; IPC Unix sous `$XDG_RUNTIME_DIR/sensoriq/<generation_id>/`, framing JSON strict, `SO_PEERCRED`, validation MainPID côté client, idempotency via request_id; backend systemd injecté et handle generation-aware; worker réel émet readiness v3 avant `store.claim()`.
- Tests bloquants : IPC/peer credentials/dédoublonnage ; readiness du vrai worker ; probes WSL2 réelles pour démarrage/arrêt/SIGKILL/cgroup ; régression Windows Job Object. Aucun test WSL2 runtime n'est revendiqué par la CI actuelle.
- Aucun changement runtime pendant cet audit. Aucun merge vers `main`. C9/C10 restent ouverts.

## Passation — identité Supervisor distante vérifiée (22 décembre 2026)

- Branche `fix/t008-adr007-controlled-integration`, PR #12 en brouillon vers `spike/t-008-s2-v2-review`.
- Baseline : `bfaefbe0f349d1d95805ccb9b6d437e8d3e9e385`. SHA final code/tests : `1ffb49d1f5955f67df14cf9c2e7a269f5b3fdc2f`.
- Commits du lot : `64bd17ba20ceb0946b307a6d8be626cf4bb1f389`, `8d0857565cd149588fa1adfaf3fb8af6737d9b84`, `c29430214ba0f48bf9ca0be2038c70d501f8cc1f`, `1ffb49d1f5955f67df14cf9c2e7a269f5b3fdc2f`.
- `inspect_supervisor_identity()` interroge l'unité `sensoriq-supervisor-<generation_id>.service`, valide les états systemd et le MainPID, lit cgroup/UID/starttime depuis `/proc`, re-questionne systemd et relit `/proc` pour déceler changement de propriétés ou PID réutilisé.
- `verify_supervisor_process_identity()` revalide le snapshot ; le client IPC appelle cette vérification après SO_PEERCRED et avant l'envoi de la requête.
- Tests : inspection nominale ; unité inactive ; cgroup incohérent ; PID réutilisé pendant l'inspection ; snapshot client périmé ; régressions transport/framing/UID/génération.
- CI `51188598098` : **success 4/4**. Windows général 54/2, T-008 S2 399/52 ; Ubuntu général 54/2, T-008 S2 447/4 ; PostgreSQL 11/1/3 deselected ; diagnostic Linux parent-death réussi.
- CI : https://github.com/Izahba80/SENSORIQ/actions/runs/51188598098.
- **Limites :** runner systemctl et `/proc` synthétiques pour les tests d'inspection ; pas encore de service daemon réel, pas de handler RPC raccordé à Supervisor, pas d'intégration `Supervisor.spawn()`, pas de probe systemd utilisateur WSL2 exécutée par ce CI. `worker.py` n'envoie pas encore la readiness v3 ; Popen/Job Object Windows reste inchangé.
- Suite retenue : bootstrap daemon par génération sous systemd + dispatcher IPC idempotent ; ensuite intégration du launcher systemd et readiness réelle du worker ; enfin probes WSL2.
- `main` inchangée, PR #12 non fusionnée ; C9/C10 et l'acceptation production restent ouverts.

## Passation — daemon Supervisor et nettoyage SQLite validés (22 décembre 2026)

- Branche `fix/t008-adr007-controlled-integration`, PR #12 vers `spike/t-008-s2-v2-review`, ouverte et en brouillon.
- SHA final validé : `46a512d2b98e8e10d6fc979b0b5a11bcbb6885e0`. Baseline avant daemon : `d39358f54dbcf1c0434972abcf389c976de8d7cb`.
- Commits daemon : `cdedeb3165aa0ca28348fb74640a773915e5ce4f`, `e04326133d3a155a049e44144aa23331b5b9ea5e`, `2a401ab20b46b255db80004b30b5b48019b98f89`. Commit SQLite : `46a512d2b98e8e10d6fc979b0b5a11bcbb6885e0`.
- `supervisor_daemon.py` vérifie l'identité du processus courant comme MainPID de l'unité systemd canonique de la génération, crée un Supervisor persistant, ouvre le serveur IPC et dispatch les commandes RPC vers cette instance. Shutdown RPC, SIGTERM/SIGINT et nettoyage du socket/Supervisor sont couverts par les tests.
- Le dispatcher rend `spawn_worker` idempotent par `request_id`, mémorise les erreurs et réussites, rejette un ID réutilisé avec un autre payload, et refuse de dépasser la capacité sans éviction.
- **Limite importante :** le daemon utilise toujours le backend Popen existant ; `SystemdWorkerController` n'est pas encore branché à `Supervisor.spawn()`. Le vrai `worker.py` n'envoie pas encore readiness v3. Le MainPID, les sockets et l'identité ont été testés avec des fakes, pas sous une unité WSL2 réelle.
- SQLite : correction P2 dans `resource_governor.py`; les suppressions de leases et de propriétaires réessayent les verrous busy/locked pendant un délai borné (5 s par défaut). Les leases ne sont pas marquées libérées avant succès. Test de verrou transitoire et test de timeout persistant ajoutés.
- Le défaut précédent est traçable dans le run `51190363150` (échec E2E `database is locked` dans `release_owner`); sa relance Ubuntu a été annulée avant tests. Le SHA final inclut la correction.
- **CI final `51191744956` : success 4/4.** Windows général 54/2, T-008 S2 416/56 ; Ubuntu général 54/2, T-008 S2 468/4 ; PostgreSQL 11/1/3 deselected ; diagnostic Linux parent-death réussi.
- CI : https://github.com/Izahba80/SENSORIQ/actions/runs/51191744956.
- Suite : créer le launcher systemd qui exécute le daemon dans l'unité propriétaire ; ensuite introduire un launcher worker injectable/SystemdWorkerHandle, readiness v3 du vrai worker, et probes runtime WSL2 SIGKILL/cgroup/multi-générations. Garder Popen/Job Object Windows comme backend par défaut.
- `main` inchangée, PR #12 non fusionnée ; C9/C10 et l'acceptation production ADR-007 restent ouverts.

## Passation — launcher systemd Supervisor validé par CI (22 décembre 2026)

- Branche `fix/t008-adr007-controlled-integration`, PR #12 ouverte en brouillon vers `spike/t-008-s2-v2-review`.
- Baseline : `692323b480a6e51b010d3dc9e45e76759e9019b3`. SHA final code/tests : `af892d5d22ce7ef4e1d5713597c5276f08ac8193`.
- Nouveau module `systemd_supervisor_launcher.py` : `systemd-run --user` sans shell ; service Type=exec, Restart=no, KillMode=control-group ; propriétés timeout/WorkingDirectory ; daemon foreground ; attente identité + ping RPC avant retour du handle.
- `SystemdSupervisorHandle` expose call/stop. Stop envoie RPC shutdown, arrête l'unité, puis attend MainPID 0 et cgroup vide. Démarrage incertain (non-zéro/timeout) déclenche arrêt/confirmation ou échec explicite.
- Les répertoires runtime sont validés avec lstat ; les symlinks, owners incorrects et permissions ouvertes sont refusés.
- CI `51195914694` : **success 4/4**. Windows général 54/2, T-008 S2 421/63 ; Ubuntu général 54/2, T-008 S2 480/4 ; PostgreSQL 11/1/3 deselected ; diagnostic Linux parent-death réussi.
- CI : https://github.com/Izahba80/SENSORIQ/actions/runs/51195914694.
- **Limite :** tests launcher avec runner systemd/client IPC simulés. Pas de démarrage réel via systemd user sous WSL2 dans ce CI. Les unités worker individuelles ne sont pas encore raccordées ; `Supervisor.spawn()` reste Popen/containment et le worker réel ne publie pas readiness v3.
- Suite : lancer le vrai daemon par launcher dans WSL2, prouver ping/stop/SIGKILL/cgroup vide et génération isolée ; puis intégrer worker `.service` et readiness v3 réelle.
- `main` inchangée, PR #12 non fusionnée ; C9/C10 et acceptation production restent ouverts.

## Passation — probe runtime WSL2 du launcher Supervisor (22 décembre 2026)

### Probe fournie — exécution manuelle encore requise

- Nouveau script : `benchmarks/s2_executions/systemd_supervisor_runtime_probe.py`.
- Commande depuis la racine du dépôt, dans la distribution WSL2 : `uv run python -m benchmarks.s2_executions.systemd_supervisor_runtime_probe`.
- Prérequis contrôlés par le script : Linux/WSL2 (`WSL_INTEROP`), `XDG_RUNTIME_DIR` réel, cgroup v2 unifié et gestionnaire systemd utilisateur disponible.
- Scénario 1 : crée une base SQLite temporaire, démarre le daemon avec `SystemdSupervisorLauncher`, vérifie les propriétés systemd du MainPID/ControlGroup, effectue `ping` et `status`, crée un worker Popen de longue durée, demande `shutdown` gracieux et exige `MainPID=0` et cgroup vide.
- Scénario 2 : démarre une seconde génération avec un worker Popen dont `die_with_parent=False`, vérifie que le cgroup contient le daemon et le worker, envoie SIGKILL directement au PID du MainPID avec `os.kill(..., signal.SIGKILL)`, puis exige que systemd termine l'unité et vide le cgroup.
- Le script produit un rapport JSON `success`/`failure`, avec les deux générations, les unités, MainPID, worker UUID et compteurs cgroup. Il nettoie les répertoires temporaires après les vérifications.

### État de la preuve — mise à jour du 23 décembre 2026

- **Probe exécutée dans Ubuntu 24.04.5 / WSL2 sur le SHA `96cbd769484cfe3b1eb568423ac748039af5e979` : `result: success`, `cleanup_errors=[]`.**
- Arrêt gracieux : unité inactive/dead, `MainPID=0`, cgroup vide, superviseur et worker Popen disparus.
- SIGKILL du MainPID : unité failed/failed (état attendu après mort forcée), `MainPID=0`, cgroup vide, superviseur et worker Popen disparus.
- Le correctif d'interpréteur conserve `.venv/bin/python` et permet au daemon systemd d'importer `psutil 7.2.2`.
- CI du correctif initial : run `51270566336`, succès 4/4. Le JSON complet et les identifiants des générations sont consignés dans la section « Enregistrement de la preuve runtime WSL2 — 23 décembre 2026 ».
- **Portée :** cette sonde couvre une unité daemon systemd et un worker Popen enfant dans son cgroup. Elle ne valide pas une unité `.service` distincte par worker ni le chemin de production `Supervisor.spawn()`.

## Enregistrement de la preuve runtime WSL2 — 23 décembre 2026

- Révision testée : 96cbd769484cfe3b1eb568423ac748039af5e979, branche locale validation/t008-runtime-probe-20261223.
- Environnement : Ubuntu 24.04.5 LTS sous WSL2, systemd utilisateur 255.4-1ubuntu8.17, UID 1000, cgroup v2, XDG_RUNTIME_DIR=/run/user/1000.
- Correctif de prérequis Python : uv run python utilise /home/dell/SENSORIQ_T008_LINUX/.venv/bin/python ; psutil 7.2.2 est importable. Le launcher conserve maintenant l'entrypoint du virtualenv au lieu de résoudre son symlink vers /usr/bin/python3.12.
- CI associée au correctif : run 51270566336, completed / success, 4/4 jobs. Ubuntu T-008 S2 : 491 passed / 4 skipped ; Windows T-008 S2 : 431 passed / 64 skipped. PostgreSQL et diagnostic Linux parent-death réussis.
- Résultat exact de la commande uv run python -m benchmarks.s2_executions.systemd_supervisor_runtime_probe : result=success, cleanup_errors=[].
- Scénario arrêt gracieux : génération 6d5143cf318c48cd9791774455b0e421, unité sensoriq-supervisor-6d5143cf318c48cd9791774455b0e421.service, MainPID initial 14237, worker PID 14244. Le worker était vivant avant shutdown ; après shutdown, unité inactive/dead, MainPID=0, ControlGroup vide, supervisor_gone=true et worker_gone=true.
- Scénario SIGKILL : génération c7acfeab858a4338bb9bcb4d16372f15, unité sensoriq-supervisor-c7acfeab858a4338bb9bcb4d16372f15.service, MainPID initial 14250, worker PID 14257. Le worker était vivant avant SIGKILL ; après le signal, unité failed/failed (état systemd attendu après mort forcée), MainPID=0, ControlGroup vide, supervisor_gone=true et worker_gone=true.
- cleanup_errors=[] ; le script a supprimé le dossier temporaire après les vérifications réussies.
- Portée : preuve expérimentale du launcher systemd réel, du daemon, du RPC et de son worker Popen enfant dans le cgroup du daemon sous cet environnement WSL2. Elle ne teste pas un service systemd distinct par worker et ne traverse pas le chemin de production Supervisor.spawn().
- Statut : preuve C1-H du prototype validée pour les deux scénarios WSL2 couverts. C1-C, readiness v3 du vrai worker, AUD-01 à AUD-06, C9/C10 de production et acceptation ADR-007 restent ouverts. PR #12 demeure ouverte/en brouillon/non fusionnée ; main et PR #14 inchangées.


## Audit C1-C / intégration du backend worker systemd — lecture seule (23 décembre 2026)

### Référence et périmètre

- Branche : fix/t008-adr007-controlled-integration ; PR #12 ouverte, en brouillon, non fusionnée ; base spike/t-008-s2-v2-review.
- Baseline de l'audit : HEAD documentaire cf954a937c48c9f5ef8e7829f2a1fca8b0624add ; HEAD code/tests 96cbd769484cfe3b1eb568423ac748039af5e979.
- CI du correctif code : run 51270566336, succès 4/4 ; Ubuntu T-008 S2 491 passed / 4 skipped, Windows 431 passed / 64 skipped.
- CI de la mise à jour documentaire précédente : run 51349567826, succès 4/4.
- Revue des contrats et chemins : supervisor.py, supervisor_daemon.py, supervisor_dispatcher.py, systemd_controller.py, systemd_lifecycle.py, lifecycle.py, worker.py, readiness.py, readiness_systemd.py, readiness_transport.py, T008_SYSTEMD_BACKEND_CONTRACT.md et ADR-0010.
- Méthode : lecture seule. Aucun code produit, branche de correction, main ou PR #14 modifié pendant cet audit.

### Constats confirmés

- **C1-C-01 / P1 — backend non raccordé :** Supervisor.spawn() construit toujours la commande worker puis appelle confine.launch_confined(), platform_ops.spawn() et PopenWorkerLifecycle. Le constructeur de Supervisor n'accepte ni generation_id ni backend/launcher injectable. supervisor_daemon.py capture l'identité de génération, mais construit Supervisor sans la transmettre et sans injecter SystemdWorkerController. systemd_controller.py indique explicitement que le contrôleur n'est pas câblé à Supervisor.spawn().
- **C1-C-02 / P1 — readiness v3 absente du vrai worker :** readiness.py fournit le codec v3 et readiness_systemd.py authentifie le pair ; SystemdWorkerController.start_worker() attend une ReadinessFrame avant de rendre le lifecycle. En revanche, worker.py n'a ni arguments generation_id/worker_uuid/socket de readiness, ni appel à send_readiness(). Le worker réel ne peut donc pas terminer le handshake attendu par le contrôleur. La livraison sûre du token doit être spécifiée sans le placer en clair dans argv.
- **C1-C-03 / P1 — identité propriétaire non liée au contrôleur :** SupervisorDaemon conserve SupervisorIdentity (MainPID, ControlGroup, UID, starttime et génération). SystemdWorkerController reçoit supervisor_unit et generation_id séparément ; _supervisor_cgroup() vérifie ActiveState/SubState/ControlGroup, mais ne compare pas le MainPID de l'unité au processus contrôleur ni ne consomme le snapshot SupervisorIdentity. Le raccordement devra transmettre et revalider l'identité propriétaire, plutôt que se fier uniquement au nom canonique fourni.
- **C1-C-04 / P1 — politique MemoryMax non mappée :** SystemdWorkerController exige memory_max_bytes > 0 et pose MemoryMax ainsi que MemorySwapMax=0. Le contrat existant de Supervisor distingue mem_limit_mb (watchdog), os_limit_mb/os_mechanism (limite de lancement) et memory_budget_bytes (admission partagée) sans définir lequel alimente le plafond dur systemd par worker. Cette décision et ses cas sans plafond explicite doivent être définis avant intégration.
- **C1-C-05 / P2 — sémantique de télémétrie :** le monitor de Supervisor stocke lifecycle.memory_usage_mb() dans peak_rss_mb et émet mechanism=rss_watchdog/scope=somme RSS. SystemdServiceWorkerLifecycle.memory_usage_mb() lit pourtant memory.current du cgroup. Avec ce backend, une mesure cgroup serait donc étiquetée RSS ; le modèle de métriques doit transporter la source et la portée.
- **C1-C-06 / P2 — contrat de journaux à préserver :** le chemin Popen écrit stdout dans WorkerHandle.log_path via un fichier ouvert par Supervisor.spawn(). SystemdWorkerController n'accepte pas de log_path ni de politique StandardOutput/StandardError. L'intégration doit décider comment conserver les journaux par worker (fichier explicite ou journal systemd) et préserver les attentes de stats/diagnostic.
- **C1-C-07 / P1 — absence de preuve intégrée :** les tests du contrôleur emploient FakeRunner et FakeReadinessServer. Le probe WSL2 qui vient de réussir démarre le vrai daemon et un worker Popen enfant dans le cgroup du daemon ; il ne démarre pas un worker dans une unité distincte par worker et ne teste donc pas BindsTo/After, MemoryMax et readiness v3 du vrai worker dans le chemin Supervisor.spawn().
- **Contrat positif vérifié :** SystemdServiceWorkerLifecycle implémente structurellement les méthodes du protocole WorkerLifecycle, notamment pid, returncode, alive, wait, terminate, contains, active_processes, wait_for_empty, memory_usage_mb et close. L'ancien blocage « wait_for_empty manquant » n'est pas présent dans ce HEAD.

### Dépendances et séquencement proposé

1. Définir un backend injectable / factory de cycle de vie dans Supervisor tout en conservant Popen/Windows Job Object et le backend POSIX existants.
2. Faire transiter SupervisorIdentity immuable (génération, unité, MainPID, cgroup, UID et starttime) du daemon vers le contrôleur ; le contrôleur doit confirmer l'unité propriétaire et sa relation au processus courant.
3. Définir l'identité du worker et du token readiness, le canal temporaire à usage unique et la transmission du secret hors argv.
4. Ajouter la readiness v3 au vrai worker après préinitialisation, ouverture DB, configuration du gouverneur et mesure RSS de base, mais avant le premier store.claim().
5. Décider la correspondance entre les options existantes, MemoryMax/memory.swap.max, les événements mémoire et les journaux.
6. Ajouter des tests d'intégration Supervisor → contrôleur → vrai worker, puis des probes WSL2 pour plusieurs unités worker, arrêt individuel, arrêt normal et SIGKILL du superviseur, BindsTo/After, cgroup/memory.max, nettoyage d'échec et générations isolées.

### Statut

- C1-H : preuve runtime WSL2 du launcher/daemon et du worker Popen enfant validée pour les deux scénarios consignés.
- C1-C / C1-I : intégration du vrai worker systemd non implémentée ; constats C1-C-01 à C1-C-07 confirmés à cette baseline.
- AUD-01 à AUD-06 et C9/C10 de production restent ouverts. Aucune acceptation production ADR-007.
- Aucun changement de code, aucune fusion vers main ; PR #12 reste en brouillon, PR #14 et main inchangées.


## Correction C1-C-01 — frontière de backend injectable (23 décembre 2026)

### Baseline avant correction

- Branche fix/t008-adr007-controlled-integration ; PR #12 vers spike/t-008-s2-v2-review, ouverte, en brouillon, non fusionnée.
- SHA audité avant correction : d9efd1d1dd1f6bb61c14355d2bbd7ab13c27ca7f.
- Finding : Supervisor.spawn() construisait directement Containment, confine.launch_confined(), platform_ops.spawn() et PopenWorkerLifecycle ; aucune injection de backend n'était possible.

### Corrections et commits

- 0cf8bbe5a9dea84d2620d0a5907de5e8ca811f0f — contrat WorkerBackend / WorkerLaunchSpec et extraction du lancement existant dans PopenWorkerBackend.
- afdedfe56850535dc7093e1db0b6342b8ff64f89 — import de WorkerBackend limité au type-checking.
- 94bd0c5821113f60252e17ec53ad835819ebe4bd — suppression d'un import de test inutilisé.
- 334fee55dbb2650d68fc168f3f905b1792f480f7 — assertion de test portable à python.exe sous Windows.
- Fichiers : benchmarks/s2_executions/supervisor.py ; benchmarks/s2_executions/worker_backend.py (nouveau) ; benchmarks/s2_executions/popen_worker_backend.py (nouveau) ; benchmarks/s2_executions/tests/test_supervisor.py.

### Contrat post-correction

- Supervisor accepte worker_backend optionnel et appelle WorkerBackend.launch(WorkerLaunchSpec).
- En absence de backend injecté, PopenWorkerBackend est le choix par défaut.
- WorkerLaunchSpec transporte worker_id, worker_label, commande, cwd, stats_path, log_path, os_limit_mb et os_mechanism.
- PopenWorkerBackend conserve la séparation des limites process/agrégées, l'ouverture du log, launch_confined(), le lancement suspendu et la reprise ; il retourne PopenWorkerLifecycle.
- Test ajouté : test_supervisor_spawn_uses_injected_worker_backend, exécuté sous Windows et Ubuntu.

### Échecs intermédiaires et corrections

- Run 51351767128 : échec Ruff F401 sur WorkerBackend inutilisé ; résolu par import type-only.
- Run 51352005542 : F401 encore présent dans le test ; import inutilisé supprimé.
- Run 51352248747 : assertion de chemin Python spécifique à POSIX ; corrigée pour accepter python.exe sous Windows.
- Les trois échecs sont conservés dans l'historique ; ils ne sont pas comptabilisés comme validations.

### Validation finale

- SHA code/tests : 334fee55dbb2650d68fc168f3f905b1792f480f7.
- CI run 51352834219 : completed / success, 4/4 jobs. Ubuntu T-008 S2 : 492 passed / 4 skipped ; Windows T-008 S2 : 432 passed / 64 skipped. PostgreSQL et diagnostic Linux parent-death réussis.
- CI : https://github.com/Izahba80/SENSORIQ/actions/runs/51352834219.

### Statut et limites restantes

- C1-C-01 : **partiellement corrigé** — la frontière d'injection existe et Popen reste le backend par défaut ; SystemdWorkerBackend n'est pas encore fourni ou injecté dans SupervisorDaemon, et l'identité de génération n'est pas encore transmise au backend worker.
- C1-C-02 à C1-C-07 restent ouverts : readiness v3 du vrai worker, propriété d'identité, MemoryMax, sémantique métrique, journaux et test end-to-end.
- Aucun changement de comportement par défaut sous Windows/Linux. Le backend systemd n'est pas activé.
- PR #12 ouverte/en brouillon/non fusionnée ; main et PR #14 inchangées. AUD-01 à AUD-06, C9/C10 et acceptation production ADR-007 restent ouverts.


## Correction C1-C-02 — readiness v3 du vrai worker (23 décembre 2026)

### Baseline avant correction

- Branche fix/t008-adr007-controlled-integration ; PR #12 ouverte/en brouillon/non fusionnée.
- Baseline code avant la readiness worker : 9d3b5ef58a52e88d2586edbaeea0cccfd8fb665a.
- Finding confirmé dans l'audit C1-C : le codec v3, le transport Unix et SystemdWorkerController existaient, mais worker.py n'acceptait aucun paramètre readiness et n'appelait pas send_readiness().

### Correction / fichiers / commits

- c62533aff213182e79bade4207908af864a24ca1 — ajout des six paramètres readiness optionnels dans worker.py, validation tout-ou-rien, lecture sécurisée du token et publication v3 avant le premier claim ; ajout de tests test_worker_readiness.py.
- 4c7d7d558ea36a69dc57c22893477c2fa49c2051 — formatage Ruff des décorateurs Linux-only.
- 80d49b2328a17516cb2f870e73f5e539802de265 — correction des diagnostics Ruff S105/RUF043/I001.
- be8a4a88a67b488456bbe075b0115401bc694467 — compatibilité avec les Namespace de tests/appels existants, lecture des champs optionnels via getattr(..., None).
- Fichiers modifiés : benchmarks/s2_executions/worker.py ; benchmarks/s2_executions/tests/test_worker_readiness.py (nouveau).

### Contrat post-correction

- La readiness est désactivée si aucun paramètre readiness n'est fourni ; le chemin Popen existant reste inchangé.
- Si un des six paramètres est fourni, les six doivent l'être : generation_id, worker_uuid, worker_unit, instance_id, socket_path et token_file.
- worker_uuid doit égaler l'identité interne worker_id ; le nom d'unité est reconstruit/validé par worker_unit_name(generation_id, worker_uuid). Les chemins socket et token doivent être absolus.
- Le jeton n'est pas fourni sur argv : le worker lit un fichier régulier Linux, propriétaire EUID, mode strict 0600, dans un parent répertoire réel, propriétaire EUID, mode strict 0700. O_NOFOLLOW refuse les liens symboliques ; l'identité inode/device est vérifiée avant unlink.
- La trame readiness v3 est encodée avec generation_id, worker_uuid, instance_id, token, os.getpid() et worker_unit ; send_readiness transmet le payload vers le socket Unix.
- La publication se produit après préimports, initialisation du gouverneur, ouverture DB et mesure du RSS de base, mais avant ready_at et avant le premier store.claim(). Toute erreur de lecture/validation/envoi provoque l'échec du worker avant réclamation de tâche.
- Cinq tests couvrent : message réel et ordre readiness-before-claim ; consommation/suppression du token ; permissions trop ouvertes ; symlink ; cohérence/complétude des paramètres.

### Anomalies intermédiaires et corrections

- Run 51354251225 sur c62533a : format Ruff demandé dans le nouveau fichier test.
- Run 51354528355 sur 4c7d7d5 : Ruff S105 sur constante de test, RUF043 sur regex pytest et I001 sur l'ordre des imports.
- Run 51354803693 sur 80d49b2 : un test existant test_worker_startup.py utilisait un SimpleNamespace dépourvu des nouveaux champs optionnels ; le worker a été corrigé pour utiliser getattr(..., None), préservant la compatibilité des appels existants.
- Les erreurs précédentes sont conservées comme anomalies intermédiaires, pas comme validations.

### Validation finale

- SHA code/tests : be8a4a88a67b488456bbe075b0115401bc694467.
- CI run 51355116464 : completed / success, 4/4 jobs.
- Ubuntu T-008 S2 : 497 passed / 4 skipped ; les cinq nouveaux tests readiness passent.
- Windows T-008 S2 : 434 passed / 67 skipped ; trois tests exigeant les primitives Linux sont ignorés comme prévu, deux tests de configuration passent.
- PostgreSQL integration : succès ; diagnostic Linux parent-death : succès.
- CI : https://github.com/Izahba80/SENSORIQ/actions/runs/51355116464.

### Statut et limites restantes

- **C1-C-02 : partiellement corrigé.** Le worker réel sait émettre readiness v3 et la CI couvre ce comportement ; aucun SystemdWorkerBackend/contrôleur n'ajoute encore les paramètres, ne crée le socket/token file ou n'attend la trame du vrai worker.
- C1-C-01 reste partiel : point d'injection présent mais pas de backend systemd raccordé au SupervisorDaemon.
- C1-C-03 à C1-C-07 restent ouverts : identité propriétaire, mapping MemoryMax, métriques, logs et test end-to-end/runtime.
- Pas de test WSL2 d'unité worker distincte dans ce lot ; C1-H couvre encore seulement le daemon et un Popen enfant.
- Popen/containment et Windows Job Object restent le comportement par défaut. Aucun merge ; PR #12 ouverte/en brouillon, main et PR #14 inchangées ; AUD-01 à AUD-06, C9/C10 et acceptation ADR-007 restent ouverts.


## Correction C1-C-03 à C1-C-06 — backend systemd par worker (23 décembre 2026)

### Baseline

- Branche fix/t008-adr007-controlled-integration ; PR #12 vers spike/t-008-s2-v2-review, ouverte/en brouillon/non fusionnée.
- Baseline code/docs : 5112fdb0e84d0d17b0b1541cc147564c7f79cfb9 ; backend injectable Popen et readiness v3 du worker existaient, mais aucun backend systemd n'était raccordé au daemon.
- Findings de référence : C1-C-01 à C1-C-07 dans la revue en lecture seule au SHA documentaire cf954a937c48c9f5ef8e7829f2a1fca8b0624add.

### Commits du lot et fichiers

- b9a78e2b5361554ef618efca8449ca404c1f9a92 — ajout de systemd_worker_backend.py, contrôle de l'identité owner dans systemd_controller.py, WorkingDirectory et StandardOutput/StandardError append.
- 290fdb8ef1273ca3f363d11e8992e6ee96396a2b — option explicite du daemon : worker_backend_mode popen/systemd, MemoryMax requis en octets si systemd ; Popen par défaut.
- 45afe29453f74cf0a322ff690c8d0146ee587202 — tests du MainPID propriétaire et des options de log.
- 772ea463b738fad0c21001b4ee87bfefd201c433 — source mémoire exposée par les lifecycle adapters et transportée dans WorkerHandle / DTO.
- 6c1329cc6f5b0f6bbe4f3def708fa4fc7a6e41d0 — test de rejet d'un MainPID superviseur discordant.
- f389bcbfa87486e087828a7da5581e88ae6ece5c — assertion du token readiness temporaire, permissions et nettoyage.
- d66cd47b40bcaaacf9e027dd96c6942587d7153b — chemins db/workdir absolus dans Supervisor et intégration/contrats mémoire.
- cc8c60ef57165eda836f4dc60a9cfe73a078117b, be2e6b25a7537a03ab0f8fcee69540b0f6b672b2, d2c888aeb859ede3ff8db7c1da13fe8a0e4a688f, 48c0e02923c60af24b1c9f6dd68df7abae2aa6b4, 604d937a0ec729e3c47a78eb0d1815545f408105, 976ac96e88ba414bcf3e2d321812d91f93e313d9, 7b8691a925f14d553eefbd8d7d9f6af6aef8ced0 — corrections incrémentales Ruff, doublon de test et portabilité des tests.
- 0e243e868ce543ff7757cf353877c85460658f69 — retrait de --die-with-parent du chemin systemd ; BindsTo/After et KillMode=control-group possèdent le cycle de vie.
- 249308f892d0a336dcca73dc234b7963dd7ae728 — chemins de test absolus portables Windows/POSIX.
- Fichiers principaux : systemd_worker_backend.py (nouveau), systemd_controller.py, systemd_lifecycle.py, lifecycle.py, supervisor.py, supervisor_dispatcher.py, supervisor_daemon.py et leurs tests unitaires.

### Contrat post-correction

- SupervisorDaemon accepte --worker-backend popen|systemd. Le défaut est popen. Le choix systemd exige --systemd-worker-memory-max-bytes strictement positif ; aucun plafond dur n'est déduit implicitement de memory_budget_bytes ou du watchdog mem_limit_mb.
- Le daemon transmet le snapshot SupervisorIdentity immuable au SystemdWorkerBackend. Ce backend vérifie l'identité du processus superviseur via /proc avant et après le handshake ; le contrôleur compare le MainPID et le ControlGroup retournés par systemd au snapshot attendu.
- Le backend construit une unité canonique par génération/UUID worker, pose Type=exec, Restart=no, KillMode=control-group, MemoryMax en octets, MemorySwapMax=0, BindsTo=<supervisor>, After=<supervisor> et un WorkingDirectory absolu.
- Le worker réel reçoit les six paramètres readiness v3 ; le token passe par un fichier ponctuel privé 0600 dans un répertoire 0700, jamais en clair dans argv. Le backend attend la trame et le contrôleur lie le PID SO_PEERCRED au MainPID et au cgroup du worker avant publication du handle.
- Le backend refuse les mécanismes job_process_memory / job_aggregate_memory (spécifiques Job Object) et n'active pas PDEATHSIG : la relation systemd et KillMode=control-group gouvernent la mort parent/worker.
- Les logs stdout/stderr du service systemd sont ajoutés au log_path explicite du WorkerHandle ; le backend prépare le fichier avec owner EUID et permissions 0600.
- SystemdServiceWorkerLifecycle.memory_usage_mb() lit memory.current ; le lifecycle Popen identifie process_tree_rss. WorkerHandle/DTO exposent memory_source et peak_memory_mb, en conservant peak_rss_mb pour compatibilité.
- Le daemon reste en Popen par défaut sous Linux et Windows ; le chemin Windows Job Object n'est pas remplacé.

### Anomalies intermédiaires / corrections

- CI 51359087894 : Ruff Format sur les blocs de validation owner.
- CI 51359343404 : formatage restant dans test_supervisor_daemon.py.
- CI 51359634317 : B904 sur erreur de nettoyage, S108 sur chemins /tmp en tests, F811 test MainPID dupliqué, I001 imports.
- CI 51359952483 : formatage du contexte pytest.raises après suppression partielle du doublon.
- CI 51360168527 : ordre d'import dans test_systemd_worker_backend.py.
- CI 51360392797 : cinq tests controller échouaient sous Windows car les chemins /workspace/... n'étaient pas absolus au sens Windows ; fixtures remplacées par Path.cwd().resolve().
- Toutes les anomalies ci-dessus ont été corrigées avant le SHA final ; aucune règle Ruff n'a été désactivée.

### Validation finale code/CI

- SHA code/tests : 249308f892d0a336dcca73dc234b7963dd7ae728.
- CI run 51360938020 : completed / success, 4/4 jobs.
- Ubuntu : suite générale 54 passed / 2 skipped ; T-008 S2 486 passed / 4 skipped.
- Windows : suite générale 54 passed / 2 skipped ; T-008 S2 418 passed / 72 skipped. Les trois tests du backend systemd réel sont Linux-only et sont ignorés sous Windows ; les tests simulés du contrôleur restent exécutés et passent.
- PostgreSQL integration : success ; diagnostic Linux parent-death : success.
- CI : https://github.com/Izahba80/SENSORIQ/actions/runs/51360938020.

### Statut / portée / éléments encore ouverts

- C1-C-01 : implémentation opt-in en place ; SystemdWorkerBackend est injectable via SupervisorDaemon, Popen reste le défaut. Pas encore d'activation en production.
- C1-C-02 : readiness v3 branchée au backend ; le vrai worker publie la trame, le backend crée le canal/token file et le contrôleur attend/authentifie. CI passe, mais le handshake n'a pas encore été exercé par un vrai service systemd worker sous WSL2.
- C1-C-03 : correction code/CI — identité owner transmise et revalidée, MainPID/ControlGroup vérifiés par le contrôleur ; runtime réel worker service encore à prouver.
- C1-C-04 : correction code/CI — MemoryMax explicite par worker en octets, swap max nul ; aucune conversion implicite depuis l'admission mémoire ou le watchdog.
- C1-C-05 : correction code/CI — source mémoire RSS process-tree vs cgroup memory.current identifiée dans WorkerHandle/DTO et événements du watchdog.
- C1-C-06 : correction code/CI — StandardOutput/StandardError append vers log_path, fichier privé 0600.
- C1-C-07 : ouvert — pas encore de preuve runtime de bout en bout Supervisor.spawn() vers SystemdWorkerBackend vers vraie unité worker .service. Le probe C1-H couvre uniquement l'unité daemon et un worker Popen enfant.
- Prochain test obligatoire : lancer le daemon WSL2 avec mode systemd opt-in et un MemoryMax explicite ; via RPC, démarrer le vrai worker ; vérifier MainPID/ControlGroup/MemoryMax/memory.swap.max/BindsTo/After, readiness peer PID, log, arrêt individuel, mort du daemon et cgroup vide. Tester plusieurs workers/générations et échecs de démarrage avant fermeture de C1-C-07.
- AUD-01 à AUD-06 et C9/C10 production restent ouverts ; ADR-007 n'est pas accepté en production. PR #12 reste ouverte/en brouillon/non fusionnée ; main et PR #14 inchangées.


## Passation — probe runtime des worker units systemd (23 décembre 2026)

- Probe étendue : `benchmarks/s2_executions/systemd_supervisor_runtime_probe.py`.
- Commit code : `091af1058952bde542e0a29e38dbb368d3a4cbda`.
- La probe lance le daemon en mode worker backend systemd opt-in avec `systemd_worker_memory_max_bytes=512 * 1024 * 1024`.
- Elle démarre un vrai worker par RPC `spawn_worker`, puis vérifie l'unité systemd propre au worker, son MainPID, son ControlGroup distinct, MemoryMax, MemorySwapMax=0, KillMode=control-group, BindsTo/After, memory.current et le fichier log mode 0600.
- Arrêt gracieux et SIGKILL du MainPID sont chacun suivis d'un contrôle de l'unité worker terminale, MainPID=0, processus absent et cgroup vide.
- Commande WSL2 : `uv run python -m benchmarks.s2_executions.systemd_supervisor_runtime_probe`.
- Statut : probe modifiée, mais exécution WSL2 **encore requise**. C1-C-07 ne doit pas être déclaré clos avant un résultat JSON success et cleanup_errors vide. Le run CI associé `51363867023` est en cours à la date de cette note.


## Passation — diagnostic de l'échec initial du worker systemd WSL2 (23 décembre 2026)

- SHA testé : `9892703f7a978a9509e4515c3ae9e2213fe1fd37`, sur `validation/t008-c1c-worker-runtime-20261223`.
- La sonde a démarré le daemon, réussi ping/status, puis reçu `worker.spawn_failed`. Le fichier log worker est présent en mode 0600 mais vide ; aucune entrée journal et aucune unité worker ne subsistent.
- Le contrôleur mémoire est bien délégué jusqu'à `user@1000.service/app.slice`. L'unité failed `sensoriq-supervisor-c7ac...` correspond au SIGKILL précédent et non à la génération ayant échoué.
- Cause racine non déterminée : le dispatcher masquait l'exception de `Supervisor.spawn()` sans la journaliser.
- Instrumentation ajoutée dans `supervisor_dispatcher.py` : traceback de l'erreur interne au niveau ERROR avec génération et request_id ; le message RPC reste volontairement générique. Test ajouté pour vérifier la journalisation et la conservation de l'idempotence.
- Après récupération du nouveau commit et vérification Ruff/CI, relancer la sonde WSL2 une seule fois. En cas de nouvel échec, collecter immédiatement :
  `journalctl --user -u sensoriq-supervisor-<generation_id>.service --no-pager -o short-precise`
  ainsi que le log worker et l'état des unités/cgroups. Ne pas interpréter `cleanup_errors=[]` comme une preuve de nettoyage worker pour ce chemin d'échec.
- C1-C-07 reste ouvert jusqu'à un lancement réel confirmé et aux contrôles d'arrêt normal, SIGKILL et cgroup vide. Aucun merge vers `main`.


## Passation — correction du démarrage worker systemd WSL2 (23 décembre 2026)

- Reproduction sur SHA `6b229a60e29f71b8e529ad5c237f8ebcadbb624c` : la sonde atteint le RPC `spawn_worker`, puis échoue.
- Le traceback (journal daemon à 16:30:44) identifie `systemd_controller.py:432` : `ValueError: command doit contenir des arguments non vides et sans NUL`.
- Cause racine confirmée : `Supervisor.spawn(preimport="")` ajoutait malgré tout `--preimport ""` à la commande. Le contrôleur rejetait cette argv avant `systemd-run`. Ce n'est ni un problème cgroup mémoire ni une erreur d'initialisation du worker.
- Correction sur la branche PR #12 : `supervisor.py` ajoute `--preimport` seulement si la valeur est non vide. Le défaut du parseur worker étant `""`, le comportement fonctionnel reste identique sans préimports.
- Tests ajoutés dans `tests/test_supervisor.py` : argv par défaut sans argument vide/NUL, et transmission intacte de `preimport="json,math"`.
- Commits de correction : `14a1578` (source), `23a7655` (premier ajout des tests), `6f64aa8` (assertion NUL corrigée).
- À exécuter sur le nouveau HEAD : Ruff format/check, `pytest benchmarks/s2_executions/tests/test_supervisor.py -q`, attendre CI complète 4/4, puis relancer la sonde runtime WSL2.
- C1-C-07 reste ouvert jusqu'à preuve d'un vrai service worker actif/readiness authentifiée, contrôles MemoryMax/cgroup, arrêt normal, SIGKILL et cgroup vide. PR #12 reste en brouillon/non fusionnée ; aucun changement de `main` ou PR #14.


## Passation — deuxième blocage runtime systemd WSL2 : JobTimeoutSec (23 décembre 2026)

- Test effectué sur `6a41cc4b634fe1fb520b0c9e212b073c01a8187f`. L'argument vide `--preimport ""` est résolu : le backend atteint désormais `systemd-run`.
- Nouvelle erreur exacte : `Cannot set property JobTimeoutUSec, or unknown property.`
- Cause confirmée dans le code upstream systemd v255.4 : `src/core/dbus-unit.c` ne retourne pas le résultat du setter dans le bloc `JobTimeoutUSec`; il tombe dans la branche générique d'une propriété non supportée. Le bloc `JobRunningTimeoutUSec`, lui, retourne correctement. Source : https://github.com/systemd/systemd/blob/v255.4/src/core/dbus-unit.c#L2195-L2206.
- Correctif sur PR #12 : enlever uniquement `--property=JobTimeoutSec=...`. Conserver `JobRunningTimeoutSec` et `TimeoutStartSec` pour les délais de démarrage. Le contrôleur garde ses propres délais stricts de commande et de nettoyage via `cleanup_timeout`.
- Fichiers : `benchmarks/s2_executions/systemd_controller.py` et `benchmarks/s2_executions/tests/test_systemd_controller.py`. Test ajouté pour le contrat d'arguments.
- Commits : `7842016` et `cf9d7cf`.
- Après synchronisation locale : Ruff format/check et tests `test_systemd_controller.py`, `test_systemd_worker_backend.py`, `test_supervisor.py`. Attendre CI 4/4, puis relancer une seule fois la sonde WSL2.
- C1-C-07 reste ouvert jusqu'à validation du worker réel, readiness authentifiée, MemoryMax/cgroup, arrêt normal et SIGKILL avec cgroup vide. PR #12 reste brouillon/non fusionnée ; aucun changement de `main` ni PR #14.

## Passation — correction StandardOutput/StandardError sur systemd 255.4 (23 décembre 2026)

- Reproduction sur SHA `f17e355923837b452dcdf393c07152c7b76c4694`, système WSL2 Ubuntu 24.04 / systemd `255.4-1ubuntu8.18`.
- Le service worker transitoire est effectivement créé puis arrêté. Le traceback identifie `SystemdWorkerController._worker_properties()` : comparaison invalide de `StandardOutput` avec `append:<chemin>`.
- Cause racine confirmée dans systemd v255.4 : les propriétés D-Bus `StandardOutput` et `StandardError` renvoient le mode `append`, pas le chemin cible. Code upstream : https://github.com/systemd/systemd/blob/v255.4/src/core/dbus-execute.c#L1014-L1018.
- Correctif sur PR #12 : contrôleur compare les modes `append`; nouvelle méthode `_verify_worker_stdio()` compare le couple device/inode des fd 1/2 au journal attendu, vérifie `O_APPEND` dans `/proc/<pid>/fdinfo` et exige un journal régulier de mode privé `0600` sous POSIX. Ce contrôle intervient après readiness v3.
- Tests : fixture `systemctl show` corrigée pour renvoyer `append`, tests positifs et négatifs des fd. Fichiers touchés : `benchmarks/s2_executions/systemd_controller.py`, `benchmarks/s2_executions/tests/test_systemd_controller.py`.
- Commits : `073c7569e182b68615a45a617568713f604f3659`, `c9eaf06b8617d6e36c6659c95528822cba9f5f29`, `ea6b1ec8144220f54ba806079942d0cd8806de94`.
- CI du code HEAD `ea6b1ec8144220f54ba806079942d0cd8806de94`, run `51375090352` : succès 4/4. Ubuntu 498 passed / 4 skipped ; Windows 425 passed / 77 skipped ; PostgreSQL integration et Linux parent-death diagnostic : success.
- Étape suivante : synchroniser le dépôt WSL2 sur le HEAD de PR #12, refaire Ruff format/check et les tests ciblés `test_systemd_controller.py`, `test_systemd_worker_backend.py`, `test_supervisor.py`, puis lancer une fois la sonde `uv run python -m benchmarks.s2_executions.systemd_supervisor_runtime_probe`.
- C1-C-07 reste ouvert jusqu'à `result=success`, `cleanup_errors=[]` et inspection des deux chemins d'arrêt (normal et SIGKILL) dans les détails JSON ; ne pas interpréter CI 4/4 comme validation du runtime WSL2. PR #12 reste draft/non fusionnée ; `main` et PR #14 inchangées ; ADR-007 non accepté en production.

## Passation — correction de l'assertion de journal dans la sonde runtime WSL2 (23 décembre 2026)

- Exécution WSL2 sur SHA `a5e421dc68913c63e0119dcae39ac711248904de` : prérequis systemd acceptés, le worker est lancé et le RPC renvoie un worker vivant ; la sonde échoue ensuite avec `RuntimeError: StandardOutput worker ne cible pas son log_path`.
- `normal_shutdown={}` et `supervisor_sigkill={}` : les scénarios d'arrêt n'ont pas été exécutés. `cleanup_errors=[]` ne prouve donc pas ici le nettoyage normal/SIGKILL.
- Cause confirmée : la sonde comparait `systemctl show StandardOutput` à `append:<log_path>`, alors que systemd 255.4 expose seulement le mode `append`. Le contrôleur avait déjà été adapté au mode, mais la sonde conservait son ancienne assertion.
- Correction PR #12 : `systemd_supervisor_runtime_probe.py` compare les modes `append`, puis vérifie indépendamment que les fd 1/2 du PID worker pointent vers le fichier attendu (device/inode), sont ouverts en `O_APPEND` et en écriture ; le fichier est régulier, possédé par l'utilisateur et en mode `0600`.
- Tests ajoutés dans `tests/test_systemd_supervisor_runtime_probe.py` : cible de log correcte, cible erronée, absence de `O_APPEND`, absence d'accès écriture et permissions non privées.
- Commits code/tests/formatage : `e3b6a5c`, `e9583d7`, `05bf721`, `bde13af`.
- CI finale sur HEAD `bde13af3b1cf193d33d350c2bcc2ea4e07be48b0`, run `51377663394` : **4/4 succès**. Ubuntu 503 passed / 4 skipped ; Windows 425 passed / 82 skipped ; PostgreSQL integration et Linux parent-death diagnostic : success.
- À faire maintenant dans WSL2 : synchroniser depuis `refs/pull/12/head` vers le SHA distant vérifié ; exécuter Ruff format/check, les tests ciblés (contrôleur, backend, superviseur, sonde runtime) ; relancer `uv run python -m benchmarks.s2_executions.systemd_supervisor_runtime_probe`.
- Ne fermer C1-C-07 qu'après `result=success`, `cleanup_errors=[]`, et inspection de tous les champs des deux scénarios `normal_shutdown` et `supervisor_sigkill`. Ne pas assimiler la CI 4/4 à une preuve de runtime WSL2. PR #12 demeure ouverte/en brouillon/non fusionnée ; aucun merge ; `main` et PR #14 inchangées ; ADR-007 non accepté en production.


## Passation — correction du nettoyage normal systemd C1-C-07 (23 décembre 2026)

- Baseline WSL2 : SHA `84c145ea46c4299d99b7044672745458af0b0c99`. La sonde annonçait `result=success` et `cleanup_errors=[]`, mais l'unité du superviseur échouait en arrêt normal avec `ExecMainCode=1`, `ExecMainStatus=1`.
- Cause confirmée : le worker était déjà correctement arrêté et déchargé (`LoadState=not-found`, `Result=success`, cgroup absent, PID absent), puis le dernier `systemctl show` de `SystemdServiceWorkerLifecycle.alive()` échouait parce que l'unité transitoire avait disparu. L'erreur remontait par `Supervisor.kill()` et faisait échouer `Supervisor.close()`.
- Correction code/tests sur PR #12 : `SystemdInvocationError` distingue un échec de commande d'une propriété invalide ; le fallback ne valide la disparition que si `LoadState=not-found` est confirmé et si le cgroup est absent avant et après cette requête. Si le cgroup existe ou si la confirmation est impossible, l'erreur est conservée.
- Méthodes concernées : `alive()`, `active_processes()`, `wait_for_empty()`, `close()` et fallback de `terminate()`.
- Tests ajoutés dans `benchmarks/s2_executions/tests/test_systemd_lifecycle.py` : disparition confirmée, close idempotent, cgroup encore présent et état de chargement non confirmé.
- Commits : code/tests `4be885106d55a7f9a83c9b27436076bfdf8d5434`; correction du fixture et HEAD validé `9415f8fbdeefe68e818fb8f82ed20dbcdc8d0de6`.
- CI sur HEAD `9415f8fbdeefe68e818fb8f82ed20dbcdc8d0de6`, run `51382409261` : **succès 4/4** (Ubuntu, Windows, PostgreSQL integration, Linux parent-death diagnostic). Tests T-008 S2 réussis sur Ubuntu et Windows.
- Synchroniser maintenant WSL2 sur le SHA `9415f8fbdeefe68e818fb8f82ed20dbcdc8d0de6`, exécuter Ruff et les tests ciblés, puis relancer une fois `uv run python -m benchmarks.s2_executions.systemd_supervisor_runtime_probe`.
- Ne pas fermer C1-C-07 avant inspection du JSON runtime : arrêt normal du superviseur avec `ExecMainStatus=0`, SIGKILL attendu par signal, worker et cgroup absents, `cleanup_errors=[]`. La CI 4/4 ne constitue pas la preuve WSL2.
- PR #12 demeure draft, ouverte et non fusionnée ; aucun merge vers `main` ; ADR-007 non accepté en production.


## Passation — métadonnée MemorySwapMax=infinity après arrêt (23 décembre 2026)

- Exécution WSL2 sur HEAD `af42930e501ac323f16dffcb0bd429308b34e587) : 82 tests ciblés réussis ; la sonde retourne `result=success`, `cleanup_errors=[]`, les workers et leurs cgroups sont arrêtés dans les deux cas.
- L'arrêt normal du superviseur échoue encore (`ExecMainCode=1`, `ExecMainStatus=1`). Le journal attribue l'échec à `MemorySwapMax=infinity`, rejeté par `systemd_properties._positive_or_zero_int()` pendant le nettoyage du worker.
- Le SIGKILL est conforme (`ExecMainCode=2`, `ExecMainStatus=9`).
- Correction : étendre le champ typé `memory_swap_max_bytes` à `int | None`, parser `infinity` comme `None), mais laisser `validate_worker_properties()` exiger exactement zéro pour un worker actif. Le parseur seul ne doit pas rendre acceptable une limite swap infinie en phase active.
- Fichiers prévus : `benchmarks/s2_executions/systemd_properties.py`, `benchmarks/s2_executions/tests/test_systemd_properties.py`, `benchmarks/s2_executions/tests/test_systemd_lifecycle.py`.
- Contrôles précédents : Ruff format 173 fichiers, Ruff check vert, 82 tests ciblés ; prochaine vérification après correction : Ruff format/check, suites systemd ciblées, CI 4/4, puis sonde WSL2.
- Ne pas clore C1-C-07 avant un arrêt normal propre (`Result=success`, `ExecMainCode=1`, `ExecMainStatus=0)) et un SIGKILL cohérent avec le signal 9. PR #12 demeure draft, ouverte et non fusionnée ; aucune modification de `main`.


## Mise à jour passation — MemorySwapMax=infinity corrigé et CI verte (23 décembre 2026)

- Le journal WSL2 a identifié `MemorySwapMax=infinity` comme cause de l'arrêt normal en échec. Le parseur rejetait cette valeur lors de `Supervisor.kill()` → `lifecycle.active_processes()`.
- Correction publiée : `systemd_properties.py` représente maintenant les limites `MemoryMax` et `MemorySwapMax) sans limite par `None`. La validation d'un worker actif exige toujours `MemorySwapMax=0`, donc `infinity` reste refusé en phase active.
- Tests de régression : parsing de l'infini en métadonnée terminale, refus d'un worker actif non limité, et nettoyage lifecycle après arrêt.
- Commits : `4fefd16197e57648dbeb98dbe5a6fac549f88c07` (code/tests) et `a18c7f9f179fc568d35cfc191baebf95f6ee9b3f` (formatage Ruff).
- CI run `51384492627` sur `a18c7f9` : **4/4 succès** (Ubuntu, Windows, PostgreSQL, Linux parent-death). Les tests complets T-008 S2 réussissent sur les deux plateformes.
- À faire dans WSL2 : synchroniser sur le HEAD actuel de PR #12, refaire Ruff format/check et les tests ciblés ; relancer `uv run python -m benchmarks.s2_executions.systemd_supervisor_runtime_probe`. Vérifier que le superviseur en arrêt normal a `Result=success`, `ExecMainStatus=0), et que SIGKILL conserve `ExecMainCode=2` / `ExecMainStatus=9`. Confirmer `cleanup_errors=[]`, les workers absents et les cgroups nettoyés.
- C1-C-07 reste ouvert jusqu'à cette preuve runtime. PR #12 reste en brouillon, ouverte et non fusionnée ; aucun merge vers `main`.


## Passation — preuve du code de sortie systemd (23 décembre 2026)

- WSL2 HEAD `78fddbf61089ceaabbb20cfb4a2ba1b034e2b12b) : Ruff format 173 fichiers, Ruff check vert, 106 tests ciblés passés ; sonde `result=success), `cleanup_errors=[]). Les deux workers et leurs cgroups sont nettoyés ; l'unité du superviseur normal est `inactive/dead), celle du superviseur SIGKILL est `failed/failed).
- La sonde précédente n'exposait pas les propriétés `Result`, `ExecMainCode), `ExecMainStatus). On ne peut donc pas encore conclure à `ExecMainStatus=0) sur l'arrêt normal à partir du JSON seul.
- Renforcement demandé dans `systemd_supervisor_runtime_probe.py` : lire ces propriétés sur les deux superviseurs et vérifier normal = `success/1/0), SIGKILL = `signal/2/9). Toute divergence doit faire échouer la sonde avec un diagnostic précis.
- Après CI, synchroniser WSL2, exécuter les tests, puis relancer une fois la sonde renforcée. Ne clore C1-C-07 qu'après vérification explicite des codes de sortie et de `cleanup_errors=[]).


## Mise à jour C1-C-07 — 23 décembre 2026

- Validation WSL2 sur `a1c930e433f6549f51eac405a0e7cd2cbcba4f4b` : Ruff format OK (173 fichiers), Ruff check OK, 84 tests ciblés réussis. La sonde runtime échoue à lire `Result`, `ExecMainCode`, `ExecMainStatus`; ne pas fermer C1-C-07.
- CI sur ce SHA : run `51385927521`, success 4/4.
- Cause : le probe appelait `normal_handle.stop()` avant de collecter les métadonnées de sortie. L'unité transient peut être déchargée après son arrêt normal.
- Correctif : l'option `retain_exit_metadata` active `systemd-run --remain-after-exit` uniquement pour la sonde. Celle-ci lit les codes pendant l'état `active/exited`, puis arrête explicitement le service et vérifie l'absence de processus/cgroup. Les métadonnées restent obligatoires pour la validation du superviseur.
- Statut : correction soumise à la CI et à une nouvelle exécution WSL2. C1-C-07 demeure ouvert; PR #12 reste non fusionnée et `main` inchangée.


## Mise à jour C1-C-07 — fermeture worker après diagnostic WSL2 — 23 décembre 2026

- Résultat utilisateur sur `0b83bfd9ca723cbed0936c69be588b093da83e9b` : Ruff format/check réussis, 131 tests ciblés passés. La sonde a échoué au shutdown normal.
- Le traceback établit : `Supervisor.kill()` → `SystemdServiceWorkerLifecycle.wait()` → `_popen_returncode()` → erreur `ExecMainCode=0`. Cette erreur de nettoyage du worker remonte et force le daemon superviseur à retourner 1.
- Conception retenue : conserver `wait()` pour récolter le processus racine sous Popen. Le backend systemd lève désormais `WorkerExitStatusUnavailableError` seulement lorsque l'unité est terminale mais que `ExecMainCode=0` ne fournit aucun code exploitable.
- `Supervisor.kill()` intercepte exclusivement cette exception spécialisée, puis exige `wait_for_empty()` (unité terminale ET cgroup vide). Les timeouts, erreurs de commande et autres métadonnées invalides restent bloquants; `wait_all()` ne masque pas l'absence de code.
- Test de régression : simule l'absence de code de sortie tout en vérifiant que `wait()` reste appelé et que le repli n'est accepté qu'après preuve de confinement vide.
- CI et nouvelle exécution WSL2 restent requises. C1-C-07 ouvert; PR #12 non fusionnée; `main` inchangée.


## Passation — C1-C-07 runtime WSL2 validé et clôturé (23 décembre 2026)

### Référence exacte
- PR #12 : branche `fix/t008-adr007-controlled-integration`, base `spike/t-008-s2-v2-review`.
- SHA testé et synchronisé dans WSL2 : `abdc69ae7de2ee33e7086cd3a068205bf65d8986`.
- Branche locale de validation : `validation/t008-c1c-worker-runtime-20261223`. Le dépôt était propre avant la synchronisation ; le SHA récupéré depuis `refs/pull/12/head` a été comparé à la valeur attendue avant le reset.

### Contrôles locaux WSL2
- `uv run ruff format --check` : 173 fichiers déjà formatés.
- `uv run ruff check` : All checks passed.
- Tests ciblés : `test_systemd_lifecycle.py`, `test_supervisor.py`, `test_lifecycle_contract.py`, `test_systemd_supervisor_launcher.py`, `test_systemd_supervisor_runtime_probe.py`, `test_systemd_properties.py`, `test_systemd_controller.py`, `test_systemd_worker_backend.py` — **135 passed en 1,08 s**.

### Preuve runtime réelle
Commande : `uv run python -m benchmarks.s2_executions.systemd_supervisor_runtime_probe`.

Résultat global : `result=success`, `cleanup_errors=[]`, environnement `wsl2`, gestionnaire `user`.

- Arrêt normal : superviseur `Result=success`, `ExecMainCode=1`, `ExecMainStatus=0`. Après arrêt : unité `inactive/dead`, `MainPID=0`, processus superviseur absent. Le worker était vivant avant l'arrêt ; après arrêt, son unité est `inactive/dead`, `MainPID=0`, le processus est absent et son cgroup contient zéro processus.
- SIGKILL superviseur : `Result=signal`, `ExecMainCode=2`, `ExecMainStatus=9`. Le superviseur est absent. Le worker était vivant avant le signal ; après le signal, son unité est `inactive/dead`, `MainPID=0`, le processus est absent et son cgroup contient zéro processus.
- Limite mémoire worker : 536870912 octets (512 MiB), mesurée via `cgroup_memory_current` dans le rapport.
- Les deux scénarios ont des identifiants de génération et d'unités propres ; aucune erreur de nettoyage n'est rapportée.

### CI et décision
- CI run `51393626262` sur le SHA `abdc69ae7de2ee33e7086cd3a068205bf65d8986` : **success, 4/4 jobs** — Ubuntu, Windows, PostgreSQL integration, Linux parent-death diagnostic. https://github.com/Izahba80/SENSORIQ/actions/runs/51393626262.
- **C1-C-07 est clôturé pour la preuve runtime du worker backend systemd** : démarrage réel, arrêt normal, SIGKILL du superviseur, disparition du worker et cgroup vide démontrés sous WSL2.
- Le correctif de `ExecMainCode=0` conserve `wait()` pour le contrat Popen et ne tolère que `WorkerExitStatusUnavailableError`; la fermeture exige ensuite `wait_for_empty()`. Les autres erreurs et timeouts restent bloquants.
- Ne pas extrapoler cette clôture à l'acceptation de production d'ADR-007 ni à la fermeture des autres constats C1/AUD/gates. PR #12 reste ouverte, en brouillon et non fusionnée. Aucun changement de `main`, aucune fusion.

### Suite de travail
- Reprendre le registre des constats encore ouverts sans réauditer C1-C-07.
- Conserver la séparation entre preuves du prototype/runtime WSL2 et intégration du backend dans le chemin de production `Supervisor.spawn()`.
- Toute correction ultérieure doit être faite sur la branche de travail appropriée, avec SHA de baseline, fichiers/méthodes, tests et CI consignés ; ne pas fusionner sans instruction explicite.


## Passation — AUD-01 / C1-C-01, propagation d'identité (23 décembre 2026)

- Baseline : `c21f518b36929529fcbd120cbb399c4749e4dde9`.
- Commit d'implémentation : `43dbbb64607f1158f4a60f70ade0001a424ec7d9`.
- Fichiers code : `benchmarks/s2_executions/supervisor.py`, `supervisor_daemon.py`, `supervisor_dispatcher.py`; tests : `tests/test_supervisor.py`, `tests/test_supervisor_dispatcher.py`.
- WorkerHandle conserve génération, unité propriétaire, unité worker et ControlGroup; `main_pid` expose le PID réel. Le daemon transmet l'identité à Supervisor. Le lancement systemd valide l'identité de l'unité avant publication; le DTO RPC renvoie les métadonnées et contrôle la génération.
- CI run `51397830679` : Ubuntu a échoué au seul contrôle observé, Ruff format, sur deux fichiers. Correction Ruff et actualisation documentaire effectuées dans le commit suivant. Linux parent-death est vert; Windows et PostgreSQL étaient encore en cours au relevé.
- Prochaine validation : CI complète sur le nouveau HEAD, puis WSL2 synchronisé exactement sur ce SHA et tests ciblés supervisor/dispatcher/systemd. AUD-01/C1-C-01 reste ouvert jusque-là.
- Aucun merge; PR #12 reste en brouillon; `main` inchangée. C1-C-07 reste clos pour sa preuve runtime WSL2.

 
## Passation finale — AUD-01 / C1-C-01, CI verte (23 décembre 2026)

- HEAD code : `7d94a71a8f5780faf0a20c9c1d9e77e5f0dac354`.
- Commits du lot : `43dbbb6` (handle/DTO), `883ec68` (normalisation et registres), `62f21d8` (fixtures B010), `ad530d4` (format Ruff), `7d94a71` (MainPID capturé et assertion runtime DTO/systemd).
- CI run `51398677521` : **4/4 succès** — Ubuntu, Windows, PostgreSQL integration, Linux parent-death diagnostic. Ubuntu T-008 S2 : 523 pass / 4 skip ; Windows : 444 pass / 83 skip. Suite générale Ubuntu : 54 pass / 2 skip. Ruff format 173 fichiers, Ruff check, types et contrats d'architecture réussis.
- Le champ `main_pid` du handle est maintenant un snapshot stable. La sonde WSL2 compare le DTO RPC à l'unité systemd réelle pour la génération, l'unité propriétaire, l'unité worker, le MainPID et le ControlGroup.
- **À faire avant clôture AUD-01/C1-C-01 :** synchroniser WSL2 sur le SHA exact `7d94a71a8f5780faf0a20c9c1d9e77e5f0dac354`, lancer Ruff format/check, les tests ciblés supervisor/dispatcher/systemd/runtime probe, puis exécuter `uv run python -m benchmarks.s2_executions.systemd_supervisor_runtime_probe`. La sonde doit retourner `result=success`, `cleanup_errors=[]` et confirmer les métadonnées DTO/systemd dans les deux scénarios.
- C1-C-07 reste clos pour sa preuve antérieure sur `abdc69a`; ne pas confondre les deux SHA. AUD-01 n'est pas encore clos tant que le probe WSL2 du nouveau HEAD n'est pas exécuté.
- PR #12 reste ouverte, en brouillon et non fusionnée. `main` inchangée.


## Clôture AUD-01 / C1-C-01 — preuve runtime WSL2 (23 décembre 2026)

- SHA exact testé sous WSL2 : `d4320cfc26183b017e4e5bdf38b9428c4aa8d88f`; code testé : `7d94a71a8f5780faf0a20c9c1d9e77e5f0dac354`.
- Ruff format : 173 fichiers OK; Ruff check : OK; tests ciblés : **51 passed**.
- Sonde systemd réelle : `result=success`, `cleanup_errors=[]`.
- Arrêt normal et SIGKILL du superviseur : worker supprimé dans les deux cas, cgroup vidé (0 processus).
- CI HEAD documentaire : run `51399384918`, succès. CI code : run `51398677521`, succès 4/4.
- **AUD-01 / C1-C-01 est fermé** sur cette preuve. Ne pas étendre cette clôture aux autres constats T-008 ni à l'acceptation production.
- Prochaine correction à traiter : **AUD-03**, mesurer et valider le comportement réel de `MemoryMax`/OOM et distinguer la limite noyau du watchdog applicatif.
- PR #12 reste draft/open/unmerged; `main` n'a pas été modifiée.

## Reprise — AUD-03 / sonde MemoryMax (23 décembre 2026)

- Le HEAD documentaire `6e7e276449f5f85bd731a99a0395818dcca55019` est validé par CI run `51400647697` (success).
- Le test WSL2 antérieur sur ce HEAD a passé Ruff format/check et 73 tests ciblés, mais la sonde `systemd_memory_max_runtime_probe` a échoué avant le démarrage worker : trois arguments obligatoires absents de l'appel `start_worker`.
- Correction code : `b13e869fe0db3212a7dc8bf441b77121338a290b`; test de contrat : `012817df408f83aa2d04f2b4965b817a71021e0c`. La sonde inspecte désormais l'identité systemd réelle du superviseur et transmet `working_directory`/`log_path`; le test AST protège l'ensemble des arguments requis.
- **À faire dans WSL2** : synchroniser exactement sur le HEAD distant actuel de `fix/t008-adr007-controlled-integration`; vérifier l'arbre propre; exécuter Ruff format/check et les quatre suites ciblées indiquées ci-dessous; si elles passent, lancer une seule fois la sonde MemoryMax et transmettre le JSON complet ainsi que le code de sortie.
- Ne pas fermer AUD-03 si le résultat n'est pas `status=AVAILABLE`, avec `memory_max_verified=true`, `memory_swap_max_verified=true`, `systemd_oom_kill_confirmed=true`, `worker_terminated_by_memory_limit=true` et `supervisor_stopped=true`. En cas d'échec, conserver le dossier de diagnostic et analyser les propriétés/cgroup avant toute nouvelle exécution.
- PR #12 reste draft/open/unmerged; `main` inchangée; aucune acceptation production d'ADR-007 implicite.


## Passation — AUD-03 journal privé et diagnostics persistants (23 décembre 2026)

- Dernier test WSL2 exécuté par l'utilisateur sur `f407c71cc68f679b668307c1c088cc31b053accb` : Ruff format 173 fichiers OK, Ruff check OK, 74 tests ciblés passés. La sonde échoue avec `SystemdCommandError: le journal du worker doit rester privé (mode 0600)`; superviseur démarré puis arrêté. Pas de preuve OOM.
- Le dossier `/tmp/sensoriq-memory-probe-upvwzyig` annoncé par la sonde n'existait plus après réouverture de WSL2. Ne pas tenter de l'inspecter à nouveau et ne pas conclure que les diagnostics initiaux étaient absents au moment de l'échec.
- Correction sur PR #12, commit `e8a78e716ab51b09e98a85d773d40c5d00aa02c0` : précréation explicite du journal par `os.open(... O_CREAT | O_EXCL | O_WRONLY, 0o600)` et `fchmod(0600)` sur POSIX; diagnostics désormais sous `~/.cache/sensoriq/diagnostics` avec permissions `0700`. Le contrôle strict du contrôleur reste inchangé.
- Prochaine étape : synchroniser exactement ce SHA, vérifier Ruff format/check et les quatre suites ciblées; si tout passe, attendre/contrôler la CI et lancer une seule fois `uv run python -m benchmarks.s2_executions.systemd_memory_max_runtime_probe`. Si échec, conserver le chemin de diagnostic sous le cache utilisateur et analyser son contenu avant tout nouvel essai.
- Ne pas clore AUD-03 sans `status=AVAILABLE`, `memory_max_verified=true`, `memory_swap_max_verified=true`, `systemd_oom_kill_confirmed=true`, `worker_terminated_by_memory_limit=true`, `supervisor_stopped=true`. PR #12 draft/open/unmerged; aucun merge; `main` inchangée.


## Passation — AUD-03, correction Ruff et import os (23 décembre 2026)

- Le test WSL2 sur `0885f689fe95131e20efe21385eae6012ea4115b` a synchronisé le bon SHA, puis s'est arrêté sur `ruff format --check` : une seule ligne était à reformater dans `benchmarks/s2_executions/systemd_memory_max_runtime_probe.py:151`. Ruff check et pytest n'ont pas été atteints.
- La revue du source a découvert que la sonde utilise `os.name`, `os.open` et `os.fchmod` sans `import os`. La correction regroupe les deux points.
- Commit correctif sur la branche PR #12 : `023bc10af631d253757aa5734f9c37ce81950cf5` — fichier `benchmarks/s2_executions/systemd_memory_max_runtime_probe.py` seulement. `main` n'a pas été touchée.
- **Étape WSL2 suivante** : vérifier d'abord que le dépôt est propre, synchroniser `refs/pull/12/head` et comparer au SHA `023bc10af631d253757aa5734f9c37ce81950cf5`; exécuter Ruff format/check et les quatre suites pytest déjà indiquées dans la conversation. Transmettre la sortie complète.
- La sonde `uv run python -m benchmarks.s2_executions.systemd_memory_max_runtime_probe` ne doit être lancée qu'après réussite des contrôles locaux et confirmation de la CI sur ce HEAD. En cas d'échec runtime, conserver le dossier sous `~/.cache/sensoriq/diagnostics` et l'inspecter avant toute nouvelle exécution.
- AUD-03 reste ouvert jusqu'à une preuve complète de l'application des limites mémoire et de l'arrêt OOM par systemd. PR #12 reste draft/open/unmerged; aucun merge; `main` inchangée; ADR-007 non accepté en production.


## Clôture runtime AUD-03 — preuve MemoryMax / OOM WSL2 (23 décembre 2026)

- SHA exact testé : `7c2185a74076ff63fd148dba47172a2dd4830d1d`.
- CI #1428, run `51405158380` : **success, 4/4** (Ubuntu, Windows, PostgreSQL integration, Linux parent-death diagnostic).
- WSL2 : Ruff format OK (173 fichiers), Ruff check OK, **74 tests ciblés passés**.
- Sonde `uv run python -m benchmarks.s2_executions.systemd_memory_max_runtime_probe` : code de sortie 0, `status=AVAILABLE`.
- Worker démarré; readiness authentifiée; limites vérifiées : `MemoryMax=67108864` (64 MiB), `MemorySwapMax=0`.
- Le worker a atteint la barrière d'allocation (`allocation_started=true)) mais n'a pas achevé l'allocation (`allocation_completed=false)); systemd rapporte `ActiveState=failed`, `Result=oom-kill`, `ExecMainStatus=9`. Les indicateurs `systemd_oom_kill_confirmed` et `worker_terminated_by_memory_limit` sont vrais. Le superviseur est arrêté proprement.
- Nuance probatoire : `memory.events` final est nul et le ControlGroup est vide dans les propriétés terminales; aucun delta des compteurs noyau n'est revendiqué. La conclusion repose sur la voie de preuve alternative implémentée : limites cgroup vérifiées avant allocation + barrière commencée/non achevée + résultat terminal systemd `oom-kill`.
- **Décision : clôturer la preuve runtime MemoryMax/OOM d'AUD-03 pour l'environnement WSL2 testé.** Ne pas extrapoler à un watchdog applicatif utilisant `memory.current`, aux autres environnements Linux, ni à l'acceptation globale d'ADR-007.
- Prochain travail : poursuivre les autres constats/gates T-008 sans réouvrir cette preuve runtime, sauf nouvelle anomalie. PR #12 reste draft/open/unmerged; aucun merge; `main` inchangée.


## Passation — audit read-only du watchdog cgroup (23 décembre 2026)

- Baseline examinée : HEAD `8e716ceedece2a9e4d4da9666387654ceb6e38c2`; aucun code modifié pendant cet audit.
- Chemin confirmé : `SystemdServiceWorkerLifecycle.memory_usage_mb()` lit `memory.current`; le lifecycle expose `memory_usage_source=cgroup_memory_current`; `Supervisor.spawn()` copie la source au handle; `Supervisor._loop()` échantillonne cette mesure et compare `mem_limit_mb`; `_enforce_memory()` journalise `cgroup_memory_watchdog` et la portée cgroup.
- Les paramètres `mem_limit_mb` (watchdog logiciel) et `systemd_worker_memory_max_bytes` (plafond noyau systemd) sont distincts et sont transmis séparément par le daemon.
- Tests existants : lecture de `memory.current`, valeur mal formée et source cgroup sont couverts dans `test_systemd_lifecycle.py`. **Gap identifié** : `test_supervisor.py` ne teste pas le franchissement de `mem_limit_mb` par le monitor ni la persistance des métadonnées cgroup; son FakeLifecycle renvoie une mesure constante de 0.0.
- Cette lacune n'est pas un défaut fonctionnel établi. Le prochain lot recommandé est un test ciblé du watchdog cgroup et un test de non-régression du chemin Popen/RSS. Ne pas relancer la sonde MemoryMax/OOM pour cette vérification.
- La preuve runtime MemoryMax/OOM reste clôturée sur WSL2 au SHA `7c2185a74076ff63fd148dba47172a2dd4830d1d`; elle ne couvre pas le watchdog logiciel.
- PR #12 reste draft/open/unmerged; aucun merge; `main` inchangée.


## Passation — test du déclenchement watchdog par source mémoire (23 décembre 2026)

- Baseline : `fc7938530ebdf14212a7fef8753ae6dbb7ffff1b`; audit read-only confirmé : le lifecycle systemd lit `memory.current`, le monitor compare à `mem_limit_mb`, et `_enforce_memory()` distingue cgroup/RSS. Aucun défaut fonctionnel n'était démontré.
- Gap : absence de test sur le déclenchement du watchdog et les métadonnées persistées selon la source.
- Test ajouté à `benchmarks/s2_executions/tests/test_supervisor.py` : deux cas paramétrés, cgroup et Popen/RSS; vérifie arrêt du worker, tâche passée à failed, mécanisme, portée, source, événement et mesure de crête.
- État au moment de cette passation : validation locale/CI en attente. Résultats confirmés ensuite sur le SHA `37db6933e645548720fd5ec3e574ca2223025ca5`; voir la clôture ci-dessous. Pas de nouvelle exécution de la sonde OOM nécessaire.
- PR #12 reste draft/open/unmerged; aucun merge; `main` inchangée.


## Passation Ruff — test watchdog cgroup (23 décembre 2026)

- WSL2 a synchronisé le SHA `e24a1e59254867780c95155bfce0bad9407caf18`, mais `ruff format --check` a signalé une ligne vide superflue et la parenthésation d'une lambda dans `benchmarks/s2_executions/tests/test_supervisor.py`. Ruff check et pytest non exécutés.
- Correctif publié : formatage uniquement du test paramétré; pas de changement du comportement applicatif. La validation a ensuite été exécutée sur le SHA `37db6933e645548720fd5ec3e574ca2223025ca5`; résultats consignés dans la clôture ci-dessous.
- PR #12 reste draft/open/unmerged; aucun merge; `main` inchangée.


## Clôture de validation — watchdog mémoire par source (23 décembre 2026)

- SHA exact synchronisé/testé : `37db6933e645548720fd5ec3e574ca2223025ca5`.
- WSL2 : `uv run ruff format --check` réussi (173 fichiers déjà formatés); `uv run ruff check` réussi; **79 tests ciblés passés** dans `test_supervisor.py`, `test_systemd_lifecycle.py`, `test_systemd_worker_backend.py` et `test_systemd_memory_max_runtime_probe.py`.
- CI run `51408120767` sur ce même SHA : **success 4/4** (Ubuntu, Windows, PostgreSQL integration, T-008 Linux parent-death diagnostic). La CI exécute l'ensemble de `benchmarks/s2_executions/tests`, incluant les tests du contrôleur systemd.
- Décision : gap de test du watchdog logiciel clos pour les chemins cgroup et Popen/RSS. Ce résultat ne doit pas être confondu avec l'application de `MemoryMax` par systemd; aucune relance de la sonde OOM n'est requise.
- Aucun changement fonctionnel de production dans cette mise à jour; PR #12 reste en brouillon, ouverte et non fusionnée. `main` reste inchangée; T-008/ADR-007 n'est pas accepté globalement en production.

## Passation — AUD-02 et gates C9/C10 (23 décembre 2026)

- HEAD audité : `d8ab6505000742ef282c26578801cfd0337abe25`; CI documentaire run `51408643995`, success 4/4.
- AUD-02 confirmé ouvert : `pyproject.toml` expose la CLI `sensoriq.cli.main:main`; `src/sensoriq/cli/main.py` ne propose que `info` et `serve` et n'appelle pas `SystemdSupervisorLauncher`/RPC. Le wheel déclare `src/sensoriq` + `migrations`, pas `benchmarks/s2_executions`. Les tests CLI existants testent l'API/loopback et les migrations, pas le démarrage systemd.
- C9/C10 : preuve WSL2 via le chemin réel launcher → daemon → RPC → Supervisor.spawn() pour un worker par génération (arrêt normal et SIGKILL); sonde distincte du contrôleur prouvant l'isolation de deux workers et la suppression d'enfants détachés, mais sous superviseur synthétique. Les preuves ne couvrent pas encore plusieurs workers/concurrence/enfants détachés dans le vrai chemin RPC, ni arrêt du gestionnaire utilisateur/session.
- Le vocabulaire historique « scope/launcher » des gates doit être réconcilié avec l'architecture ADR-0010 actuelle : unité propriétaire `.service` par génération et unité worker `.service` par worker. Ne pas considérer les anciennes probes `.scope` comme preuve suffisante.
- Décision : AUD-02 ouvert; C9/C10 partiellement démontrés, toujours ouverts. Les audits AUD-04, AUD-05 et AUD-06 restent séparés et à examiner en lecture seule.
- PR #12 demeure draft/open/unmerged; `main` non modifiée; aucune acceptation production ADR-007/T-008.


## Passation — AUD-04 à AUD-06 (23 décembre 2026)

- Baseline auditée : `5de9c202f1bf2a4f539d52a91c210044d9ce2112`; CI de la baseline documentaire run `51409644074`, **success 4/4**.
- **AUD-04 clôturé pour le prototype ciblé** : la probe WSL2 C1-C-07 couvre launcher → daemon → RPC → `Supervisor.spawn()` → worker systemd; un worker par génération, arrêt normal et SIGKILL daemon, PID absent et cgroup vide. Cela ne ferme pas AUD-02 ni C9/C10.
- **AUD-05 partiel / ouvert** : `BindsTo`/`After` et la terminaison du worker après SIGKILL du daemon réel sont prouvés. Le processus client `SystemdSupervisorLauncher` n'est pas lié automatiquement à la durée de vie du service; seul `handle.stop()` déclenche l'arrêt explicite. Le cas de disparition brutale du client et la récupération du daemon restant sont à spécifier/tester.
- **AUD-06 clôturé dans le prototype** : `WorkerBackend` découple `Supervisor.spawn()`; le backend Popen conserve `confine.launch_confined()`, le backend systemd retourne `SystemdServiceWorkerLifecycle` sans utiliser le PID Popen comme identité worker.
- Matrice actuelle : AUD-01 fermé avec portée; AUD-02 ouvert; AUD-03 fermé avec portée; AUD-04 fermé avec portée; AUD-05 partiel/ouvert; AUD-06 fermé dans le prototype. C9/C10 restent ouverts pour la politique de disparition client/manager et les tests multi-workers/concurrence/descendants détachés dans le vrai chemin RPC.
- Aucun changement code; PR #12 draft/open/unmerged; `main` inchangée; aucune acceptation globale de production.

## Erratum — revalidation runtime après changements d'identité (23 décembre 2026)

La preuve WSL2 C1-C-07 sur `abdc69ae7de2ee33e7086cd3a068205bf65d8986` précède les commits fonctionnels `43dbbb64607f1158f4a60f70ade0001a424ec7d9` et `7d94a71a8f5780faf0a20c9c1d9e77e5f0dac354`, qui renforcent l'identité WorkerHandle/MainPID et les métadonnées du DTO RPC. Le code `37db6933e645548720fd5ec3e574ca2223025ca5` a passé Ruff, 79 tests ciblés sous WSL2 et CI 4/4, mais la sonde runtime systemd complète n'a pas été rejouée après ces changements. Les commits documentaires `d8ab650`, `5de9c20` et `a711edf` ne changent pas le code runtime.

**Décision rectifiée : AUD-04 partiel/ouvert**, **AUD-05 partiel/ouvert**, en attente de revalidation de la chaîne runtime actuelle; la perte du client launcher reste à spécifier/tester. AUD-06 reste clôturé seulement au niveau séparation de backend dans le prototype. C9/C10 restent ouverts. Aucun résultat runtime courant n'est revendiqué.


## Clarification — preuve runtime identité renforcée déjà exécutée (23 décembre 2026)

La note précédente avait omis la clôture WSL2 AUD-01/C1-C-01. Celle-ci documente une exécution réelle de systemd_supervisor_runtime_probe sur le code 7d94a71a8f5780faf0a20c9c1d9e77e5f0dac354, après les commits de liaison d'identité WorkerHandle/MainPID/DTO. Résultat : result=success, cleanup_errors=[ ]; arrêt normal et SIGKILL du daemon; worker absent, unité inactive/dead et cgroup vide. CI sur ce code : 51398677521, success 4/4.

Le compare 7d94a71...37db693 montre ensuite uniquement des modifications code de la sonde MemoryMax et des tests du watchdog; le chemin de lancement worker systemd n'a pas changé. Le test WSL2/CI watchdog sur 37db693 complète ces preuves sans exiger une nouvelle sonde runtime C1-C-07 pour ces seuls changements.

Statut rétabli : AUD-04 clôturé avec portée limitée; AUD-05 partiel/ouvert pour la disparition du client launcher et la récupération d'une génération abandonnée; AUD-06 clôturé dans le prototype. C9/C10 demeurent ouverts pour les scénarios multi-workers/concurrence/descendants détachés du vrai worker et arrêt gestionnaire/session. Aucun résultat runtime supplémentaire n'est revendiqué.


## Passation — AUD-07 / délai RPC et C9-C10 (23 décembre 2026)

- Baseline : `7cc58d8752078e5e01db5f173b97d3e0dbc96ff7`; CI de cette baseline `51411234278`, success 4/4.
- Finding statique confirmé : `SupervisorDaemon.serve_forever()` passe 0,5 s à `UnixSupervisorRpcServer.serve_once(timeout=...)`; `serve_once` crée l'échéance avant accept et la réutilise après l'exécution du handler pour envoyer la réponse. Le dispatcher est synchrone; `spawn_worker` appelle le backend systemd qui peut attendre 15 s pour readiness.
- Conséquence : au-delà de 0,5 s, l'effet de bord du spawn peut être exécuté mais la réponse ne peut plus être envoyée. Le client a un budget par défaut de 5 s; il peut expirer lui aussi, sans résultat et sans connaître le request_id généré en interne. Risque de worker non reconnu côté appelant et de doublon en cas de nouvel identifiant.
- Les tests actuels vérifient les timeouts d'attente d'accept et l'idempotence unitaire, mais pas le handler lent, le spawn retardé, ni plusieurs clients connectés simultanément.
- **AUD-07 P1 ouvert.** Corriger séparément le timeout d'accept/poll et le budget de transaction RPC; aligner client/serveur avec startup/cleanup; préserver le request_id sur retry; tester le chemin réel et le non-doublonnage.
- Les tests multi-workers/concurrence C9/C10 restent à faire après correction du contrat RPC. Ne pas changer le code pendant la tranche d'audit read-only.
- PR #12 draft/open/unmerged; `main` inchangée; Windows Job Object préservé; aucune acceptation production ADR-007/T-008.



## Passation — AUD-08 et couverture C9/C10 (23 décembre 2026)

- Baseline auditée : `81af7cd3073b9db2d295806852d6531f01c47ae3`; CI `51412291408`, success 4/4.
- **AUD-08 P2 ouvert :** `systemd_controller_runtime_probe.py:280-290`, `systemd_readiness_runtime_probe.py:244-254` et `systemd_worker_sigkill_runtime_probe.py:261-271` appellent `SystemdWorkerController.start_worker()` sans `supervisor_identity`, `working_directory` ni `log_path`, obligatoires depuis l'API actuelle (`systemd_controller.py:445-460`). Les statuts WSL2 AVAILABLE documentés concernent des versions historiques (dont `2be0cfd`); ces probes ne sont pas exécutées par la CI standard.
- **Descendant du vrai worker :** `worker.py` conserve un hook de test `--spawn-child-first`, mais l'option n'est pas présente dans le schéma RPC et le dispatcher ne la transmet pas. La probe détachée synthétique n'exerce donc pas ce chemin.
- **C9/C10 :** un worker par génération est prouvé via le vrai daemon/RPC sur `7d94a71`; multi-workers/enfants détachés ont une ancienne preuve synthétique au niveau contrôleur, qui doit être actualisée. Pas de preuve end-to-end multi-workers/concurrence, de deux générations simultanées, d'arrêt du gestionnaire user/session ou de perte/récupération du client launcher.
- Séquencement : corriger AUD-07 avant concurrence; actualiser AUD-08 et ajouter des garde-fous AST; construire une probe intégrée multi-workers sur le vrai daemon/RPC et un mécanisme contrôlé pour le descendant réel; tester session/manager et récupération; seulement ensuite reconsidérer C9/C10/AUD-05.
- Aucun code changé; PR #12 draft/open/unmerged; main inchangée; aucune acceptation production ADR-007/T-008.



## Clôture partielle — AUD-07 / budgets RPC (23 décembre 2026)

- Commit code final : `60df9c24f6ddc30ba35352a972be6b6b74af2f45`, basé sur la baseline `cf9ff2f98cda15ee5e88f555586638108502fc45`.
- Le poll socket (0,5 s) est indépendant de la transaction. Les délais par défaut côté client et serveur sont calculés par opération : `spawn_worker=30 s`, `kill_worker=15 s`, `wait_all=timeout_s + 5 s`; les opérations simples gardent le délai par défaut.
- Tests WSL2 sur le SHA exact : Ruff format (173 fichiers), Ruff check et **22 tests ciblés** (`test_supervisor_ipc.py`, `test_supervisor_daemon.py`) réussis.
- CI run `51415741959` sur ce SHA : **success 4/4** (Ubuntu, Windows, Linux parent-death, PostgreSQL).
- Pour un retry de spawn, l'appelant doit réutiliser explicitement le même `request_id`; le dispatcher met en cache le DTO et refuse les identifiants réutilisés avec des arguments différents. Pas de retry automatique.
- **AUD-07 corrigé avec portée limitée** pour les transactions individuelles/séquentielles. Les multiples clients simultanés, la latence d'attente dans la file, les multi-workers réels via RPC et la preuve runtime retardée sur systemd restent non démontrés; ne pas fermer C9/C10.
- PR #12 reste draft/open/unmerged; `main` inchangée au SHA `339f0598287432ad65ba05babea389a684a764b3`; Windows Job Object et backend Popen par défaut préservés; ADR-007/T-008 non accepté globalement en production.
- **Prochaine correction : AUD-08** — corriger les appels des trois probes runtime à la signature actuelle de `SystemdWorkerController.start_worker()`, ajouter un test de contrat et planifier leur exécution WSL2.

## Passation — AUD-08 / unités systemd déchargées (23 décembre 2026)

- Baseline code : `6788344b79a33b24f2ab51509d7a6ecabbc79cfc`. Le diagnostic WSL2 a confirmé que `systemctl show` retourne `exit=0` pour une unité déchargée, avec `LoadState=not-found` et propriétés par défaut (`ExecMainCode=0`, PID nul, cgroup vide).
- Défaut : `SystemdServiceWorkerLifecycle._properties()` ne demandait pas LoadState; `_properties_or_gone()` ne reconnaissait l'unité disparue qu'après un échec de commande. Les probes confondaient aussi attente du code de sortie et preuve de nettoyage en appelant `wait()`.
- Lot publié : interrogation/validation LoadState et confirmation cgroup absent; `wait()` garde le statut de sortie indisponible distinct; les trois probes utilisent `wait_for_empty()` et vérifient ensuite les PID/unités.
- Tests ajoutés/mis à jour dans `benchmarks/s2_executions/tests/test_systemd_lifecycle.py` pour reproduire précisément le retour réussi `LoadState=not-found`, préserver le refus si le cgroup existe et conserver l'erreur lorsque le code de sortie est inconnu.
- Résultats Ruff, tests WSL2, CI et nouvelle exécution des trois probes : **en attente de validation utilisateur**. Ne pas fermer AUD-08 avant résultat `status=AVAILABLE` et assertions complètes sur le SHA exact.
- PR #12 reste draft/open/unmerged; aucun merge; `main` inchangée; aucune acceptation globale de production ADR-007/T-008.

### Erratum — première validation du lot AUD-08 (23 décembre 2026)

- Sur `edced3e28854112ff97f37f93948dae48936a969`, Ruff format a signalé un test non formaté; Ruff check a réussi. Les tests ciblés ont donné 52 passés / 3 échoués.
- Les trois échecs partageaient une cause de double : `tests/test_systemd_controller.py::FakeRunner` renvoyait seulement trois propriétés dans une réponse Lifecycle, malgré la demande d'un snapshot complet incluant LoadState.
- Le double est ajusté pour retourner un instantané complet lors de la requête combinée et une seule propriété lors d'une requête LoadState seule. Le formatage du nouveau test lifecycle est corrigé.
- Rejouer Ruff et les 2 modules ciblés sur le nouveau SHA avant toute probe runtime; CI en attente.

### Correction Ruff — AUD-08 (23 décembre 2026)

- CI run `51423413818` : Ubuntu et Windows ont échoué à l'étape Format sur la même ligne de `test_systemd_lifecycle.py:282`; PostgreSQL et Linux parent-death ont réussi.
- Correction limitée : l'appel `pytest.raises(SystemdExitStatusUnavailableError, ...)` est remis sur une seule ligne conformément à la sortie Ruff.
- Attendre la nouvelle validation locale et la CI complète avant de relancer les probes runtime.

### Résultat final — AUD-08 / probes runtime WSL2 (23 décembre 2026)

- SHA de code testé : 025cb7ed9bf800eb2ad55ccde154293447c84891.
- WSL2 : Ruff format check OK (175 fichiers), Ruff check OK, **55 tests ciblés passés**.
- CI de ce SHA : run 51423872155, **success 4/4** (Ubuntu, Windows, PostgreSQL integration, Linux parent-death).
- Les trois probes runtime retournent status=AVAILABLE :
  - **Readiness :** authentification réussie, SO_PEERCRED correspond au MainPID, worker et superviseur arrêtés.
  - **Contrôleur :** workers A/B isolés dans des cgroups distincts; A arrêté indépendamment; B survit; SIGKILL du superviseur supprime B et son enfant.
  - **SIGKILL worker :** A et son enfant disparaissent, B survit; remplacement dans un cgroup distinct puis arrêté; arrêt normal du superviseur supprime B et son enfant.
- **AUD-08 : corrigé et validé pour ces trois scénarios WSL2 avec le user-manager systemd.** Cette clôture est limitée aux comportements exercés par ces probes.
- C9/C10 et les scénarios non exercés (session/user-manager, concurrence multi-clients et descendants réels via daemon/RPC) restent ouverts. Aucune acceptation production T-008/ADR-007 n'est prononcée.
- PR #12 reste draft/open/unmerged; main inchangée (339f0598287432ad65ba05babea389a684a764b3). Le nouveau commit documentaire doit recevoir sa propre CI.

## Réactualisation read-only — AUD-02 (23 décembre 2026)

- HEAD examiné : 421aa906a1381f204c717f10712169c151fd1073. La CLI `sensoriq` expose seulement `info` et `serve`; le wheel n'inclut pas `benchmarks/s2_executions`; le launcher lance encore `python -m benchmarks.s2_executions.supervisor_daemon`.
- `psutil` est une dépendance dev alors qu'il est importé au niveau module par Supervisor et worker. La tâche DuckDB utilise un import dynamique et exige une dépendance runtime si elle est activée.
- L'API `serve` ne crée pas de file d'exécution et ne pilote pas le daemon. Ne pas démarrer le daemon implicitement tant que la soumission des travaux et le lien entre bases ne sont pas spécifiés.
- **AUD-02 reste ouvert (P1).** Correction à traiter en lot : extraire le runtime vers `src/sensoriq/execution`, définir les extras/dépendances runtime, ajouter une commande CLI explicite avec politique de persistance/récupération et tests d'installation wheel + runtime WSL2.
- Aucun code applicatif ni main modifié dans cette revue read-only.
## AUD-02 — lot 1 livré : extraction du runtime (23 décembre 2026)

- Runtime produit : src/sensoriq/execution/, 28 modules plus package initializer; aliases de compatibilité sous benchmarks/s2_executions/.
- Entry points worker/daemon, dépendance runtime psutil et racines de travail basées sur le paquet installé.
- Probes et scénarios restent dans benchmarks; leur racine du dépôt est définie par le module benchmark lui-même.
- CI sur HEAD 6c716322bc751bb755f5f94efaa1bb8241fe1987 : run 51432592900, success 4/4 (Ubuntu, Windows, PostgreSQL, Linux parent-death).
- **AUD-02 reste ouvert** : commande CLI de gestion, persistance/récupération et reconnexion daemon, contrat de soumission API/file et inspection de l’archive wheel installée restent à exécuter.
- Aucun merge; main inchangée; aucune acceptation production ADR-007/T-008.

## Revalidation WSL2 — lot 1 AUD-02 (23 décembre 2026)

- Dépôt local synchronisé sur `af6596800c0b41b07e8bee7466d9c85ddb56cd8a`, arbre propre.
- Ruff format : **205 fichiers déjà formatés**; Ruff check : **OK**; mypy : **OK, 69 fichiers**.
- Tests ciblés : **539 passed, 4 skipped, 2 failed**. Les deux échecs sont dus à un fixture SQL utilisant `10_000` et `6_000`, non acceptés comme littéraux numériques par SQLite dans le WSL2. Les valeurs du fixture sont ramenées à `10000` et `6000` dans le correctif de portabilité; aucune logique runtime n'est modifiée.
- Wheel : `uv build --wheel` réussi. Son contenu n'est pas encore validé : la tentative d'inspection avec `python` s'est arrêtée car cette commande n'est pas installée. Utiliser `uv run python`.
- CI du SHA précédent `af659680`, run `51433263894` : **success 4/4**; nouvelle CI attendue après le présent lot.
- **AUD-02 ouvert (P1)** jusqu'à rerun local vert, inspection ZIP du wheel et validations d'intégration ultérieures. PR #12 reste draft/open/unmerged; `main` inchangée; aucune acceptation production.

## Validation locale finale — AUD-02 lot 1 (23 décembre 2026)

- HEAD WSL2 validé : 51d3c4c09751007e1d0cda34ce85a27ff9fabeef; branche locale propre après synchronisation.
- Ruff format : **205 fichiers**; Ruff check : **OK**; mypy : **OK, 69 fichiers**.
- Tests ciblés runtime/packaging : **541 passed, 4 skipped, 0 failed**. Le défaut de fixture SQLite (10_000/6_000) a été corrigé en littéraux SQL portables (10000/6000).
- Wheel construit et inspecté : dist/sensoriq-0.0.0-py3-none-any.whl. Modules sensoriq.execution requis présents, aucun package benchmarks/ distribué, psutil déclaré dans les métadonnées runtime.
- CI du même SHA : run **51437582808**, **success 4/4** (Ubuntu, Windows, PostgreSQL, Linux parent-death).
- **Lot 1 AUD-02 validé** pour l'extraction et le packaging du runtime. **AUD-02 global reste P1/ouvert** : gestion CLI du daemon, persistance/récupération et reconnexion des générations, contrat API/file de travaux à définir et implémenter.
- PR #12 demeure draft, ouverte et non fusionnée; main inchangée. Aucune acceptation globale de production ADR-007/T-008.

## AUD-02 — lot 2 : commandes Supervisor (implémentation, validation en attente)

- CLI ajoutée : sensoriq supervisor start, sensoriq supervisor status et sensoriq supervisor stop. Ce plan de contrôle est explicitement Linux + systemd utilisateur.
- L'état durable de la génération est conservé dans une base SQLite dédiée au profil utilisateur, séparée de meta.db et de la file d'exécution. Permissions POSIX visées : dossier 0700, base 0600.
- Le slot unique est réservé avec une transaction SQLite immédiate avant de créer l'unité systemd. Un état starting/running/stopping bloque un second démarrage.
- start peut se reconnecter à une génération existante si systemd, l'identité MainPID/cgroup et le ping RPC correspondent. Un état injoignable n'est jamais remplacé automatiquement.
- stop exige une confirmation de l'arrêt systemd et de la disparition/vidange du cgroup avant de marquer l'état stopped; lorsque RPC est indisponible, le fallback cible uniquement l'unité dérivée du UUID de génération.
- Le chemin Popen/Job Object reste inchangé sur Windows. sensoriq serve ne démarre pas le daemon. L'interface API de soumission vers la file reste hors périmètre.
- Tests unitaires store/CLI/launcher ajoutés; CI et exécution WSL2 du nouveau SHA restent à effectuer. En cas d'échec de démarrage ou d'arrêt, conserver l'enregistrement et ne pas forcer sa suppression.
- AUD-02 global reste P1/ouvert jusqu'à validation complète du lot 2 et définition du contrat API/file. Aucun merge ni acceptation production.

## AUD-02 lot 2 — CI et correction de format

- CI run 51447340406 sur le commit d'implémentation ed1735ef395d720ce8514e4fc2fb2cb7365ee509 : Ubuntu et Windows se sont arrêtés à Ruff format --check (quatre fichiers non formatés); Ruff check, mypy et pytest n'ont pas tourné dans ces jobs.
- PostgreSQL integration et diagnostic Linux parent-death : réussis.
- Correction de formatage pure, commit 66fb29f5519b3e8ff0938fd720df50ada92428a5. Le nouveau HEAD doit encore passer les vérifications locales WSL2 et CI avant validation du lot.

## AUD-02 lot 2 — correction Ruff et garde de transitions (23 décembre 2026)

- Le run CI 51448151603 sur a78e5a7 a franchi Ruff format, mais les deux jobs Ubuntu/Windows ont échoué à Ruff check. PostgreSQL et diagnostic Linux parent-death ont réussi.
- Correction des règles S608/E501/PT018/I001 : requêtes SQL statiques avec valeurs liées, message CLI formaté, assertions détaillées, imports nettoyés. Aucune suppression de règle Ruff.
- Le store valide maintenant les phases précédentes dans la même transaction BEGIN IMMEDIATE avant toute mise à jour; une génération arrêtée ne peut pas redevenir running.
- Les connexions SQLite sont explicitement fermées. Nouvelle validation WSL2 et CI du HEAD corrigé encore à faire.
- AUD-02 reste ouvert P1; pas de merge et pas d'acceptation production.

## AUD-02 lot 2 — correction mypy du test CLI

- Run 51449889174 : Ruff format/check passés; mypy a signalé un accès non exporté à sys via le module CLI dans le test. Le monkeypatch utilise maintenant directement sys.platform.
- Ce changement ne modifie pas le comportement produit. Le nouveau HEAD doit encore passer mypy, pytest, Windows et CI complète.

## AUD-02 lot 2 — attente de chemin portable dans le test d'état

- CI run 51450206029 : Ubuntu, PostgreSQL et diagnostic Linux parent-death réussis. Windows : 62 tests réussis, 4 ignorés, 1 échec dû à des chemins POSIX figés dans les attentes du test de persistance.
- Les assertions runtime_dir/database_path/workdir sont adaptées à Path.absolute() sur la plateforme testée. Le comportement du produit n'est pas modifié.
- Nouveau HEAD à revalider sous Windows, Ubuntu et WSL2.

## État lot 2 AUD-02 — CI verte, WSL2 runtime à faire

- HEAD code : 48da7e5e46f5b895e9c58f2e4dc14d4285ef2b05; run CI **51450658763, success 4/4**.
- Ubuntu : 65 tests généraux passés / 2 ignorés; T-008 S2 : 541 passés / 4 ignorés.
- Windows : 63 tests généraux passés / 4 ignorés; T-008 S2 : 451 passés / 94 ignorés. Ruff format/check, mypy et contrats d'architecture réussis sur les deux OS.
- PostgreSQL integration et diagnostic Linux parent-death réussis.
- La CLI durable est implémentée et couverte par des tests unitaires : start/status/stop, persistance SQLite, reconnexion/authentification RPC, refus d'un double lancement, transitions validées, fallback d'arrêt vérifié.
- **Prochaine gate** : validation locale dans WSL2 avec systemd utilisateur : état initial, démarrage CLI, statut après nouvelle invocation, arrêt authentifié, confirmation finale stopped/cgroup vide. Ne pas démarrer une nouvelle génération si l'état initial est unresolved.
- AUD-02 reste P1/ouvert jusqu'à cette preuve WSL2 et jusqu'à la définition/implémentation du contrat API/file. sensoriq serve ne lance pas le daemon; aucun merge ni acceptation production.

## AUD-02 lot 2 — correction des garde-fous de reconnexion (23 décembre 2026)

- Le plan de contrôle durable est présent et sa matrice CI est verte sur 48da7e5e46f5b895e9c58f2e4dc14d4285ef2b05 (run 51450658763, 4/4).
- Revue supplémentaire : comparaison de l'identité persistée avec le MainPID/ControlGroup authentifiés; reconnexion sans dépendance à XDG_RUNTIME_DIR du nouveau shell; validations locales et création des dossiers avant réservation durable.
- Le correctif ajoute aussi des invariants à la lecture du store : MainPID et ControlGroup sont toujours définis ensemble, une phase running doit les posséder, une phase starting ne doit pas en posséder.
- Tests de non-écrasement d'identité, de prévalidation sans état bloquant et de reconnexion sans XDG_RUNTIME_DIR ajoutés. Le nouveau commit doit encore passer Ruff, mypy, pytest, CI et validation WSL2 avec systemd.
- Aucun démarrage implicite du daemon par sensoriq serve. PR #12 reste draft/open/unmerged; main inchangée. AUD-02 global reste P1/ouvert; aucune acceptation de production.

## AUD-02 lot 2 — diagnostic du store

- La validation CI du HEAD d65ac50b a passé formatage, Ruff, mypy et contrats d'architecture. Les tests ont isolé un seul mismatch entre le texte d'erreur produit pour une phase running sans identité et le texte attendu par le test.
- Le message est rendu explicite (« identité persistée manquante »); aucune logique de phase ni de transition n'est changée. Nouvelle CI requise avant la validation WSL2.

## AUD-02 lot 2 — CI multiplateforme finale (23 décembre 2026)

- HEAD code validé : 8772d48aad61cc7f9e4cf4a5b0660523710540e8; run 51453400275 : **success 4/4**.
- Ubuntu : 68 tests généraux passés / 2 ignorés; T-008 S2 : 541 passés / 4 ignorés.
- Windows : 66 tests généraux passés / 4 ignorés; T-008 S2 : 451 passés / 94 ignorés.
- Ruff format (207 fichiers), Ruff check, mypy (71 fichiers) et les 4 contrats d'architecture : réussis sur Ubuntu et Windows. PostgreSQL integration et diagnostic Linux parent-death réussis.
- Le plan de contrôle durable protège désormais l'identité MainPID/ControlGroup persistée avant start/status/stop, vérifie les invariants du store et effectue la validation des options/runtime avant la réservation durable. Une reconnexion réutilise le runtime_dir enregistré.
- **Lot 2 validé CI uniquement.** La preuve WSL2/systemd reste à effectuer : start réel, seconde invocation start (reattachment), status, stop, état stopped et cgroup vidé.
- AUD-02 global reste P1/ouvert jusqu'à cette preuve et au contrat d'intégration API/file. sensoriq serve ne démarre pas le daemon; aucune fusion et aucune acceptation production.
