# T-008 S2 — Contrat du backend de cycle de vie systemd

**Statut :** contrat de référence de l'architecture systemd; implémentation opt-in partielle et preuves ciblées présentes dans le prototype `benchmarks/s2_executions/`. L'intégration au produit distribué et l'acceptation en production restent ouvertes (voir « État consolidé au 23 décembre 2026 »).  
**Portée :** profil Linux avec gestionnaire systemd utilisateur disponible.  
**Non-portée :** aucune modification du chemin Windows Job Object ni du chemin POSIX existant dans cette étape.

## 1. Décision d'architecture

Le processus client qui invoque `systemd-run` n'est pas le worker. Le worker est le `MainPID` de l'unité systemd transitoire après le `exec` du bootstrap. Le backend Linux ne doit donc pas exposer artificiellement le `Popen` du client systemd comme s'il représentait le worker.

Introduire une abstraction de cycle de vie commune au superviseur, avec deux implémentations :

- **Windows :** conserver le protocole actuel `Popen suspendu → Job Object → IsProcessInJob → reprise`.
- **Linux systemd :** créer une unité worker `.service` transitoire dépendant de l'unité superviseur; contrôler et arrêter l'unité via systemd; lire les métriques cgroup v2.

Le backend POSIX par groupe de processus reste disponible pour un profil Linux sans systemd si ce profil est explicitement pris en charge. Il ne doit pas être présenté comme équivalent au confinement cgroup.

## 2. Identité et propriété

Chaque instance de superviseur possède une identité de génération aléatoire et un nom d'unité stable pendant sa durée de vie, par exemple :

- `sensoriq-supervisor-<generation>.service`
- `sensoriq-worker-<generation>-<worker_uuid>.service`

Chaque worker possède :
- l'UUID technique déjà utilisé par la base et les artefacts;
- le libellé humain existant, qui n'est jamais utilisé comme identité de sécurité;
- le nom exact de son unité systemd;
- le PID principal retourné par systemd (`MainPID`);
- le chemin exact `ControlGroup`;
- les chemins de statistiques et de journal;
- l'état et les horodatages de cycle de vie.

Un worker ne peut être considéré prêt qu'après vérification de son unité et de son appartenance cgroup. Les noms d'unité doivent être uniques par génération et par worker; ne jamais réutiliser une ancienne unité lors d'un redémarrage.

## 3. Contrat du handle

Le handle commun doit exposer des opérations sémantiques, sans imposer `subprocess.Popen` comme représentation du worker :

- `identity` : UUID du worker;
- `pid` : PID réel du worker, si connu;
- `alive()` : état courant vérifié par le backend;
- `wait(timeout)` : attendre l'état terminal avec une échéance monotone;
- `terminate(reason)` : demander l'arrêt du worker et de son cgroup;
- `memory_usage()` : mesure courante et source de la mesure;
- `close()` : libérer les ressources locales du handle sans abandonner un worker actif.

Le handle systemd conserve au minimum `unit_name`, `generation_id`, `worker_id`, `main_pid`, `control_group`, `stats_path`, `log_path` et le dernier état systemd observé. Il ne conserve pas le PID du client `systemd-run` comme PID du worker.

Le handle Windows peut continuer à contenir `Popen` et l'objet Job Object derrière son implémentation. Les appels au superviseur doivent passer par le contrat sémantique.

## 4. Séquence de démarrage Linux

1. Vérifier que `systemctl --user` répond et que le gestionnaire est utilisable. En cas d'absence de systemd ou de cgroup v2 avec contrôleur mémoire, échouer explicitement ou sélectionner un profil POSIX séparé; ne pas dégrader silencieusement le niveau de confinement annoncé.
2. Créer l'unité worker avec `systemd-run --user --no-block`, un nom unique et une liste d'arguments sans shell.
3. Définir `Type=exec`, `KillMode=control-group`, `Restart=no`, `MemoryMax=<octets>`, `BindsTo=<unité superviseur exacte>` et `After=<unité superviseur exacte>`.
4. Le bootstrap worker exécute le vrai module worker avec `execvpe`, conservant le PID principal. Le bootstrap ne doit pas publier l'état prêt avant le remplacement réussi.
5. Interroger les propriétés systemd par leur nom, jamais par position dans la sortie : `MainPID`, `ActiveState`, `SubState`, `ControlGroup`, `KillMode`, `MemoryMax`, `BindsTo`, `After`, `Result`.
6. Vérifier que `MainPID` est non nul et correspond au PID du worker après exec; que l'unité dépend de l'instance superviseur attendue; que `KillMode=control-group`; que `MemoryMax` correspond à la limite demandée; et que `/proc/<MainPID>/cgroup` correspond au `ControlGroup` de l'unité.
7. Lire `memory.max` dans le cgroup et confirmer sa valeur. Vérifier aussi que le cgroup est distinct du cgroup superviseur.
8. Seulement après toutes ces vérifications, marquer le handle prêt et rendre le worker visible à la surveillance.

