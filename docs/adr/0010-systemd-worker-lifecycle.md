# ADR-0010 — Intégration systemd du cycle de vie des workers T-008 S2

- **Statut :** décision d'architecture retenue; backend systemd implémenté et validé partiellement dans le prototype `benchmarks/s2_executions/`. L'intégration au produit distribué et l'acceptation globale en production restent non acquises (voir « État consolidé au 23 décembre 2026 »).
- **Date de révision :** 15 décembre 2026.
- **Portée :** Linux avec systemd utilisateur et cgroup v2.
- **Référence normative :** `docs/T008_SYSTEMD_BACKEND_CONTRACT.md`.
- **Compatibilité :** Windows Job Object préservé; POSIX process-group reste un profil distinct et de niveau de confinement inférieur.

## Décision

Le modèle de production retenu est constitué d'un superviseur hébergé dans une unité systemd utilisateur persistante et d'une unité **`.service` transitoire par worker**. Le modèle précédent fondé sur `systemd-run --scope` et un launcher client est abandonné pour cette intégration : il introduisait une distinction launcher/worker et une propriété du scope plus difficile à prouver, alors que le contrat service fournit un `MainPID`, un `ControlGroup` et un cycle de vie géré par systemd.

Chaque worker doit être créé avec :
- un nom d'unité unique, construit à partir de la génération du superviseur et de l'UUID du worker;
- `Type=exec`, `Restart=no` et `KillMode=control-group`;
- `BindsTo=<unité exacte du superviseur>` et `After=<unité exacte du superviseur>`;
- `MemoryMax=<limite attendue>` lorsque la limite est configurée.

Le processus worker est le `MainPID` de son unité. Le PID du client `systemd-run` n'est jamais exposé comme PID worker et ne sert pas à déterminer son état.

## Propriété et identité

- Une génération du superviseur possède une unité systemd distincte et stable.
- Chaque worker possède un UUID technique, un nom d'unité distinct, un `MainPID`, un `ControlGroup` et un état systemd.
- Les noms d'unité ne sont jamais dérivés du libellé libre fourni par l'utilisateur.
- Un worker n'est déclaré prêt qu'après validation des propriétés systemd, de son PID réel et de son appartenance au cgroup exact.

## Séquence de démarrage fail-closed

1. Vérifier le gestionnaire systemd utilisateur et les prérequis cgroup v2.
2. Générer l'identité worker et le nom d'unité uniques.
3. Créer l'unité `.service` avec une liste d'arguments contrôlée, sans shell.
4. Attendre que systemd rapporte une unité démarrée; lire les propriétés par nom.
5. Vérifier `MainPID`, `ActiveState`, `SubState`, `ControlGroup`, `KillMode`, `MemoryMax`, `BindsTo` et `After`.
6. Vérifier dans `/proc/<MainPID>/cgroup` que le vrai worker appartient au cgroup annoncé; vérifier aussi `memory.max` et la séparation du cgroup superviseur.
7. Accepter le canal readiness authentifié et à usage unique; confirmer que son PID et son UUID correspondent à l'unité et au worker attendus.
8. Seulement après ces contrôles, publier le handle au superviseur.

Tout échec après création possible de l'unité déclenche un arrêt explicite, une attente bornée de l'état terminal et une vérification de nettoyage. Aucun handle partiellement confiné ne doit être retourné.

## Contrat de cycle de vie

Le superviseur utilise une abstraction sémantique commune : identité, PID worker, état vivant, attente avec timeout, terminaison, lecture mémoire et fermeture. Le backend systemd agit sur l'unité; le backend Windows conserve Popen + Job Object. `close()` ne doit jamais oublier une unité encore active.

Sous Linux systemd, `alive()` et `wait()` se fondent sur l'état de l'unité, pas sur le PID du client. `terminate()` arrête l'unité entière et attend l'état terminal. `memory.current` et `memory.max` du cgroup validé sont la source des mesures de confinement; RSS psutil peut rester une métrique diagnostique distincte.

