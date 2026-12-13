# Points Windows restant à valider

Le code Windows (`_win.py`, `confine.py` côté Windows) a été écrit d'après la documentation Win32 et **n'a jamais été exécuté par son auteur**. Rien de ce qui suit ne doit être considéré comme acquis avant ton run.

Commande de référence : `uv run --with psutil pytest benchmarks/s2_executions/tests` puis le run complet (voir `INSTALL-T008.md`).

| # | Point à valider | Comment le voir | Résultat attendu |
|---|---|---|---|
| 1 | Le module Windows se charge (prototypes ctypes, structures) | `test_confinement.py` s'exécute sans erreur d'import | 9 tests, aucun ignoré |
| 2 | Création suspendue : le worker n'exécute **rien** avant la reprise | `test_windows_process_does_not_run_before_resume` | réussi : marqueur absent avant la reprise, présent après |
| 3 | Rattachement au Job Object et **confirmation** d'appartenance (`IsProcessInJob`) | même test (`contains`, `active_processes() == 1`) et `test_windows_job_does_not_contain_unrelated_processes` | réussis |
| 4 | Reprise du processus (`NtResumeProcess` via psutil) | le worker démarre et prend des exécutions | `claim.exactly_once` en `pass` |
| 5 | Arrêt de **tout l'arbre** (`TerminateJobObject`), y compris un petit-fils créé dès la première instruction | `test_killing_the_worker_kills_its_grandchild`, `test_grandchild_created_on_the_first_instruction_is_confined_too`, constat `cancel.forced_tree_kill` | réussis ; 0 processus restant |
| 6 | Mort des workers avec le superviseur (`KILL_ON_JOB_CLOSE`) | constat `parent_death.workers_die_with_supervisor` | `pass`, ≤ 3 s |
| 7 | Limite **par processus** (`JOB_OBJECT_LIMIT_PROCESS_MEMORY`, mémoire validée) | `memory.os_limit_effective` et `memory.semantics[job_process_memory]` | allocation refusée au-delà de la limite **et** arbre **non** borné (les deux fils passent) |
| 8 | Limite **agrégée** (`JOB_OBJECT_LIMIT_JOB_MEMORY`) | `memory.semantics[job_aggregate_memory]` | arbre borné (un fils échoue ou l'exécution échoue) |
| 9 | Garde-fou RSS (working set) sous Windows | `memory.semantics[rss_watchdog]`, `memory.watchdog_clean_failure`, valeurs de dépassement | arbre arrêté, échec propre `resource.memory_exceeded` |
| 10 | NumPy et DuckDB sous limite de mémoire validée | `memory.os_limit_usable_with_libs` (information) | à noter : seuil à partir duquel ils fonctionnent |
| 11 | SQLite en WAL avec plusieurs processus sous Windows | `claim.exactly_once[NORMAL]` et `[FULL]`, `busy_errors`, p95 | 0 doublon, 0 perte ; noter `busy_errors` et p95 |
| 12 | Promotion atomique (`os.replace`) et nettoyage du scratch malgré les verrous de fichiers | `orphan.zombie_cannot_replace_result` | `pass` : 1 seul objet, 0 fichier de scratch résiduel |
| 13 | Détection des orphelins et fencing sous Windows | `orphan.*` | tous `pass` |
| 14 | Annulation coopérative et forcée | `cancel.*` | `pass` |
| 15 | Exécution dans un job existant (terminal VS Code, CI) : jobs imbriqués | échec éventuel de `attach` (`ConfinementError` ou `OSError`) | à observer ; envoyer la trace si échec |
| 16 | Coût de démarrage d'un worker (processus par exécution ou pool) | `spawn.latency_s` (information) | à noter : p50 et p95 par configuration |

## À envoyer

- `s2-quick-windows.json`, `s2-report-windows.json` (et, si possible, `s2-report-wsl.json`) ;
- la sortie de `pytest` si un test échoue (trace complète) ;
- la version de Windows et de Python (ligne `environment` du rapport).

## Hors périmètre de ce banc (non couvert)

- Mort du superviseur exactement entre création suspendue et rattachement (processus suspendu résiduel).
- PostgreSQL (`FOR UPDATE SKIP LOCKED`) : à couvrir dans la CI d'intégration de la vraie file.
- Durabilité du répertoire après renommage (fsync du dossier) ; cgroups v2 (sondés, non exercés) ; signature et antivirus (peuvent perturber les mesures de temps : lancer machine au repos).