Tout échec après création de l'unité doit déclencher son arrêt explicite et attendre son état terminal. Ne pas retourner un handle partiellement confiné.

## 5. Cycle de vie et arrêt

- `alive()` : interroger `ActiveState`/ `SubState`; ne pas déduire l'état du PID du client.
- `wait(timeout)` : interroger systemd à intervalles bornés jusqu'à état terminal ou échéance monotone; préserver `Result` et le code de sortie lorsque disponibles.
- `terminate(reason)` : demander `systemctl --user stop <unit>`, puis attendre l'état terminal. `KillMode=control-group` assure l'arrêt des descendants, y compris ceux ayant créé une nouvelle session.
- Arrêt du superviseur : arrêter proprement ses workers, puis terminer l'unité superviseur. Le lien `BindsTo=After=` constitue la protection contre la disparition ou l'inactivation du superviseur.
- `close()` ne doit pas détacher ou oublier une unité encore active. Le nettoyage doit être explicite et observable.

Le backend ne doit pas lancer de commande shell construite par concaténation. Les arguments de commandes doivent être transmis sous forme de tableau; les noms d'unité et chemins sont validés.

## 6. Surveillance mémoire

Sous Linux systemd, le watchdog doit lire `memory.current` dans le cgroup worker et interpréter `memory.max` comme limite noyau. Il doit distinguer :
- mesure instantanée cgroup;
- limite cgroup appliquée par le noyau;
- éventuelle politique applicative qui arrête un worker avant la limite.

La somme RSS psutil peut rester une métrique diagnostique, mais ne doit pas être présentée comme la mesure de confinement cgroup. Sous Windows, conserver les métriques Job Object existantes. Les rapports doivent expliciter la source et la portée des mesures.

## 7. Protection parent-death

Dans le profil systemd, le gestionnaire systemd devient propriétaire du cycle de vie du worker. La protection `PR_SET_PDEATHSIG` ne doit pas remplacer le lien d'unité. Sa conservation éventuelle comme défense en profondeur doit être décidée et testée séparément, en tenant compte du thread parent et du fait que le parent immédiat peut être le bootstrap/client. Ne pas activer implicitement `--die-with-parent` dans le nouveau profil avant cette décision.

## 8. Tests requis avant intégration

### Tests unitaires backend / handle
- parsing des propriétés systemd sans dépendance à l'ordre;
- transitions démarrage, prêt, actif, arrêt, échec et délai dépassé;
- démarrage échoué et nettoyage de l'unité partiellement créée;
- arrêt idempotent et gestion des unités déjà inactives;
- noms uniques, validation des arguments et absence de shell;
- erreurs de systemctl et gestionnaire indisponible;
- distinction PID client, PID bootstrap et MainPID worker;
- lecture et conversion des valeurs `memory.current`/`memory.max`.

### Tests runtime systemd
- arrêt normal du superviseur;
- SIGKILL du MainPID superviseur;
- SIGKILL du worker avec descendants détachés;
- plusieurs workers simultanés et arrêt d'un seul worker;
- création concurrente de workers;
- générations successives et redémarrage du superviseur;
- arrêt du gestionnaire utilisateur / session;
- limites mémoire appliquées et comportement en dépassement;
- absence de worker résiduel après échec de démarrage ou nettoyage.

Le probe WSL2 actuel prouve déjà arrêt normal, SIGKILL du superviseur et SIGKILL du worker pour un worker par génération. Ces résultats ne remplacent pas les tests supplémentaires ci-dessus.