Le mécanisme `PR_SET_PDEATHSIG` ne remplace pas la dépendance systemd. Son éventuelle conservation comme défense en profondeur doit être explicitement décidée et testée; ne pas activer implicitement `--die-with-parent` pour le nouveau profil.

## Tests bloquants avant raccordement à Supervisor.spawn()

- Tests unitaires déterministes du parseur, du handle et des transitions.
- Tests simulés des échecs de création, readiness, timeout, arrêt et nettoyage.
- Tests runtime réels : arrêt normal et SIGKILL du superviseur; arrêt worker; descendant détaché; plusieurs workers; création concurrente; générations successives; arrêt du gestionnaire utilisateur; application effective de MemoryMax.
- Vérification que la mort d'un superviseur arrête tous les workers liés, sans affecter une autre génération.
- Régression Windows démontrant le maintien du rattachement Job Object avant reprise et du kill-on-close.
- CI Linux, Windows et PostgreSQL verte sur le dernier commit.

Les probes WSL2 existants valident le prototype de dépendance systemd et certains scénarios à worker unique. Ils ne prouvent pas encore l'intégration de production, les scénarios multi-workers ni le watchdog cgroup.

## Décision de migration

Le prototype `systemd_scope_bootstrap.py` et les expériences `.scope` restent des artefacts de diagnostic; ils ne sont pas le backend retenu et ne doivent pas être raccordés à `Supervisor.spawn()` tels quels. Le contrat de référence est le backend `.service` décrit dans `T008_SYSTEMD_BACKEND_CONTRACT.md`.

Aucun changement du chemin Windows n'est autorisé dans cette migration. Le profil POSIX par PGID, s'il est conservé, doit être clairement identifié comme solution de compatibilité et ne pas revendiquer l'équivalence cgroup.

**État historique au 20 décembre 2026 :** abstraction `WorkerLifecycle` et parseur ajoutés; le backend systemd n'était pas encore branché au `Supervisor`. Cette situation a évolué dans le prototype par les lots C1-C-01 à C1-C-07 des 23 décembre 2026; voir l'état consolidé ci-dessous. L'intégration au produit distribué et l'acceptation production restent distinctes.


## Revue d'implémentation — C1-A/B/C (20 décembre 2026)

C1-A (contrat de lifecycle) et C1-B (readiness authentifiée avant publication du handle du contrôleur) sont implémentés dans le prototype et validés par le run CI 50649940752 sur le commit 102bcad6a626e3d99bf7ef0d8546cd81d1bee919, succès 4/4. Cela ne démontre pas l'intégration de production dans Supervisor.spawn().

L'audit C1-C a identifié le dernier blocage d'identité à traiter avant le backend : l'unité superviseur donnée au contrôleur n'est pas encore liée au MainPID et au cgroup du processus qui exécute réellement Supervisor. Supervisor ne possède pas encore d'identifiant de génération durable ; WorkerHandle ne transporte pas generation_id/unit_name ; le readiness payload ne transporte pas explicitement la génération. Les probes actuelles utilisent des processus superviseurs de démonstration.

Le contrat reste : le processus moteur Supervisor doit être le MainPID d'une unité propriétaire stable par génération, ou être contrôlé par une architecture hôte/IPC explicitement conçue. Le modèle recommandé est un daemon Supervisor autonome par génération avec IPC local authentifié. C1-C doit d'abord implémenter cette topologie et son identité vérifiable ; le branchement de Supervisor.spawn() reste interdit jusque-là.

Le backend Windows Popen/Job Object demeure inchangé. C1-D, C9 et C10 restent ouverts.


## Revue read-only C1-D — daemon propriétaire et IPC (22 décembre 2026)

Cette revue confirme que le modèle ADR est retenu mais pas encore implémenté.

