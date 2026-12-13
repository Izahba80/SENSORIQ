# T-008 (spike S2), révision 2 : rapport des modifications

Suite à la revue technique en six points. **Chaque point était fondé.** Pour le point 5, l'erreur était la mienne : j'avais annoncé « 20 tests » en comptant les 11 tests du dépôt T-001 présents dans mon environnement, alors que le zip n'en livrait que 9.

Le banc reste une expérimentation **autonome** : aucun fichier de `src/`, `tests/`, `pyproject.toml` ou `uv.lock` du dépôt n'est modifié ou requis.

## Vue d'ensemble

| Point | Statut Linux | Reste à valider sous Windows |
|---|---|---|
| 1. Démarrage sans fenêtre non confinée | protocole vérifié (faux objets + arbre réel) | création suspendue, `IsProcessInJob`, reprise |
| 2. Résultats protégés contre les zombies | vérifié (unitaire + vrais processus + mutations) | promotion atomique (`os.replace`) et nettoyage sous verrous Windows |
| 3. Perte de propriété | vérifié (3 chemins de détection testés) | rien de spécifique |
| 4. Limites mémoire distinguées | vérifié (table, drapeaux, expérience) | comportement réel des deux limites de Job Object |
| 5. Tests et reproductibilité | 45 tests collectés, journaux réels | exécution des 45 tests |
| 6. Livrables | fournis | — |

## 1. Démarrage sécurisé sous Windows

**Constat.** `Popen` puis rattachement au Job Object laissait une fenêtre pendant laquelle le worker pouvait s'exécuter, ou lancer un fils, hors confinement. Fondé pour Windows. Sous POSIX il n'y a pas de fenêtre pour l'arbre de processus : le fils exécute `setsid` avant `exec`.

**Correction.**
- `confine.launch_confined` : créer → rattacher → **confirmer l'appartenance** → reprendre ; au moindre échec (rattachement refusé, appartenance non confirmée, interruption), le processus est arrêté avant d'avoir exécuté quoi que ce soit, le conteneur est fermé, et l'erreur d'origine n'est jamais masquée par une erreur de nettoyage.
- `_win.py` : création avec `CREATE_SUSPENDED`, `Containment.contains` (`IsProcessInJob`), reprise par `NtResumeProcess` (via psutil), `active_processes` (comptage du job), indicateurs `KILL_ON_JOB_CLOSE` et `DIE_ON_UNHANDLED_EXCEPTION`, `SetErrorMode` contre les boîtes de dialogue d'erreur.
- `_posix.py` : mêmes méthodes (`contains` par groupe de processus, `active_processes`).
- `supervisor.py` : tous les workers passent par `launch_confined`.

**Tests.** 5 tests du protocole avec de faux objets (ordre, échec de rattachement, appartenance non confirmée, interruption, erreurs de nettoyage) ; 2 tests d'arbre réel (arrêt du worker et de son petit-fils ; petit-fils créé dès la première instruction du worker) ; 2 tests propres à Windows (aucune exécution avant la reprise ; le job ne contient pas un processus étranger). Mutation vérifiée : reprendre avant le rattachement fait échouer le test d'ordre.

**Limite connue.** Si le superviseur meurt exactement entre la création suspendue et le rattachement, un processus suspendu (inoffensif) peut subsister.

## 2. Protection des résultats contre les workers zombies

**Constat.** `TaskContext.note()` écrivait dans un fichier commun à toutes les tentatives. Fondé, et ma vérification précédente ne regardait que l'état en base, pas ce fichier.

**Correction (cycle d'écriture du §6.1).**
- chaque tentative écrit dans son **propre** scratch `scratch/{exécution}/attempt-{n}/` ;
- **contrôle de propriété avant publication** (`store.still_owner`) ;
- **promotion atomique** : `fsync`, SHA-256, `os.replace` vers `objects/ab/cd/{sha}`, sans jamais écraser (`objects.py`) ;
- le résultat n'est plus un fichier mais un **pointeur** `execution.result_sha256`, écrit par la **même instruction SQL gardée** que l'état (worker, tentative, `running`). Au pire, une ancienne tentative dépose un objet non référencé ; elle ne peut jamais remplacer le résultat d'une plus récente.

**Tests.** `test_old_attempt_cannot_replace_the_result_of_a_newer_attempt` reproduit la séquence demandée : la tentative 1 reprend après que la tentative 2 a produit son résultat, y compris dans le **pire cas** où elle promeut son fichier sans contrôle préalable ; le résultat de la tentative 2 reste intact. Même séquence avec de vrais processus (`test_zombie_with_real_processes_cannot_replace_the_result` et constat `orphan.zombie_cannot_replace_result` : résultat `{attempt: 2}`, un seul objet publié, aucun scratch résiduel). Mutations vérifiées : garde de `finish()` neutralisé, contrôle avant publication supprimé, scratch partagé : chacune fait échouer le test visé.

## 3. Perte de propriété et battement de cœur

**Constat.** `Heartbeat.lost_ownership` était mis à jour mais jamais exploité. Fondé.

**Comportement défini** (`worker.run_claim`) :
- le battement de cœur refusé lève `lost_event` et **s'arrête** ;
- `ctx.should_cancel()` devient vrai ; une écriture de progression refusée lève `OwnershipLost` : **interruption contrôlée** ;
- **aucune publication** : ni objet promu, ni pointeur ; le scratch est nettoyé ;
- le worker **n'essaie pas de modifier l'état** ; l'issue est `lost_ownership` (elle remplace l'ancienne issue `fenced`) ;
- une tâche non interruptible qui se termine plus tard est traitée de même (contrôle avant publication) ;
- en production, le superviseur arrête en plus le processus d'un worker local déclaré orphelin ; le garde en base est le filet.

