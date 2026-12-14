# Registre de revue qualité — T-008 S2

Ce document est le registre central de l'audit. Chaque constat doit rester traçable jusqu'à une preuve, un test, une correction et une validation CI. Un constat n'est pas considéré comme corrigé simplement parce qu'une proposition d'architecture existe.

## Référence d'audit

- Branche : `spike/t-008-s2-v2-review`
- Dernier commit documentaire : `d3704969440ec6b08591cd4ee6530e2cc945a8a1`
- Commit de code inspecté : `f6d95b562aec18e07c242aca06bd05d476a6964a`
- CI du commit documentaire : run `49389921237`, succès Windows, Ubuntu, PostgreSQL et diagnostic Linux systemd.
- Portée : prototype isolé `benchmarks/s2_executions`, tests associés et documentation T-008.
- État général : audit en cours; aucune fusion vers `main`.

## Registre des constats

| ID | Priorité | Constat / preuve actuelle | Risque | Action requise | Statut |
|---|---|---|---|---|---|
| T008-S2-AUD-01 | P1 | `WorkerHandle` ne conserve qu'un `popen`; `alive()`, `wait_all()`, `kill()` et le watchdog s'appuient sur ce processus. Des scénarios lisent aussi directement `handle.popen.poll()/returncode/wait()`. | Une architecture launcher/systemd pourrait confondre le PID du lanceur et celui du worker réel; une migration partielle casse les scénarios. | Définir les identités launcher, worker et scope; inventorier et migrer explicitement tous les consommateurs; préserver les garanties de fin et code retour. | Ouvert |
| T008-S2-AUD-02 | P1 | `Supervisor.spawn()` appelle `platform_ops.spawn(cmd)` pour démarrer directement le module worker. Le bootstrap systemd existe séparément et n'est pas intégré à ce chemin. | Le mécanisme systemd testé isolément n'est pas le mécanisme réellement utilisé par le superviseur. | Concevoir et tester l'intégration end-to-end avant activation; conserver le chemin Windows. | Ouvert |
| T008-S2-AUD-03 | P1 | `Supervisor._loop()` mesure `tree_rss_mb(handle.popen.pid)` avec psutil. | Les descendants détachés peuvent échapper au parcours de l'arbre; ce calcul ne mesure pas l'usage du cgroup systemd. | Pour le chemin cgroup, lire et valider `memory.current` / `memory.max`; documenter le fallback et les limites. | Ouvert |
| T008-S2-AUD-04 | P1 | Le probe systemd vérifie scope, `MemoryMax`, mort du superviseur et descendant détaché; il démarre toutefois son worker de test directement dans le scope. Les tests bootstrap sont unitaires/mockés. | La chaîne launcher → bootstrap → worker n'est pas prouvée en conditions réelles. | Ajouter un test d'intégration de la chaîne réelle, avec readiness, échec de bootstrap, arrêt et nettoyage. | Ouvert |
| T008-S2-AUD-05 | P1 | Le contrat de `die_with_parent` POSIX s'appuie sur le parent/thread qui lance le worker; le probe systemd ajoute une relation parent/launcher différente. | Une protection parent-death mal attachée peut laisser des scopes ou workers orphelins. | Spécifier le propriétaire du scope et la réaction à la mort de chaque acteur; tester les courses de démarrage et d'arrêt. | À vérifier dans le design |
| T008-S2-AUD-06 | P1 | `confine.launch_confined()` attache et vérifie le PID retourné par `spawn()` (`popen.pid`) avant `resume()`. Le test de confinement réel vérifie aussi que ce PID est le worker. | Un launcher `systemd-run` n'est pas nécessairement le processus de charge à confiner; réutiliser l'abstraction actuelle sans redéfinir le contrat pourrait ne vérifier que le launcher et laisser le worker hors du périmètre validé. | Définir un protocole de confinement distinct pour le scope systemd : création du scope, validation de l'unité/cgroup et de la limite, publication du PID worker, readiness, puis lancement effectif; conserver `launch_confined` pour le chemin existant. | Ouvert |
| T008-S2-DOC-01 | P2 | Le registre central `docs/QUALITY_REVIEW.md` était absent de la branche. | Les constats et validations ne sont pas centralisés et peuvent être perdus entre séances. | Créer et maintenir ce registre à chaque lot. | Corrigé dans DOC-01 |
| T008-S2-DOC-02 | P2 | `docs/HANDOFF.md` présentait T-008 comme une tâche future, alors que le spike S2 est déjà implémenté et testé. | Reprise de séance erronée et risque de répéter ou omettre des travaux. | Actualiser l'état, les preuves et les prochaines étapes. | Corrigé dans DOC-01 |

## Contrat de validation pour les prochains lots

- Démarrage : succès, échec launcher, échec systemd-run, bootstrap refusé, timeout de readiness.
- Identité : distinguer PID du launcher, PID worker et unité scope; valider le worker réel avant d'annoncer le démarrage.
- Confinement : ne pas déclarer le worker confiné sur la seule appartenance du launcher; vérifier cgroup réel, descendants et `MemoryMax`.
- Fin/arrêt : sortie normale, crash worker, annulation, timeout, fermeture du superviseur, mort du superviseur.
- Mémoire : mesure cgroup pour le scope; ne pas présenter la somme RSS psutil comme équivalente.
- Non-régression Windows : Job Object, lancement suspendu, appartenance confirmée avant reprise, kill-on-close.
- Compatibilité : inventorier les consommateurs directs de `handle.popen` dans les scénarios et tests avant de changer `WorkerHandle`.
- Documentation : mise à jour de ce registre et de `docs/HANDOFF.md` dans chaque lot.

## Journal des lots

### Lot DOC-01 — rétablissement du suivi documentaire

- Ajout de ce registre.
- Actualisation de `docs/HANDOFF.md` avec le véritable état T-008, les constats ouverts et les validations de référence.
- Aucun code d'exécution modifié.
- CI antérieure : non applicable au commit documentaire d'origine; une nouvelle exécution a ensuite été confirmée.

### Lot AUD-02 — audit du contrat de confinement et des consommateurs

- Inspection de `supervisor.py`, `confine.py`, `platform_ops.py`, `_posix.py`, `scenarios.py` et des tests de confinement, identité, limites et bootstrap systemd.
- Confirmation : `launch_confined` attache/vérifie `popen.pid`; le chemin Linux actuel utilise le PID comme PGID; le test de confinement vérifie explicitement ce PID.
- Confirmation : plusieurs scénarios utilisent directement `handle.popen` pour `poll()`, `wait()` et `returncode`.
- Ajout du constat `T008-S2-AUD-06` sur le risque de valider le launcher au lieu du worker.
- Aucun code d'exécution modifié dans ce lot.
- CI du commit documentaire parent `d370496` : run `49389921237`, succès des quatre jobs.
- Suite prévue : spécification du protocole et tests d'intégration avant implémentation.