- `Supervisor` s'exécute actuellement dans le processus appelant. `Supervisor.spawn()` lance directement un processus via `confine.launch_confined()` et construit `PopenWorkerLifecycle` ; il n'existe pas encore de `SupervisorDaemon` en tant que MainPID d'une unité propriétaire par génération.
- `SystemdWorkerController.start_worker()` et `SystemdServiceWorkerLifecycle` sont autonomes. Le lifecycle systemd satisfait déjà structurellement le protocole `WorkerLifecycle`, mais `Supervisor.spawn()` ne permet pas encore d'injecter un launcher systemd.
- Le worker réel `benchmarks.s2_executions.worker.main()` ne transmet pas readiness v3 : le `Heartbeat.ready_event` protège le démarrage d'une tâche après un claim et n'est pas le handshake readiness du système. Les probes systemd du spike lancent des workers synthétiques.
- Le canal contrôleur retenu est une socket Unix par génération, sous `$XDG_RUNTIME_DIR/sensoriq/<generation_id>/`, permissions privées 0700/0600, framing JSON strict et borné, version + generation_id + request_id + opération/arguments typés. `SO_PEERCRED` valide les pairs ; côté client le PID du pair serveur doit correspondre au MainPID de l'unité. Limite de sécurité : les credentials Unix ne séparent pas deux processus du même UID.
- Les appels distants ne transportent pas les instances `WorkerHandle`. Le protocole renvoie des DTO ; `spawn_worker` est idempotent via `request_id`; `kill_worker`, `wait_all`, `list_workers/stats` et `shutdown` sont les opérations initiales.
- Le daemon possède le `Supervisor` réel ; son backend de lancement sera injectable. Popen reste le backend par défaut (Windows Job Object inchangé), et le backend systemd utilise `SystemdWorkerController`/`SystemdServiceWorkerLifecycle` avec handle lié à generation_id, worker_uuid et unit_name.
- Le vrai `worker.py` devra envoyer une trame readiness v3 unique après préinitialisation/DB/gouverneur/mesure RSS et avant le premier `store.claim()`. Le token est transmis par fichier privé/canal sûr, pas en clair dans argv.
- Tests bloquants : socket/auth/idempotence ; readiness du vrai worker ; WSL2 systemd réel pour MainPID, BindsTo, cgroup, mémoire, SIGKILL et isolation entre générations ; CI Windows pour préserver Job Object.

**Décision de séquencement :** implémenter d'abord le daemon + IPC et prouver son identité propriétaire ; ensuite le launcher systemd + readiness du vrai worker ; enfin les probes/runtime WSL2. Aucun branchement direct de `Supervisor.spawn()` avant ces gates.

## Revue d'implémentation C1-E — inspection distante de l'identité Supervisor (22 décembre 2026)

La découverte distante d'identité est désormais implémentée au niveau composant, sans prétendre que le daemon propriétaire est déjà déployé.

- `inspect_supervisor_identity()` interroge l'unité systemd utilisateur canonique et valide `MainPID`, `ActiveState=active`, `SubState=running` et `ControlGroup`.
- L'UID effectif, le cgroup v2 unifié et l'heure de démarrage du MainPID sont lus dans `/proc`; le cgroup doit correspondre au `ControlGroup` systemd.
- Après cette lecture, systemd est interrogé une deuxième fois et les propriétés doivent être identiques ; `/proc` est relu et le snapshot doit rester identique. Cette double confirmation ferme la course de changement de propriétés/PID pendant l'inspection.
- `verify_supervisor_process_identity()` permet une revalidation du processus attendu. Le client IPC vérifie SO_PEERCRED PID/UID puis revalide le snapshot avant d'émettre la requête.
- CI `51188598098` sur le SHA `1ffb49d1f5955f67df14cf9c2e7a269f5b3fdc2f` : succès 4/4. Windows T-008 399/52, Ubuntu 447/4, PostgreSQL 11/1/3 deselected, diagnostic Linux parent-death réussi.

**Limites non levées :** les tests d'inspection utilisent un faux systemctl et un `/proc` synthétique. Aucun daemon n'est encore MainPID d'une unité propriétaire réelle ; l'IPC n'est pas dispatché vers une instance Supervisor persistante ; aucun raccordement à `Supervisor.spawn()` ; readiness v3 du vrai worker non intégrée ; probes runtime WSL2 encore requises. Le chemin Popen/Windows Job Object reste le backend actuel.