## 9. Migration et critères d'acceptation

1. Implémenter l'interface de handle sans changer le comportement Windows.
2. Adapter le superviseur pour dépendre de l'interface, avec tests de régression Windows.
3. Implémenter le backend Linux systemd et son bootstrap de service.
4. Adapter confinement, arrêt, attente, surveillance mémoire et détection de décès.
5. Exécuter tests unitaires, runtime WSL2, tests Linux CI et tests Windows CI.
6. Mettre à jour AUD-01 à AUD-06 et C9/C10 uniquement sur preuves directes du chemin de production.

Aucun merge vers `main` avant intégration production démontrée, CI verte sur le dernier commit, revue finale et accord explicite.

## 10. État

- Prototype systemd-user : validé sous WSL2 le 15 décembre 2026 (`status=AVAILABLE`).
- Contrat de référence : implémenté partiellement dans le prototype T-008 sous `benchmarks/s2_executions/`; il ne s'agit pas d'une intégration au paquet produit distribué.
- Le prototype dispose de `WorkerBackend`, `PopenWorkerBackend`, `SystemdWorkerBackend`, identité WorkerHandle/DTO/systemd, readiness v3 du vrai worker et lifecycle systemd. `confine.launch_confined()` demeure dans le backend Popen; le backend Popen reste le défaut.
- Le chemin Windows Popen/Job Object est préservé et n'a pas été modifié par le backend systemd opt-in.
- AUD-01 et AUD-03 sont clos avec portée limitée; AUD-04 est clos pour la preuve prototype ciblée; AUD-06 est clos au niveau séparation des backends. AUD-02 et AUD-07 restent ouverts; AUD-05 reste partiel/ouvert; AUD-08 reste ouvert. C9/C10 restent partiellement démontrés et bloquants.
- La CLI distribuée `sensoriq` ne démarre pas le launcher/daemon systemd et le wheel déclaré n'inclut pas `benchmarks/s2_executions/`.
- Aucun merge vers `main` ni acceptation globale de production ADR-007/T-008.


## Revue C1-C — propriété effective du processus superviseur

L'implémentation de C1-A/B ne réalise pas encore les sections 2 à 4 du contrat de production. Le contrôleur worker reçoit encore un nom supervisor_unit externe et vérifie seulement que l'unité est active et possède un ControlGroup valide. Il ne vérifie pas que le MainPID de l'unité est le processus qui exécute Supervisor, ni que le cgroup du processus courant correspond exactement au ControlGroup. Les objets Supervisor actuels sont créés in-process ; ils ne possèdent pas d'unité persistante dédiée.

Avant le raccordement, l'hôte qui exécute le moteur Supervisor doit être défini. Le modèle recommandé est un processus moteur autonome, propriétaire du MainPID d'une unité systemd par génération, contrôlé par un canal IPC local authentifié. Une simple unité créée en parallèle depuis le processus appelant ne satisfait pas ce contrat.

L'identité doit être immutable et inclure au minimum generation_id, unit_name, MainPID, ControlGroup, UID et heure de démarrage du PID. Le WorkerHandle et la readiness doivent transporter la génération et l'UUID worker, tandis que les noms d'unité doivent être construits depuis ces identifiants et jamais depuis le libellé utilisateur.

Le contrôleur systemd reste un prototype autonome jusqu'à ce que cette relation de propriété soit prouvée. Windows Popen/Job Object n'est pas affecté. C1-C reste ouvert ; aucun raccordement de Supervisor.spawn() n'est autorisé par cette revue.


## État d'implémentation — identité et readiness de génération (22 décembre 2026)

