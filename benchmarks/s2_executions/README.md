# Spike S2 (T-008) : file d'exécutions, annulation, orphelins, limites mémoire

**But.** Fournir les mesures qui permettent d'accepter ou de rejeter **ADR-007** (architecture v2.0, §4.6, §6.1 et §8) : une file persistée dans la table `execution`, consommée par des workers en **processus séparés**, avec annulation coopérative puis arrêt forcé, détection des orphelins, protection des résultats et limites mémoire.

Ce banc est **autonome** : il utilise une mini-table `execution` (mêmes colonnes utiles que le §7, plus un pointeur de résultat) dans un SQLite temporaire. Il ne modifie ni la base du projet, ni `src/`, ni la configuration du dépôt.

## Lancer

Depuis la racine du dépôt (ou d'un dossier quelconque contenant `benchmarks/`) :

```bash
uv run python -m benchmarks.s2_executions --quick --out s2-quick.json    # test de fumée, environ 30 s
uv run python -m benchmarks.s2_executions --out s2-report-windows.json   # run complet, quelques minutes
uv run pytest benchmarks/s2_executions/tests                              # tests du banc
```

Hors dépôt : `pip install -r benchmarks/s2_executions/requirements.txt`, puis les mêmes commandes avec `python -m` et `python -m pytest`.

Options : `--scenario NOM` (répétable), `--list`, `--keep`, `--workdir DOSSIER`. Le code de sortie est 1 si un constat est en échec. Pour le run complet : environ 2 Go de RAM libre, 1 Go de disque, et **machine au repos**.

## Scénarios et critères (provisoires)

| Scénario | Question | Constat automatique |
|---|---|---|
| `claim_contention` | Prise atomique sous contention (1 « API » + 4 workers, battements, progression) ? | 0 doublon, 0 perte, p95 de prise ≤ 50 ms |
| `orphans` | Détection d'un worker tué (battement, sortie de processus) ? Reprise ? **Un zombie peut-il remplacer le résultat d'une tentative plus récente ?** | détection ≤ seuil + balayage + battement + 0,5 s ; sortie de processus ≤ 1 s ; reprise en tentative 2 ; zombie en `lost_ownership` ; résultat de la tentative 2 intact, un seul objet publié, aucun scratch résiduel |
| `cancellation` | Annulation coopérative rapide ? Arrêt forcé de tout l'arbre ? | p95 ≤ 0,5 s ; aucun processus restant ; total ≤ délai de grâce + 2 s |
| `memory_watchdog` | Le garde-fou RSS arrête-t-il proprement un worker trop gourmand ? De combien dépasse-t-il ? | échec propre `resource.memory_exceeded` ; dépassement mesuré (information) |
| `memory_os_limit` | La limite **par processus** du système est-elle effective ? Que deviennent NumPy et DuckDB ? | limite effective ; comportement par bibliothèque (information) |
| `memory_limit_semantics` | **Que borne réellement chaque mécanisme ?** Un worker lance 2 fils de 0,6 L (somme 1,2 L). | chaque mécanisme se comporte comme déclaré dans `limits.py` |
| `duckdb_budget` | Le `memory_limit` de DuckDB tient-il (débordement sur disque) ? | résultat exact, pas d'arrêt par le garde-fou |
| `parent_death` | Les workers ET leurs descendants meurent-ils avec le superviseur ? | workers disparus en ≤ 3 s ; descendants contrôlés séparément (aucun survivant) |
| `spawn_latency` | Coût de démarrage d'un worker (processus par exécution, ou pool) ? | information |

## Protocoles implémentés

**Identité des workers (`supervisor.py`).** Le libellé fourni à `spawn()` sert uniquement à identifier le worker dans les rapports. Chaque lancement reçoit un identifiant d'instance UUID distinct, utilisé pour la propriété en base et les opérations de supervision. Les fichiers `.stats.json` et `.log` sont nommés avec cet identifiant opaque, jamais avec le libellé fourni. Deux superviseurs peuvent donc lancer le même libellé dans le même répertoire sans se confondre ni écraser leurs fichiers ; le rapport conserve le libellé lisible et expose aussi `worker_instance_id` pour le diagnostic.

**1. Démarrage confiné (`confine.py`).** Un worker ne s'exécute jamais hors de son conteneur.
- *Windows* : `CreateProcess` en état **suspendu** → `AssignProcessToJobObject` → **confirmation** par `IsProcessInJob` → reprise (`NtResumeProcess` via psutil). Si le rattachement ou la confirmation échoue, le processus est arrêté **avant d'avoir exécuté la moindre instruction**, et le job est fermé.
- *POSIX* : `setsid` est exécuté par le fils avant `exec` : il est dans son groupe de processus dès son premier instant ; l'arrêt vise le groupe entier.
- Limite connue : si le superviseur meurt exactement entre la création suspendue et le rattachement, un processus suspendu (donc inoffensif) peut subsister.

**2. Cycle d'écriture des résultats (`objects.py`, architecture §6.1).** Aucun fichier de résultat n'est partagé entre tentatives.
1. chaque tentative écrit dans **son** dossier `scratch/{exécution}/attempt-{n}/` ;
2. avant publication, **contrôle de propriété** (`still_owner`) : sinon rien n'est promu ;
3. `fsync`, SHA-256, puis **création atomique sans écrasement** du nom final par lien physique (`os.link`) dans `objects/ab/cd/{sha}` ; si l'objet existe déjà, son contenu est re-vérifié avant déduplication ;
4. une **seule instruction SQL gardée** (worker, tentative, état `running`) enregistre l'état ET le pointeur `result_sha256`.
Une ancienne tentative ne peut donc, au pire, que déposer un objet non référencé ; elle ne peut jamais remplacer le résultat d'une tentative plus récente.

**3. Perte de propriété (`worker.py`).** Dès que le battement de cœur ou une écriture de progression est refusé : le worker **interrompt** le travail (`should_cancel()` devient vrai, `progress()` lève `OwnershipLost`), **ne publie rien**, **n'essaie pas de modifier l'état** de l'exécution, nettoie son scratch et signale l'issue `lost_ownership`. Une tâche non interruptible qui se termine plus tard est traitée de la même façon (contrôle avant publication). En production, le superviseur doit en plus **arrêter le processus** d'un worker qu'il déclare orphelin quand ce processus est local et vivant ; le garde en base est le filet quand ce n'est pas possible.

**4. Limites mémoire : trois choses différentes (`limits.py`).** La limite par processus demandée par l'architecture (§4.6) **ne borne pas l'arbre de processus d'un worker**.

| Mécanisme | Plateforme | Portée | Ce qui est mesuré | Application | Borne l'arbre ? |
|---|---|---|---|---|---|
| `rlimit_as` | POSIX | **par processus** | espace d'adressage virtuel | noyau : l'allocation échoue | non |
| `job_process_memory` (`JOB_OBJECT_LIMIT_PROCESS_MEMORY`) | Windows | **par processus** | mémoire validée (commit) | noyau : l'allocation échoue | non |
| `job_aggregate_memory` (`JOB_OBJECT_LIMIT_JOB_MEMORY`) | Windows | **agrégée** (tout le job) | mémoire validée cumulée | noyau : l'allocation échoue | oui |
| `rss_watchdog` | toutes | somme de l'arbre, **échantillonnée** | RSS cumulée | superviseur : arrêt après détection | oui, avec dépassement possible |
| `memory_limit` de DuckDB | toutes | par instance DuckDB | tampons DuckDB | débordement sur disque ou échec | non |
| cgroup v2 `memory.max` | Linux | agrégée | mémoire du cgroup | noyau : OOM dans le groupe | oui (sondé seulement) |

## Tests (`tests/`)

`test_store` (file et garde de propriété) · `test_supervisor_identity` (identifiants d'instance et isolation des artefacts) · `test_results` (scratch par tentative, promotion, zombie) · `test_ownership` (perte de propriété) · `test_confinement` (protocole de démarrage, arbre de processus, deux tests Windows) · `test_limits` (limites par processus ou agrégée) · `test_report` (les constats détectent les anomalies) · `test_workers_e2e` (contention avec de vrais workers). Les tests propres à Windows sont ignorés ailleurs.

## Limites connues

- `_win.py` est exercé sur un runner Windows dans la CI (`uv run pytest benchmarks/s2_executions/tests`) : les tests spécifiques vérifient le démarrage réellement suspendu, l'appartenance au Job Object, l'isolation vis-à-vis des processus étrangers et l'arrêt de l'arbre. L'auteur ne dispose pas d'un environnement Windows local de validation ; la preuve d'exécution est donc le runner `windows-latest` de GitHub Actions.
- RLIMIT_AS limite l'espace d'adressage *virtuel* : DuckDB y échoue bien avant la limite voulue quand elle est basse.
- `PR_SET_PDEATHSIG` (Linux) est lié au *thread* parent : `Supervisor.spawn()` refuse donc les lancements protégés depuis un thread secondaire. Le worker vérifie aussi que le PID parent n'a pas changé pendant l'installation du signal.
- `PR_SET_PDEATHSIG` ne tue que le worker qui l'installe : il ne propage pas automatiquement le signal à ses propres descendants. Le scénario `parent_death` lance maintenant un descendant réel par worker et les mesure séparément. Tant qu'un mécanisme Linux de confinement agrégé (par exemple un cgroup v2 dédié, avec contrôle des permissions et arrêt effectif du groupe) n'est pas implémenté et validé, le constat `parent_death.descendants_die_with_supervisor` doit rester en échec si un descendant survit. Le groupe POSIX seul permet au superviseur vivant de tuer l'arbre, mais ne fournit aucun nettoyage automatique quand ce superviseur disparaît brutalement.
- PostgreSQL (`FOR UPDATE SKIP LOCKED`) n'est pas couvert ; la durabilité du répertoire après publication (fsync du dossier) n'est pas exercée ; la promotion par lien physique exige que scratch et objects soient sur le même système de fichiers ; les horodatages du spike sont des secondes epoch.
- La collecte des objets orphelins n'est pas implémentée. En particulier, une annulation arrivée après la promotion du fichier mais avant la finalisation SQL laisse un objet non référencé dans `objects/` : le pointeur SQL reste nul et l'état est correctement `cancelled`, mais l'espace disque n'est pas récupéré. Ne pas supprimer ces fichiers sans mécanisme de collecte coordonné avec les publications concurrentes, car un objet adressé par contenu peut être partagé par plusieurs exécutions.
- Les temps mesurés sont propres à la machine ; seuls les constats pass/fail sont reproductibles d'un run à l'autre.