**Suite :** implémenter un daemon persistant par génération, le bootstrap systemd et un dispatcher IPC strict/idempotent ; valider la propriété réelle du MainPID ; puis intégrer le backend systemd au Supervisor et le handshake du worker. Aucun branchement direct de `Supervisor.spawn()` avant ces gates.

## État de l'implémentation C1-E — daemon propriétaire et dispatch RPC (22 décembre 2026)

- Le code `benchmarks/s2_executions/supervisor_daemon.py` ajoute un processus serveur par génération. Il refuse de démarrer si le processus courant n'est pas le MainPID de l'unité systemd canonique de `generation_id` ou si l'UID diffère.
- Le daemon possède une instance `Supervisor`, démarre le monitor, ouvre le socket Unix génération-aware et relie le serveur au dispatcher RPC. Le shutdown est déclenché par RPC ou SIGTERM/SIGINT, puis socket et Supervisor sont nettoyés.
- Le dispatcher expose les opérations RPC prévues et rend `spawn_worker` idempotent via `request_id`. Les tests valident la génération, le MainPID, le shutdown et le nettoyage à l'aide de fakes.
- SQLite : `release_owner()` et `ResourceLease.release()` utilisent désormais un retry borné des erreurs `SQLITE_BUSY`/`SQLITE_LOCKED` (5 s par défaut). Une échéance configurable est validée ; une réservation n'est pas déclarée libérée avant le succès de la suppression.
- Le défaut `database is locked` à la libération du propriétaire observé dans le run `51190363150` a été traité. Les tests couvrent le verrou transitoire et le timeout persistant.
- CI final du lot : run `51191744956`, SHA `46a512d2b98e8e10d6fc979b0b5a11bcbb6885e0`, succès 4/4 : Windows général 54/2, T-008 S2 416/56 ; Ubuntu général 54/2, T-008 S2 468/4 ; PostgreSQL 11/1/3 deselected ; diagnostic Linux parent-death réussi.

### Gates encore obligatoires

- Le daemon n'active pas encore le backend `.service` pour les workers. `Supervisor.spawn()` reste Popen/containment ; l'intégration à `SystemdWorkerController` et un `SystemdWorkerHandle` distinct restent à faire.
- Le vrai `worker.py` n'émet pas encore readiness v3 ; l'adaptation du protocole et du transport au worker de production reste à faire.
- Il faut créer et tester le launcher qui démarre le daemon sous l'unité propriétaire, puis exécuter des probes WSL2 réelles : MainPID, SIGKILL, BindsTo, cgroup vide, MemoryMax, workers descendants et isolation entre générations.
- Aucune preuve runtime WSL2 réelle n'est revendiquée par le run CI standard. Le chemin Windows Popen/Job Object reste préservé.

## Revue C1-G — launcher systemd du daemon Supervisor (22 décembre 2026)

- `SystemdSupervisorLauncher.start()` génère une génération, lance `systemd-run --user` avec l'unité propriétaire canonique et propriétés Type=exec/Restart=no/KillMode=control-group/timeouts. Il attend l'identité MainPID/unité/UID et le `ping` RPC de cette génération avant de publier un handle.
- `SystemdSupervisorHandle` donne accès aux commandes RPC ; `stop()` envoie shutdown puis demande l'arrêt systemd et vérifie MainPID 0 + cgroup vide.
- Les démarrages ambigus (systemd-run non-zéro/timeout) exigent nettoyage confirmé ; le runtime directory est refusé s'il s'agit d'un symlink ou d'un chemin non privé.
- CI `51195914694` sur SHA `af892d5d22ce7ef4e1d5713597c5276f08ac8193` : 4/4 succès, Windows T-008 421/63, Ubuntu 480/4, PostgreSQL 11/1/3 deselected, diagnostic Linux parent-death réussi.

