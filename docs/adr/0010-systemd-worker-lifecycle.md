# ADR-0010 — Intégration systemd du cycle de vie des workers T-008 S2

- **Statut** : proposition de conception à valider par les tests d'intégration
- **Date** : 2026-12-14
- **Portée** : Linux / cgroup v2 uniquement; le chemin Windows Job Object reste inchangé
- **Contexte** : T-008 S2

## Contexte et problème

Le superviseur actuel lance directement `benchmarks.s2_executions.worker` et traite le PID de son `Popen` comme PID du worker. Le confinement POSIX actuel repose sur un groupe de processus. Ce mécanisme ne contient pas un descendant qui crée une nouvelle session.

Le bootstrap `systemd_scope_bootstrap` sait vérifier l'appartenance du processus courant au scope attendu et contrôler `MemoryMax` / `memory.max`, mais il n'est pas appelé par `Supervisor.spawn()`. Le probe de cycle de vie prouve le comportement du scope et le nettoyage d'un descendant détaché, mais ne prouve pas encore la chaîne complète du superviseur.

## Proposition de cycle de vie

Le chemin Linux systemd devra distinguer trois identités :

- **launcher PID** : processus enfant direct du superviseur, dont le `Popen` est attendu/récolté par le superviseur;
- **worker PID** : processus qui exécute effectivement `benchmarks.s2_executions.worker`, publié après son initialisation et conservé après `exec`;
- **scope unit** : nom unique, validé et non dérivé d'une entrée utilisateur, associé à une seule tentative.

Le flux proposé :

1. Le superviseur crée un identifiant d'instance et un nom d'unité systemd uniques; il prépare un canal de readiness privé, associé à cette instance.
2. Le launcher, enfant direct du superviseur, installe sa protection parent-death avant toute opération asynchrone et vérifie la course de remplacement du parent.
3. Le launcher demande à systemd de créer le scope avec `MemoryMax` lorsque la limite agrégée est configurée.
4. Le scope démarre `systemd_scope_bootstrap`, avec le nom d'unité et la limite attendue.
5. Le bootstrap vérifie son appartenance exacte au cgroup annoncé par systemd et vérifie `MemoryMax` ainsi que `memory.max`; en cas de divergence, il échoue fermé.
6. Le bootstrap remplace son processus par le worker via `exec`, ce qui conserve le PID.
7. Le worker publie un message de readiness authentifiable par l'instance (PID, worker instance ID, scope unit). Le superviseur valide le message, vérifie que le PID existe encore et confirme son appartenance au cgroup du scope avant de retourner un handle prêt.
8. Le launcher reste le processus attendu par le superviseur pendant toute la vie du worker; sa fin fournit le code de sortie du client de scope.
9. En cas d'annulation, de dépassement mémoire ou de fermeture, le superviseur arrête le scope entier, attend/récolte le launcher et vérifie la disparition du worker et de ses descendants.
10. À la mort du superviseur, le signal parent-death du launcher déclenche l'arrêt du scope. Le worker ne doit pas être considéré comme protégé par le seul lien parent direct si ce parent est le client `systemd-run`; la propriété du scope reste la garantie de nettoyage du groupe.

## Contrat du handle

Le handle Linux doit exposer explicitement :

- le `Popen` du launcher, utilisé pour `poll()`, `wait()` et le code de sortie;
- le PID du worker, après readiness;
- l'identité du scope et les chemins cgroup validés;
- une opération de lecture mémoire cgroup (`memory.current`) et une opération d'arrêt du scope.

Le handle Windows conserve son `Popen` worker et son Job Object. Aucun changement du démarrage suspendu, de la confirmation d'appartenance ou de `KILL_ON_JOB_CLOSE` n'est autorisé par cette proposition.

Les consommateurs directs de `handle.popen` dans les scénarios/tests doivent être inventoriés. L'API de compatibilité ne doit pas laisser croire que le PID du launcher est le PID du worker.

## Readiness et échecs

Le canal de readiness doit être privé à l'instance, atomique et borné par un timeout. Un simple fichier partagé sans jeton d'instance, ou l'existence du processus launcher, ne constitue pas une readiness valide.

Échecs à traiter explicitement :

- systemd-run indisponible ou échec de création du scope;
- timeout de readiness;
- message de readiness absent, invalide ou d'une autre instance;
- PID worker déjà terminé ou hors du cgroup;
- mismatch de `MemoryMax` / `memory.max`;
- erreur pendant le bootstrap ou l'`exec`;
- annulation pendant le démarrage;
- sortie normale, crash worker, mort du launcher et mort du superviseur.

Tout échec après création potentielle du scope doit déclencher une tentative d'arrêt du scope et la récolte du launcher, sans masquer l'erreur initiale.

## Surveillance mémoire

Pour le chemin systemd, la mesure agrégée doit provenir de `memory.current` du cgroup validé, avec `memory.max` relu/contrôlé. `tree_rss_mb(launcher_pid)` ne doit pas être utilisé comme substitut. Les événements et rapports doivent distinguer RSS échantillonnée, mémoire cgroup et limite noyau.

## Tests d'acceptation requis

1. Démarrage réel : launcher → scope → bootstrap → worker, readiness reçue et PID worker confirmé dans le scope.
2. Bootstrap refuse un scope incorrect et ne démarre aucun worker.
3. Timeout/absence de readiness : scope arrêté, launcher récolté, aucun processus résiduel.
4. Annulation pendant le démarrage et après readiness : scope entier arrêté.
5. Sortie normale et crash : code de sortie cohérent, scope nettoyé.
6. Descendant détaché : arrêté par l'arrêt du scope.
7. Dépassement mémoire : lecture cgroup, événement de dépassement et arrêt du scope.
8. Mort du superviseur : launcher détecte parent-death et arrête le scope.
9. Régression Windows : Job Object, reprise seulement après rattachement confirmé, kill-on-close.
10. CI Linux/Windows/PostgreSQL complète.

## Points non négociables avant activation

- Ne pas réutiliser `confine.launch_confined()` en supposant que le PID launcher est le worker confiné.
- Ne pas activer le chemin systemd avant un test d'intégration réel sur un hôte Linux avec systemd utilisateur fonctionnel.
- Ne pas prétendre que le test unitaire mocké du bootstrap prouve le cycle de vie complet.
- Ne pas fusionner vers `main` avant la validation du test d'intégration et de tous les jobs CI.

## Questions à résoudre dans l'implémentation

- Choisir le transport readiness (socket Unix privé ou autre mécanisme local authentifié) et définir son protocole/timeout.
- Définir précisément la réaction au décès anormal du launcher avant et après création du scope.
- Confirmer le comportement du client `systemd-run --scope` si le launcher est interrompu; ajouter un test de preuve plutôt que le supposer.
- Définir le fallback lorsque systemd/cgroup v2 n'est pas disponible : refuser le mode systemd explicite ou utiliser le chemin POSIX historique avec déclaration claire de ses limites.