- `SupervisorIdentity` et `capture_current_supervisor_identity()` sont implémentés dans `benchmarks/s2_executions/supervisor_identity.py` : generation UUID, unité, MainPID, ControlGroup v2, UID et starttime PID. Validation CI de ce composant : run `51179205484`.
- Le protocole readiness est désormais **v3**. Il impose `generation_id` et `worker_uuid` dans le message, et lie le nom de l'unité worker à ces identifiants.
- `SystemdWorkerController.start_worker()` reçoit les identifiants de génération/worker, vérifie les noms canoniques du superviseur et du worker et transmet les attentes à `authenticate_systemd_readiness()`.
- L'authentification readiness vérifie le payload, le PID SO_PEERCRED, le MainPID de l'unité et la présence du pair dans le cgroup du worker.
- Tests/probes synchronisés et CI finale du lot : run `51182240129`, SHA `abb7c39f1ea85d03831c1a2805de97dfac9b3010`, succès 4/4 (Windows, Ubuntu, PostgreSQL, diagnostic Linux parent-death).

### Limites non levées

- Cette preuve valide le codec et le contrôleur systemd autonome, pas le démarrage du vrai Supervisor sous une unité propriétaire par génération.
- Le contrat d'un handle systemd dédié, le daemon propriétaire de génération et l'IPC authentifié doivent encore être implémentés/testés. `Supervisor.spawn()` et le chemin Popen/Windows Job Object n'ont pas été modifiés.
- Les probes systemd utilisateur réelles sous WSL2 ne sont pas exécutées dans le CI courant. C9/C10 et l'acceptation de production restent ouverts.

## Extension C1-E — découverte et revalidation de l'identité du daemon

- `inspect_supervisor_identity(generation_id)` découvre le `MainPID` de l'unité systemd canonique, exige `active/running`, compare `ControlGroup` avec le cgroup v2 de `/proc/<MainPID>`, et retourne un `SupervisorIdentity` avec UID effectif et starttime PID.
- L'inspection effectue deux requêtes systemd et deux lectures de `/proc` ; tout changement de propriétés systemd, PID/starttime, cgroup ou UID provoque un rejet fail-closed.
- `verify_supervisor_process_identity()` revalide le snapshot attendu. `UnixSupervisorRpcClient.call()` compare le SO_PEERCRED PID/UID puis exécute cette revalidation avant l'envoi du payload.
- Tests de découverte/validation et régression IPC : CI `51188598098`, SHA `1ffb49d1f5955f67df14cf9c2e7a269f5b3fdc2f`, succès 4/4 (Windows, Ubuntu, PostgreSQL, diagnostic Linux).

### Limites encore ouvertes

- Les tests d'inspection systemd utilisent un runner simulé et un `/proc` synthétique ; aucune unité Supervisor réelle n'est lancée dans ce CI.
- Le daemon génération-aware n'existe pas encore ; le serveur IPC n'est pas encore relié aux commandes réelles de `Supervisor`, et `Supervisor.spawn()` reste Popen/Job Object. Le worker réel n'émet pas encore readiness v3.
- Les probes systemd utilisateur réelles WSL2, le cycle SIGKILL daemon, l'isolation multi-générations et la preuve cgroup/MemoryMax de production restent des gates bloquants.

## Implémentation du daemon propriétaire — validée en CI (22 décembre 2026)

- `benchmarks/s2_executions/supervisor_daemon.py` ajoute un entrypoint au premier plan, conçu pour être le `MainPID` de l'unité `sensoriq-supervisor-<generation_id>.service`.
- Avant d'ouvrir le socket de contrôle, le daemon vérifie l'identité capturée du processus courant : génération, nom d'unité canonique, MainPID et UID effectif.
- Il crée une instance `Supervisor` persistante, démarre son monitor, ouvre le `UnixSupervisorRpcServer` de cette génération et transmet les échanges au `SupervisorRpcDispatcher`.
- Le dispatch couvre ping/status/spawn/kill/wait/list/stats/shutdown. `spawn_worker` est idempotent par `request_id` pendant la durée de vie de la génération ; les entrées ne sont pas évincées, la saturation entraîne un refus.
- L'arrêt par RPC ou signal ferme le socket puis le Supervisor. Un échec de bootstrap nettoie l'instance déjà créée.
- Tests unitaires avec fausses identités/serveur/Supervisor : identité MainPID/génération, shutdown, nettoyage, échec de bind et parsing CLI.

### Limites non levées