**Limites non levées :** le CI utilise un runner systemd et un client RPC simulés. Il ne prouve pas le lancement réel d'une unité systemd utilisateur/daemon sous WSL2. Le backend worker reste Popen/Job Object, pas d'unité `.service` par worker ; readiness v3 du worker réel non raccordée.

**Suite :** preuve runtime WSL2 avec vrai `systemd-run` start/ping/stop/SIGKILL et cgroup vide ; ensuite implémenter le backend worker `.service` et raccorder le vrai worker au handshake readiness v3.

## C1-H — validation runtime WSL2 à exécuter

Le script `benchmarks/s2_executions/systemd_supervisor_runtime_probe.py` couvre maintenant le démarrage réel du daemon par le launcher, l'authentification RPC, l'arrêt gracieux d'un worker Popen et la suppression par systemd du daemon et d'un worker après SIGKILL du MainPID.

Commande utilisateur : `uv run python -m benchmarks.s2_executions.systemd_supervisor_runtime_probe` depuis la racine du dépôt WSL2.

**Statut :** probe ajoutée, pas encore exécutée sur WSL2. Aucun raccordement du backend worker `.service` à `Supervisor.spawn()` avant un résultat `success` et un cgroup vide confirmé.

## C1-C-01 — propagation explicite de l'identité worker (23 décembre 2026)

La présente section actualise les états historiques C1-C/E ci-dessus, qui décrivaient le backend worker comme non raccordé. Depuis le commit de code `43dbbb64607f1158f4a60f70ade0001a424ec7d9`, le daemon sélectionne le backend systemd opt-in et le transmet au `Supervisor`; le chemin `Supervisor.spawn()` lance désormais ce backend via l'interface injectable `WorkerBackend`.

- `SupervisorDaemon` transmet `generation_id` et `supervisor_unit_name` à `Supervisor`.
- `WorkerHandle` conserve `generation_id`, `supervisor_unit_name`, `unit_name` et `control_group`; `main_pid` expose le PID réel du worker (MainPID de son unité systemd).
- Avant de publier le handle, `Supervisor.spawn()` vérifie le nom canonique de l'unité, la génération, le ControlGroup et l'unité propriétaire annoncée par le lifecycle. Une incohérence déclenche un nettoyage confirmé ou un échec explicite.
- `SupervisorRpcDispatcher._worker_snapshot()` expose ces métadonnées dans le DTO et refuse un handle portant une autre génération.
- En mode Popen, la génération et l'unité propriétaire sont conservées lorsqu'un daemon les fournit ; `unit_name` et `control_group` restent nuls. Le backend Windows Job Object reste le défaut hors sélection systemd.
- Tests de régression ajoutés dans `tests/test_supervisor.py` et `tests/test_supervisor_dispatcher.py`.

Le commit `43dbbb6` a déclenché le run CI `51397830679`; Ubuntu a d'abord arrêté le pipeline au contrôle Ruff format (deux fichiers). Le formatage est corrigé dans le commit documentaire/de normalisation qui suit. La validation de C1-C-01 reste conditionnée au run CI complet du HEAD corrigé et à la synchronisation/aux tests locaux WSL2. Cette correction ferme la lacune de propagation du handle/DTO, pas l'acceptation production d'ADR-007 ni les gates AUD-02/AUD-03/AUD-05/C9/C10.

 
## Actualisation C1-C-01 — identité du handle, DTO RPC et CI (23 décembre 2026)

- HEAD code validé : `7d94a71a8f5780faf0a20c9c1d9e77e5f0dac354`.
- Le champ `WorkerHandle.main_pid` est capturé une seule fois à la création du handle. Il ne dépend donc plus d'une interrogation ultérieure d'une unité systemd arrêtée ou déchargée.
- La sonde `systemd_supervisor_runtime_probe.py` compare le DTO RPC à systemd : `generation_id`, unité propriétaire, unité worker, MainPID et ControlGroup. Un écart fait échouer la sonde.
- CI run `51398677521`, sur ce SHA : **success 4/4**. Ubuntu : 523 tests passés / 4 ignorés dans la suite S2 ; Windows : 444 passés / 83 ignorés ; tests généraux : 54 passés / 2 ignorés ; PostgreSQL integration et Linux parent-death diagnostic réussis. Ruff format (173 fichiers), Ruff check, types et contrats d'architecture réussis.
- **Statut C1-C-01 : implémentation et CI validées ; preuve runtime WSL2 de la nouvelle comparaison DTO/systemd encore requise.** La validation WSL2 antérieure de C1-C-07 sur SHA `abdc69a` ne doit pas être présentée comme une exécution de la nouvelle sonde sur `7d94a71`.


