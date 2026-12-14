# Registre de revue qualité — T-008 S2

Ce document est le registre central de l'audit. Chaque constat doit rester traçable jusqu'à une preuve, un test, une correction et une validation CI. Un constat n'est pas considéré comme corrigé simplement parce qu'une proposition d'architecture existe.

## Référence d'audit

- Branche : `spike/t-008-s2-v2-review`
- Commit inspecté : `f6d95b562aec18e07c242aca06bd05d476a6964a`
- CI de référence : `49381837253` (CI) et `49381837577` (diagnostic systemd), succès sur ce commit.
- Portée : prototype isolé `benchmarks/s2_executions`, tests associés et documentation T-008.
- État général : audit en cours; aucune fusion vers `main`.

## Registre des constats

| ID | Priorité | Constat / preuve actuelle | Risque | Action requise | Statut |
|---|---|---|---|---|---|
| T008-S2-AUD-01 | P1 | `WorkerHandle` ne conserve qu'un `popen`; `alive()`, `wait_all()`, `kill()` et le watchdog s'appuient sur ce processus. | Une architecture launcher/systemd pourrait confondre le PID du lanceur et celui du worker réel. | Définir les identités launcher, worker et scope; préserver l'API d'attente et de nettoyage; ajouter tests de démarrage/fin. | Ouvert |
| T008-S2-AUD-02 | P1 | `Supervisor.spawn()` appelle `platform_ops.spawn(cmd)` pour démarrer directement le module worker. Le bootstrap systemd existe séparément et n'est pas intégré à ce chemin. | Le mécanisme systemd testé isolément n'est pas le mécanisme réellement utilisé par le superviseur. | Concevoir et tester l'intégration end-to-end avant activation; conserver le chemin Windows. | Ouvert |
| T008-S2-AUD-03 | P1 | `Supervisor._loop()` mesure `tree_rss_mb(handle.popen.pid)` avec psutil. | Les descendants détachés peuvent échapper au parcours de l'arbre; ce calcul ne mesure pas l'usage du cgroup systemd. | Pour le chemin cgroup, lire et valider `memory.current` / `memory.max`; documenter le fallback et les limites. | Ouvert |
| T008-S2-AUD-04 | P1 | Le probe systemd vérifie scope, `MemoryMax`, mort du superviseur et descendant détaché; il démarre toutefois son worker de test directement dans le scope. Les tests bootstrap sont unitaires/mockés. | La chaîne launcher → bootstrap → worker n'est pas prouvée en conditions réelles. | Ajouter un test d'intégration de la chaîne réelle, avec readiness, échec de bootstrap, arrêt et nettoyage. | Ouvert |
| T008-S2-AUD-05 | P1 | Le contrat de `die_with_parent` POSIX s'appuie sur le parent/thread qui lance le worker; le probe systemd ajoute une relation parent/launcher différente. | Une protection parent-death mal attachée peut laisser des scopes ou workers orphelins. | Spécifier le propriétaire du scope et la réaction à la mort de chaque acteur; tester les courses de démarrage et d'arrêt. | À vérifier dans le design |
| T008-S2-DOC-01 | P2 | Le registre central `docs/QUALITY_REVIEW.md` était absent de la branche. | Les constats et validations ne sont pas centralisés et peuvent être perdus entre séances. | Créer et maintenir ce registre à chaque lot. | Corrigé dans ce lot documentaire |
| T008-S2-DOC-02 | P2 | `docs/HANDOFF.md` présentait T-008 comme une tâche future, alors que le spike S2 est déjà implémenté et testé. | Reprise de séance erronée et risque de répéter ou omettre des travaux. | Actualiser l'état, les preuves et les prochaines étapes. | Corrigé dans ce lot documentaire |

## Contrat de validation pour les prochains lots

- Tests de démarrage : succès, échec launcher, échec systemd-run, bootstrap refusé, timeout de readiness.
- Identité : PID launcher distinct du PID worker si nécessaire; le worker réel doit être validé avant d'annoncer le démarrage.
- Fin/arrêt : sortie normale, crash worker, annulation, timeout, fermeture du superviseur, mort du superviseur.
- Confinement : appartenance réelle au scope, `MemoryMax` effectif, descendants détachés arrêtés.
- Mémoire : mesure cgroup pour le scope; ne pas présenter la somme RSS psutil comme équivalente.
- Non-régression Windows : Job Object, lancement suspendu, appartenance confirmée avant reprise, kill-on-close.
- Documentation : mise à jour de ce registre et de `docs/HANDOFF.md` dans chaque lot.

## Journal des lots

### Lot DOC-01 — rétablissement du suivi documentaire

- Ajout de ce registre.
- Actualisation de `docs/HANDOFF.md` avec le véritable état T-008, les constats ouverts et les validations de référence.
- Aucun code d'exécution modifié.
- Tests non relancés pour ce lot documentaire; la CI antérieure reste une preuve uniquement pour le commit de référence.