- Le CI valide le composant daemon avec des mocks ; il ne démarre pas une unité systemd utilisateur réelle sous WSL2. Il faut encore prouver en runtime que systemd lance le processus comme MainPID de son unité propriétaire.
- `Supervisor.spawn()` utilise encore Popen/containment. `SystemdWorkerController` reste autonome ; aucun backend systemd injectable ni `SystemdWorkerHandle` n'est encore raccordé.
- Le vrai `worker.py` n'émet pas encore readiness v3. Les probes synthétiques ne remplacent pas la preuve de handshake du worker réel.
- Aucun launcher client/systemd ne crée encore l'unité propriétaire et ne découvre son endpoint ; le daemon doit être démarré par une unité fournie à l'extérieur.
- Les tests runtime SIGKILL, BindsTo, cgroup/memory.max et isolation multi-générations sous systemd WSL2 restent bloquants.

## C1-G — launcher systemd du daemon

- Nouveau `systemd_supervisor_launcher.py` crée le service propriétaire `sensoriq-supervisor-<generation_id>.service` via `systemd-run --user`, sans shell, `Type=exec`, `Restart=no`, `KillMode=control-group`, timeouts bornés et `WorkingDirectory`.
- Le launcher attend l'identité découverte par `inspect_supervisor_identity()` et l'authentification RPC `ping` avant de retourner `SystemdSupervisorHandle`.
- `stop()` demande RPC shutdown, appelle systemctl stop et vérifie l'unité inactive/failed, MainPID 0 et cgroup vide. Les échecs ou timeouts de systemd-run déclenchent un nettoyage vérifié.
- Runtime dir vérifié via lstat, owner et permissions ; symlink refusé.
- CI `51195914694` sur SHA `af892d5d22ce7ef4e1d5713597c5276f08ac8193` : succès 4/4, Windows T-008 421/63, Ubuntu 480/4, PostgreSQL 11/1/3 deselected, diagnostic Linux parent-death réussi.

### Limites encore ouvertes

- CI launcher mocké : aucun service systemd utilisateur réel n'est démarré dans ce run WSL2. Il faut exécuter start/ping/stop, failure timeout, SIGTERM/SIGKILL et vérification du cgroup sur WSL2.
- `Supervisor.spawn()` reste Popen ; pas de backend worker `.service` ni de readiness v3 du vrai worker.

## C1-H — probe runtime WSL2 fournie

- Script : `benchmarks/s2_executions/systemd_supervisor_runtime_probe.py`.
- Commande : `uv run python -m benchmarks.s2_executions.systemd_supervisor_runtime_probe` depuis la racine du dépôt, dans WSL2.
- Elle valide le vrai `systemd-run --user` du daemon, MainPID/ControlGroup, ping/status, arrêt gracieux d'un worker Popen, puis SIGKILL du MainPID d'une deuxième génération avec vérification du cgroup vide malgré `die_with_parent=False` du worker.
- **Statut : script fourni, exécution runtime non encore effectuée.** Le CI simulé n'est pas une preuve systemd WSL2.
 
## État consolidé au 23 décembre 2026 — contrat, prototype et limites

Cette section remplace les statuts provisoires des sections historiques ci-dessus lorsqu'ils décrivent des étapes antérieures. Les sections datées sont conservées comme historique de conception et de correction.

### Niveau d'implémentation du contrat

Le contrat a désormais une implémentation **dans le prototype T-008** :

- Le host/daemon systemd est lancé comme unité propriétaire de génération par `SystemdSupervisorLauncher`; le daemon vérifie son identité de MainPID/ControlGroup/UID et expose un socket Unix RPC génération-aware.
- Le daemon possède le `Supervisor` réel. Le backend worker est injectable derrière `WorkerBackend`; `PopenWorkerBackend` préserve le lancement confiné historique et demeure le défaut; `SystemdWorkerBackend` lance une unité transient `.service` par worker.
- Le worker réel publie readiness v3; le contrôleur vérifie l'identité de génération/worker, les credentials du pair, le MainPID, le cgroup et les propriétés systemd avant de publier le lifecycle.
- Le lifecycle systemd distingue `memory.current` de RSS et vérifie l'état terminal, le nombre de processus et la disparition du cgroup avant fermeture.
- L'identité de génération, le worker UUID, le nom d'unité, le MainPID et le ControlGroup sont conservés dans le handle et le DTO RPC.

### Validation limitée