## Clôture C1-C-01 — concordance d'identité validée sous WSL2 (23 décembre 2026)

- Révision testée : `d4320cfc26183b017e4e5bdf38b9428c4aa8d88f` (code : `7d94a71a8f5780faf0a20c9c1d9e77e5f0dac354`).
- Contrôles locaux : Ruff format 173 fichiers, Ruff check réussi, **51 tests ciblés réussis**.
- `systemd_supervisor_runtime_probe` exécuté sous WSL2 : `result=success`, `cleanup_errors=[]`.
- Les deux voies de terminaison ont été observées : arrêt normal et SIGKILL du superviseur. Dans les deux cas, le worker a disparu et le cgroup worker est vide (0 processus).
- CI HEAD documentaire `d4320cfc` : run `51399384918`, succès; CI code `7d94a71` : run `51398677521`, succès 4/4.
- **C1-C-01 est clos** pour l'identité stable du handle et sa propagation/concordance dans le DTO RPC face aux propriétés systemd. Cela ne constitue ni une acceptation production de l'ADR-007 ni la clôture des autres gates.

 
## État consolidé au 23 décembre 2026 — prototype, intégration produit et gates

Cette section actualise les états historiques datés plus haut dans cet ADR. Les sections antérieures restent conservées comme journal des étapes et ne décrivent pas le HEAD courant.

### Implémentation actuelle du prototype

- Le modèle de l'ADR est implémenté dans `benchmarks/s2_executions/` en mode opt-in : une unité propriétaire systemd `.service` par génération, un daemon Supervisor persistant sous cette unité, un socket Unix IPC génération-aware et une unité worker `.service` par worker.
- `SystemdSupervisorLauncher` démarre le daemon via `systemd-run --user`, découvre et vérifie son identité MainPID/ControlGroup/UID, puis attend un `ping` RPC authentifié avant de rendre le handle disponible.
- `SupervisorDaemon` possède une instance `Supervisor`; `Supervisor.spawn()` accepte un backend `WorkerBackend`. `SystemdWorkerBackend` sélectionne `SystemdWorkerController` et `SystemdServiceWorkerLifecycle`; `PopenWorkerBackend` reste le backend par défaut.
- Le vrai `worker.py` émet le handshake readiness v3 avant le premier claim. Le contrôleur valide les identifiants de génération/worker, le pair socket, le MainPID, le ControlGroup et les propriétés du service. Les journaux worker sont privés et leur cible réelle est contrôlée.
- L'unité worker utilise `Type=exec`, `Restart=no`, `KillMode=control-group`, `MemoryMax`, `MemorySwapMax=0`, `BindsTo=<unité daemon>` et `After=<unité daemon>`. Le lifecycle expose une source mémoire cgroup distincte de RSS.
- Le choix reste expérimental/opt-in dans le banc T-008; il ne doit pas être interprété comme un backend activé par défaut dans le produit SensorIQ.

### Preuves actuelles et portée

