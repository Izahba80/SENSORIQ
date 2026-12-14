# Registre de revue qualité — T-008 S2

Ce document est le registre central de l'audit. Chaque constat doit rester traçable jusqu'à une preuve, un test, une correction et une validation CI. Un constat n'est pas considéré comme corrigé simplement parce qu'une proposition d'architecture existe.

## Référence d'audit

- Branche : `spike/t-008-s2-v2-review`
- Commit documentaire précédent : `ab6cffb5485edfd38dc0aeb50152e67a89edff19`
- CI précédente : run `49390527328` à vérifier; au dernier contrôle, le diagnostic Linux et PostgreSQL étaient réussis, les jobs Ubuntu et Windows étaient encore en cours.
- Portée : prototype isolé `benchmarks/s2_executions`, tests associés et documentation T-008.
- État général : audit en cours; aucune fusion vers `main`.

## Registre des constats

| ID | Priorité | Constat / preuve actuelle | Risque | Action requise | Statut |
|---|---|---|---|---|---|
| T008-S2-AUD-01 | P1 | `WorkerHandle` ne conserve qu'un `popen`; `alive()`, `wait_all()`, `kill()` et le watchdog s'appuient sur ce processus. Des scénarios lisent directement `handle.popen.poll()/returncode/wait()`. | Confusion PID launcher/worker et régression des scénarios. | Distinguer les identités et migrer explicitement les consommateurs; préserver l'attente et le code retour. | Ouvert |
| T008-S2-AUD-02 | P1 | `Supervisor.spawn()` démarre directement le worker; le bootstrap systemd n'est pas intégré. | Le chemin testé isolément n'est pas le chemin réellement utilisé. | Intégrer et prouver la chaîne end-to-end avant activation. | Ouvert |
| T008-S2-AUD-03 | P1 | Le watchdog utilise `tree_rss_mb(handle.popen.pid)`. | Descendants détachés absents du calcul; RSS ne mesure pas le cgroup. | Lire `memory.current` dans le cgroup validé et rapporter la mesure exacte. | Ouvert |
| T008-S2-AUD-04 | P1 | Le probe systemd ne teste pas la chaîne réelle superviseur → launcher → bootstrap → worker. | Orphelins ou readiness erronée non détectés. | Ajouter tests d'intégration réels avec échecs, annulation et nettoyage. | Ouvert |
| T008-S2-AUD-05 | P1 | La sémantique `die_with_parent` dépend du parent direct; le probe utilise un launcher. | Protection attachée au mauvais propriétaire. | Prouver la propriété du scope et la réaction à la mort du superviseur/launcher. | À vérifier |
| T008-S2-AUD-06 | P1 | `confine.launch_confined()` attache/vérifie `popen.pid`; ce contrat ne distingue pas launcher et worker. | Validation du launcher au lieu du processus de charge. | Ajouter une interface systemd dédiée qui valide le scope et le worker réel; conserver le chemin Windows. | Ouvert |
| T008-S2-DOC-01 | P2 | Registre central initialement absent. | Perte de traçabilité. | Maintenir le registre à chaque lot. | Corrigé |
| T008-S2-DOC-02 | P2 | Passation initialement obsolète. | Reprise erronée. | Actualiser la passation à chaque lot. | Corrigé |

## Décision de conception proposée

Voir [ADR-0010 — Intégration systemd du cycle de vie des workers T-008 S2](adr/0010-systemd-worker-lifecycle.md).

Le contrat proposé distingue launcher PID, worker PID et scope unit. Le launcher reste l'enfant récolté par le superviseur; le worker publie une readiness liée à l'instance après son initialisation; le bootstrap valide l'appartenance exacte et `MemoryMax`; l'arrêt et la mesure mémoire portent sur le scope/cgroup entier. Windows Job Object reste inchangé.

Cette proposition n'est pas encore implémentée ni acceptée par les tests. Les questions ouvertes de l'ADR — notamment décès anormal du launcher, comportement du client `systemd-run --scope` et transport readiness — doivent être prouvées avant activation.

## Contrat de validation

- Démarrage réel et readiness avec PID worker vérifié dans le cgroup.
- Échec systemd-run, bootstrap, mismatch cgroup/mémoire et timeout : aucun processus résiduel.
- Annulation au démarrage et après readiness; sortie normale; crash; mort launcher/superviseur.
- Descendants détachés arrêtés par le scope.
- Surveillance via `memory.current` pour le chemin systemd.
- Non-régression Windows Job Object.
- CI complète Linux/Windows/PostgreSQL.
- Mise à jour de ce registre et de `docs/HANDOFF.md` dans chaque lot.

## Journal des lots

### DOC-01 — rétablissement du suivi documentaire
Registre créé et passation actualisée; aucun code d'exécution modifié.

### AUD-02 — audit du contrat de confinement
Inspection du superviseur, confinement POSIX, scénarios et tests; ajout du constat AUD-06 sur le risque de valider le launcher plutôt que le worker.

### DESIGN-03 — protocole d'intégration systemd proposé
- Ajout de l'ADR-0010 avec identités, séquence de démarrage, readiness, gestion des échecs, mémoire cgroup et tests d'acceptation.
- Mise à jour du registre et de la passation.
- Aucun code d'exécution modifié.
- Les décisions de l'ADR restent une proposition; l'intégration n'est pas encore validée.