- WSL2 runtime identity/end-to-end : code `7d94a71a8f5780faf0a20c9c1d9e77e5f0dac354`, sonde `systemd_supervisor_runtime_probe` `result=success`, `cleanup_errors=[]`, arrêt normal et SIGKILL du daemon; worker absent et cgroup vide.
- CI sur ce code : `51398677521`, success 4/4.
- MemoryMax/OOM et watchdog logiciel disposent de leurs validations spécifiques décrites dans le registre `docs/QUALITY_REVIEW.md`; ne pas confondre la limite noyau avec le seuil applicatif.
- La validation code/tests plus récente sur `37db6933e645548720fd5ec3e574ca2223025ca5` comprend Ruff format/check, 79 tests ciblés WSL2 et CI `51408120767`, success 4/4.
- Les workflows CI ne lancent pas les probes complètes systemd utilisateur; les succès CI ne sont pas présentés comme preuves runtime WSL2.

### Portée et gates non clôturés

- Le backend systemd est opt-in dans le prototype; Popen reste le défaut. **AUD-02 reste ouvert (P1)** : le runtime est extrait dans src/sensoriq/execution et psutil est une dépendance runtime, mais la CLI distribuée ne fournit pas encore les commandes de gestion/récupération du daemon ni le contrat API vers la file de travaux. L’inspection de l’archive wheel construite reste à faire.
- AUD-05 reste partiel : la dépendance worker → unité daemon et la mort du daemon ont été démontrées pour un worker; perte du client launcher, récupération d'une génération abandonnée et arrêt du gestionnaire/session restent non démontrés.
- AUD-07 est corrigé avec portée limitée : accept/poll séparés du budget transactionnel et budgets client/serveur par opération validés pour les appels individuels/séquentiels; la concurrence multi-clients demeure un gap C9/C10.
- AUD-08 est clôturé avec portée limitée : trois probes runtime readiness/controller/SIGKILL alignées, Ruff/tests/CI validés et trois exécutions WSL2 `status=AVAILABLE` sur le SHA 025cb7e.
- **Lot 1 AUD-02 :** 28 modules runtime résident maintenant sous src/sensoriq/execution/; 28 chemins de compatibilité restent sous benchmarks/s2_executions/; probes/scénarios/rapports restent dans benchmarks. psutil est une dépendance runtime. CI HEAD 6c716322, run 51432592900, success 4/4.
- C9/C10 restent partiellement démontrés, non clôturés : multi-workers/concurrence via le vrai daemon/RPC, descendant du vrai worker, générations simultanées et arrêt user-manager/session à exécuter.
- CI du HEAD documentaire 421aa906 : run 51425199670, success 4/4. AUD-03 et AUD-08 sont clôturés avec portée limitée selon le registre QUALITY_REVIEW.
- Windows Job Object doit rester inchangé. L'acceptation globale de production ADR-007/T-008 n'est pas accordée; aucun merge vers `main`.

### Statut

Le présent document décrit un contrat de référence partiellement réalisé dans le prototype et ses gates résiduels. Il ne constitue pas une déclaration d'intégration ou d'acceptation de production du produit SensorIQ distribué.
### Lot 1 AUD-02 — runtime empaquetable (23 décembre 2026)

Le premier lot d’extraction est livré dans src/sensoriq/execution/ (28 modules runtime et __init__.py). Les 28 modules benchmark correspondants sont des alias de compatibilité; probes, scénarios et rapports restent dans benchmarks/s2_executions/. Les entrypoints worker/daemon pointent vers le paquet produit. Les répertoires de travail par défaut sont basés sur le chemin du paquet, tandis que les scénarios gardent leur racine dépôt. psutil est une dépendance runtime et uv.lock est mis à jour.

CI du HEAD 6c716322bc751bb755f5f94efaa1bb8241fe1987, run 51432592900 : **success 4/4**, y compris Windows et tests T-008 S2. Cette CI ne remplace pas l’inspection d’une archive wheel construite. AUD-02 reste ouvert tant que la commande CLI de gestion, la persistance/reconnexion et le contrat API/file ne sont pas définis et validés.

### Lot 2 AUD-02 — contrôle explicite de la génération par la CLI