- Identité WorkerHandle/DTO RPC/systemd et concordance du MainPID : WSL2 sur le code `7d94a71a8f5780faf0a20c9c1d9e77e5f0dac354`, sonde réelle `systemd_supervisor_runtime_probe` `result=success`, `cleanup_errors=[]`; CI `51398677521` success 4/4.
- La sonde réelle couvre un worker par génération, arrêt normal du daemon et SIGKILL de son MainPID, avec worker absent et cgroup vide dans les deux scénarios. Elle ne couvre pas plusieurs workers dans le même daemon, les créations simultanées, l'arrêt user-manager/session ou la disparition du client launcher.
- MemoryMax/OOM systemd : preuve WSL2 enregistrée sous la clôture AUD-03, SHA code `7c2185a74076ff63fd148dba47172a2dd4830d1d`; la preuve repose sur limites vérifiées, allocation interrompue et résultat systemd `oom-kill`, sans prétendre à un incrément de compteur `memory.events` après destruction du cgroup.
- Watchdog logiciel : déclenchement testé pour les deux sources cgroup/RSS, WSL2 sur `37db6933e645548720fd5ec3e574ca2223025ca5`, 79 tests ciblés réussis; CI `51408120767` success 4/4.
- CI documentaire du HEAD précédant cette mise à jour : run `51413409634`, success 4/4. Les workflows CI standards ne lancent pas les probes runtime systemd utilisateur complètes.

### Frontières toujours ouvertes

- **Produit distribué :** AUD-02 reste ouvert (P1). Le lot 1 extrait le runtime vers src/sensoriq/execution/, conserve probes/scénarios/rapports dans benchmarks/ et place psutil en dépendance runtime. La CLI sensoriq ne possède pas encore les commandes de gestion/récupération du daemon; le contrat API vers la file et l’inspection du wheel construit restent ouverts.
- **Propriété client/daemon :** AUD-05 reste partiel. BindsTo/After et nettoyage du worker à la mort du daemon sont démontrés pour un worker; la politique de disparition brutale du client launcher, l'adoption et la récupération d'une génération abandonnée restent à définir/tester.
- **RPC :** AUD-07 est corrigé avec portée limitée (P1). Les budgets par opération sont alignés côté client/serveur pour les requêtes individuelles et séquentielles; la concurrence multi-clients et l'attente dans la file restent ouvertes au titre de C9/C10.
- **Probes :** AUD-08 est clôturé avec portée limitée (P2). Les trois probes readiness/controller/SIGKILL ont été actualisées; Ruff, 55 tests ciblés, CI 4/4 et les trois scénarios WSL2 sont validés sur le code `025cb7e`.
- **C9/C10 :** partiellement démontrés, non clôturés. Restent multi-workers et concurrence par le vrai RPC, descendants du vrai worker, générations simultanées, arrêt du gestionnaire utilisateur/session et politique de récupération du client launcher.
- **AUD-01 et AUD-03 :** clôturés avec portée limitée; **AUD-04 :** clôturé avec portée limitée au prototype, un worker par génération; **AUD-06 :** clôturé au niveau de la séparation des backends dans le prototype.
- Les probes readiness/controller/SIGKILL actuelles valident les scénarios isolés documentés; elles ne valent pas preuve end-to-end du multi-worker via RPC réel ni arrêt du user-manager/session.
- **Lot 1 AUD-02 :** runtime déplacé vers src/sensoriq/execution/; alias de compatibilité dans benchmarks; psutil ajouté aux dépendances runtime; CI 51432592900 sur HEAD 6c716322, success 4/4. CLI de gestion, récupération/reconnexion et contrat API/file restent à réaliser; inspection wheel installée à faire.

### Décision de statut

L'ADR-0010 est **implémenté partiellement dans le prototype T-008** et validé par des preuves ciblées. L'intégration de ce backend au point d'entrée/packaging du produit distribué, les gates C9/C10 résiduels et l'acceptation globale de production restent ouverts. Le backend Popen demeure le défaut; le chemin Windows Job Object n'est pas modifié. Aucun merge vers `main` ni acceptation production n'est autorisé par ces preuves seules.
### Lot 1 AUD-02 — extraction du runtime produit (23 décembre 2026)

Le runtime est désormais empaquetable sous src/sensoriq/execution/; les aliases de compatibilité conservent les imports benchmarks.s2_executions.*. Probes/scénarios/rapports restent dans benchmarks. Le worker et le daemon utilisent leurs nouveaux entrypoints de paquet; les chemins de travail par défaut sont ancrés au répertoire du paquet et le benchmark conserve son calcul de racine du dépôt. psutil est une dépendance runtime. CI sur HEAD 6c716322bc751bb755f5f94efaa1bb8241fe1987, run 51432592900, **success 4/4**.