**Tests.** `test_ownership.py` : détection par le battement, par le contrôle avant publication (battement très lent), par une écriture de progression refusée ; chemin normal ; annulation (ne se confond pas avec une perte). Chaque test vérifie que l'état de la tentative 2 est intact, qu'aucun objet n'est publié et que le scratch est vide.

## 4. Limites mémoire Windows

**Constat.** Il fallait distinguer trois choses et ne pas présenter une limite individuelle comme globale. Fondé : mon message précédent parlait de « limites par Job Object » sans le préciser.

**Correction.**
- `limits.py` : table `MECHANISMS` (portée, mesure, application, **borne-t-elle l'arbre ?**), reprise dans chaque rapport JSON (`memory_mechanisms`) et dans le README.
- `JOB_OBJECT_LIMIT_PROCESS_MEMORY` (par processus, mémoire validée) et `JOB_OBJECT_LIMIT_JOB_MEMORY` (agrégée) sont deux réglages **distincts** (`Containment(process_memory_limit_mb=..., aggregate_memory_limit_mb=...)`, mécanismes `job_process_memory` et `job_aggregate_memory`). Le garde-fou RSS est un troisième mécanisme : somme échantillonnée, arrêt après détection.
- Nouveau scénario `memory_limit_semantics` : un worker lance 2 fils de 0,6 L chacun (somme 1,2 L) et on observe qui est borné.

**Résultat Linux** (limite 1024 Mo, 2 fils de 614 Mo) : sans limite, les deux fils passent ; avec `rlimit_as` (par processus), **les deux passent encore** : une limite par processus ne borne pas l'arbre ; seul le garde-fou RSS arrête l'arbre.

**Tests.** `test_limits.py` (7 tests : drapeaux séparés, combinaison, table cohérente, aucun mécanisme « par processus » ne prétend borner l'arbre) et 3 constats automatiques `memory.semantics[...]` qui échouent si un mécanisme se comporte autrement que sa déclaration.

## 5. Couverture des tests et reproductibilité

- **Correction du nombre annoncé** : 9 tests dans le zip précédent. Ils sont désormais **45** : `test_store` 10, `test_confinement` 9, `test_report` 8, `test_limits` 7, `test_ownership` 5, `test_results` 5, `test_workers_e2e` 1. Sous Linux : **43 réussis, 2 ignorés** (tests Windows). Journaux réels : `reports/linux/pytest-collect.txt` et `pytest-run.txt`.
- Les tests vivent dans `benchmarks/s2_executions/tests/` : `uv run pytest` du dépôt ne les collecte pas et ne change donc pas ta CI ; ils se lancent explicitement.
- `conftest.py` rend `benchmarks` importable : plus de réglage `pythonpath`/`mypy_path`.
- Contrôle par mutation : `reports/linux/mutation-checks.txt` (5 régressions volontaires, 5 détections).
- Répétabilité : 3 runs rapides et 2 runs complets, statuts identiques (`reports/linux/repeatability.txt`).
- Vérification sur copie propre du dépôt T-001 : installation sans modifier aucun fichier suivi.

## 6. Autres changements

- Nouvelle colonne `execution.result_sha256` ; le §7 de l'architecture devra aussi recevoir `cancel_requested` et le numéro de tentative (`claim_count`), tous deux utilisés par le banc (à intégrer dans ADR-007).
- Dossiers `objects/` et `scratch/` du superviseur ; option de test `--spawn-child-first` du worker ; `requirements.txt` pour le mode autonome.
- Les constats des scénarios dont une bibliothèque facultative manque sont marqués `skipped`, jamais `pass`.

## Fichiers

- **Nouveaux** : `confine.py`, `limits.py`, `objects.py`, `requirements.txt`, `tests/` (conftest + 7 fichiers), `reports/linux/`.
- **Modifiés** : `_posix.py`, `_win.py`, `platform_ops.py`, `store.py`, `tasks.py`, `worker.py`, `supervisor.py`, `scenarios.py`, `report.py`, `README.md`.
- **Supprimés** (déplacés) : `tests/unit/test_s2_store.py`, `tests/unit/test_s2_workers.py`.
