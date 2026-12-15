# Plan de tests — intégration systemd T-008 S2

- **Statut :** plan de validation préalable au backend de production.
- **Architecture retenue :** unité systemd utilisateur persistante pour le superviseur; unité `.service` transitoire par worker.
- **Contrat :** `docs/T008_SYSTEMD_BACKEND_CONTRACT.md`.
- **ADR :** `docs/adr/0010-systemd-worker-lifecycle.md`.
- **Plateforme runtime :** Linux, systemd utilisateur fonctionnel et cgroup v2.
- Les tests mockés valident les décisions du code; ils ne prouvent jamais le comportement réel de systemd.

## 1. Contrat readiness

Le superviseur crée un socket Unix local dans un répertoire temporaire privé (0700), socket 0600, avec un jeton aléatoire propre à la tentative. Le worker envoie un seul message JSON borné à 4 Kio : version, génération, UUID worker, jeton, PID et nom exact de l'unité.

Le superviseur valide le jeton et les identités, les credentials du pair lorsqu'ils sont disponibles, le PID annoncé, le nom d'unité, l'état systemd et l'appartenance de ce PID au `ControlGroup` exact. Le canal est à usage unique et son timeout repose sur une horloge monotone. Toute divergence ferme le démarrage et déclenche le nettoyage de l'unité.

## 2. Tests unitaires déterministes

1. Parsing des propriétés systemd indépendamment de l'ordre; rejet des champs absents, dupliqués ou malformés.
2. Validation fail-closed de `MainPID`, `ActiveState`, `ControlGroup`, `KillMode`, `MemoryMax`, `BindsTo` et `After`.
3. Sérialisation et validation du message readiness; rejet mauvais jeton, mauvaise génération, UUID, PID ou unité.
4. Rejet des messages surdimensionnés, doublons et readiness tardive.
5. Validation des chemins cgroup et lecture de `memory.current` / `memory.max`.
6. Transitions de handle : création, démarrage, prêt, actif, arrêt, état terminal et échec.
7. Attente bornée avec horloge monotone injectée; pas de sommeil réel.
8. Identifiants et noms d'unité uniques; arguments sans shell.

## 3. Tests simulés du contrôleur

1. systemd-run/systemctl absent, indisponible ou code retour non nul.
2. Échec avant création et échec après création potentielle de l'unité.
3. Timeout de démarrage ou readiness, socket fermée, payload invalide.
4. Worker terminé avant readiness ou juste après readiness.
5. PID absent, PID différent de MainPID, PID hors du cgroup, unité inattendue.
6. Mauvaise génération ou dépendance vers une autre unité superviseur.
7. Échec de l'arrêt, timeout et erreur de récolte; préserver l'erreur initiale et joindre les erreurs de nettoyage.
8. Annulation avant lancement, pendant readiness et après readiness.
9. Arrêt idempotent d'une unité déjà inactive; `close()` ne détache jamais une unité active.
10. Arrêt d'un worker sans affecter les autres workers ni une autre génération.

## 4. Tests runtime réels Linux/systemd — obligatoires

Ces tests sont conditionnés à la présence de systemd utilisateur, de cgroup v2 et des contrôleurs requis. Si l'environnement n'est pas admissible, le résultat doit être indiqué « non démontré »; il ne doit pas être compté comme réussite.

1. Démarrage réel d'une unité worker et validation du MainPID, ControlGroup et readiness.
2. Validation des propriétés `BindsTo`, `After`, `KillMode=control-group`, `Restart=no` et `MemoryMax`.
3. Confirmation via `/proc/<MainPID>/cgroup` de l'appartenance exacte.
4. Arrêt normal du superviseur : tous ses workers s'arrêtent.
5. SIGKILL du MainPID superviseur : tous les workers liés et descendants disparaissent.
6. Arrêt d'un worker parmi plusieurs : les autres workers restent actifs.
7. Descendant qui crée une nouvelle session : il disparaît avec l'unité worker.
8. Créations simultanées : unités et identités distinctes, aucun croisement de readiness.
9. Générations successives : aucun worker ancien rattaché à la nouvelle génération.
10. Arrêt du gestionnaire systemd utilisateur / de la session : état et nettoyage explicitement observés.
11. Limite mémoire : `memory.current` observé, `memory.max` appliqué et dépassement contrôlé sans tuer les autres unités.
12. Échec après création d'unité : aucun worker ni unité résiduel.

## 5. Non-régression Windows

Aucune modification fonctionnelle du backend Windows. Vérifier sur Windows CI et, si nécessaire, localement :
- création du worker suspendu;
- rattachement au Job Object avant reprise;
- confirmation de l'appartenance;
- terminaison de l'arbre via Job Object / kill-on-close;
- comportement inchangé de wait, returncode et close.

## 6. Critères de sortie

- Tests unitaires et simulés entièrement verts.
- Tests runtime exécutés sur un hôte admissible; aucun test critique silencieusement ignoré.
- Disparition prouvée des workers et descendants après arrêt normal et SIGKILL du superviseur.
- Isolation multi-workers, multi-générations et création concurrente démontrée.
- Readiness authentifiée et cgroup confirmé.
- Mémoire mesurée depuis le cgroup réel.
- CI Linux, Windows et PostgreSQL verte sur le HEAD final.
- `docs/QUALITY_REVIEW.md` et `docs/HANDOFF.md` mis à jour avec commits et preuves exacts.

## 7. Ordre d'implémentation

1. Stabiliser le contrat commun du handle et ses transitions.
2. Ajouter le contrôleur systemd derrière une interface injectable et ses tests simulés.
3. Compléter les probes runtime réels et résoudre les scénarios multi-workers / arrêt superviseur.
4. Implémenter le backend systemd et la readiness authentifiée.
5. Adapter le superviseur et le watchdog cgroup, sans modifier le chemin Windows.
6. Exécuter les tests complets, relire le diff et actualiser les fiches.
7. Ne pas fusionner vers `main` avant la preuve C9/C10, CI verte, revue finale et accord explicite.