Cela ne clôt pas AUD-02 : commandes CLI start/status/stop, stockage de génération et récupération/reconnexion, relation entre API métier et file d’exécution et inspection de l’archive wheel restent à définir/valider. Backend systemd reste opt-in; Popen demeure le défaut; Windows Job Object est inchangé.

### AUD-02 lot 2 — plan de contrôle durable (implémentation à valider)

Le produit expose désormais une CLI explicite sensoriq supervisor start/status/stop pour le daemon systemd Linux. L'identifiant de génération et sa phase sont persistés dans une base SQLite du profil utilisateur, avec réservation atomique avant lancement. L'état durable permet à une nouvelle invocation CLI de retrouver le daemon, de revalider MainPID/cgroup et de rétablir la connexion RPC sans créer un second service.

Le démarrage n'est confirmé qu'après le ping RPC authentifié. L'arrêt n'est confirmé qu'après l'état systemd terminal et la vidange/absence du cgroup. Si RPC est indisponible, le fallback utilise le nom d'unité canonique dérivé de l'identifiant persistant et conserve un état non résolu en cas de doute. L'API ne démarre pas le daemon implicitement; la relation soumission API → file reste un gate séparé.

Cette implémentation ne change pas Popen par défaut ni Windows Job Object. Elle reste soumise à la validation CI et WSL2; elle ne vaut pas acceptation globale de production ADR-007/T-008.

### AUD-02 lot 2 — résultat CI (23 décembre 2026)

La mise en œuvre du plan de contrôle durable est validée par CI sur le commit 48da7e5e46f5b895e9c58f2e4dc14d4285ef2b05, run 51450658763, success 4/4 : Ubuntu et Windows, PostgreSQL integration et diagnostic Linux parent-death. Les suites générales et T-008 S2 passent sur les deux OS; les scénarios POSIX non applicables à Windows sont ignorés. Ruff format/check, mypy et contrats d'architecture sont verts.

Cette validation CI ne remplace pas encore le test de cycle de vie réel dans WSL2/systemd utilisateur. Il reste à exécuter la CLI start/status/stop et vérifier la persistance/reconnexion d'une invocation à l'autre. La clôture globale AUD-02 attend également le contrat API vers file de travaux; aucune acceptation de production n'est revendiquée.

### Lot 2 — garde-fous du plan de contrôle durable

La persistance de génération est maintenant auditée avec deux exigences complémentaires : l'identité MainPID/ControlGroup persistée doit rester cohérente avec le daemon actuellement authentifié; la validation des prérequis locaux doit précéder toute réservation starting. La reconnexion doit utiliser le runtime directory enregistré, même si la nouvelle invocation CLI ne fournit pas XDG_RUNTIME_DIR.

Les tests de régression correspondants sont ajoutés. La validation WSL2/systemd et la CI du nouveau commit restent nécessaires avant clôture du lot 2. Cette évolution ne vaut pas acceptation de production ADR-007/T-008.

### Résultat CI lot 2 — durcissement du plan de contrôle

Sur 8772d48aad61cc7f9e4cf4a5b0660523710540e8, CI run 51453400275 : success 4/4 (Ubuntu, Windows, PostgreSQL, diagnostic Linux parent-death). Tests généraux : Ubuntu 68/2 ignorés, Windows 66/4 ignorés. Tests T-008 S2 : Ubuntu 541/4 ignorés, Windows 451/94 ignorés. Ruff, mypy et contrats d'architecture réussis.

Les garde-fous de comparaison MainPID/ControlGroup persistés, les invariants de génération, la prévalidation et la reconnexion au runtime_dir durable sont intégrés. La CI ne remplace pas la validation WSL2 avec systemd utilisateur. AUD-02 reste ouvert jusqu'à cette preuve et au contrat API vers file de travaux; aucune acceptation production.