Les commandes suivantes forment le plan de contrôle local du daemon systemd :

- sensoriq supervisor start : réserve d'abord un generation_id dans l'état durable utilisateur, puis démarre l'unité et ne déclare la génération running qu'après readiness RPC authentifiée.
- sensoriq supervisor status : relit la génération enregistrée, réinspecte l'unité et son MainPID/cgroup, puis interroge status par RPC. Un état non joignable est rapporté comme non confirmé, jamais comme arrêté.
- sensoriq supervisor stop : demande shutdown par RPC authentifié, puis vérifie l'unité systemd terminale et le cgroup vide. Si le socket est indisponible, le fallback cible l'unité canonique calculée depuis le generation_id mémorisé et conserve l'état si l'arrêt n'est pas confirmé.

L'état est stocké dans une base SQLite distincte de la metadata applicative et de la base de file. SQLite BEGIN IMMEDIATE sérialise les réservations concurrentes. Le store conserve generation_id, phase (starting/running/stopping/stopped), runtime_dir, chemins de base/workdir et dernier MainPID/ControlGroup. Sous POSIX, le répertoire est privé (0700) et la base (0600). Les états starting/running/stopping ne peuvent pas être remplacés par un nouveau lancement.

La commande est disponible uniquement sur Linux avec un user manager systemd et un XDG_RUNTIME_DIR privé. Cela ne modifie pas le backend Popen par défaut ni les Job Objects Windows. Le processus API sensoriq serve ne lance pas le daemon. Aucun branchement API → file de travaux n'est défini par ce lot.

### Validation CI du plan de contrôle durable — 23 décembre 2026

La CLI sensoriq supervisor start/status/stop, le store SQLite et les fonctions de reconnexion/arrêt vérifié sont validés par CI sur le commit 48da7e5e46f5b895e9c58f2e4dc14d4285ef2b05, run 51450658763 (success 4/4). Résultats : Ubuntu 65 tests généraux + 541 tests T-008 S2 réussis; Windows 63 tests généraux + 451 tests T-008 S2 réussis; tests ignorés spécifiques à la plateforme documentés. Ruff, mypy, contrats d'architecture, PostgreSQL et diagnostic Linux parent-death réussis.

La CI ne prouve pas encore le cycle réel via le user manager systemd de WSL2. La validation WSL2 doit confirmer la réservation durable, la reconnexion entre invocations de CLI, puis l'arrêt et la vidange du cgroup. AUD-02 reste ouvert jusqu'à cette preuve; le contrat API vers file de travaux demeure séparé.

### Garde d'identité et prévalidation du plan de contrôle — lot 2

Les reconnexions « supervisor start/status/stop » doivent comparer le MainPID et le ControlGroup authentifiés avec la dernière identité persistée avant de modifier cet état ou d'arrêter le daemon. Une divergence conserve l'état pour investigation; elle ne devient pas silencieusement une nouvelle identité de la même génération.

Pour un nouveau démarrage, la validation des paramètres, de XDG_RUNTIME_DIR et la préparation des répertoires de base/workdir précèdent la réservation durable de la phase starting. Une reconnexion réutilise le runtime_dir persisté et ne dépend pas de l'environnement d'un nouveau shell.

Ces garde-fous sont ajoutés dans le lot 2 et restent soumis aux validations WSL2 et CI du nouveau SHA. Ils ne modifient pas le backend Popen par défaut ni les Job Objects Windows.

### Résultat CI du durcissement lot 2 — 23 décembre 2026

HEAD 8772d48aad61cc7f9e4cf4a5b0660523710540e8, run 51453400275 : success 4/4. Ubuntu : 68 tests généraux + 541 tests T-008 S2 passés; Windows : 66 tests généraux + 451 tests T-008 S2 passés; les ignorés sont spécifiques à la plateforme. Ruff, mypy, contrats d'architecture, PostgreSQL et diagnostic Linux parent-death réussis.

Les garde-fous d'identité persistée, de prévalidation avant réservation et de reconnexion via runtime_dir persisté sont couverts par les tests. La validation WSL2/systemd réelle reste nécessaire avant clôture du lot 2. L'API ne démarre pas implicitement le daemon; le contrat API vers file de travaux demeure séparé.
