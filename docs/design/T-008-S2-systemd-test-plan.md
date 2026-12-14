# Plan de tests — intégration systemd T-008 S2

- Statut : plan préalable à l'implémentation.
- ADR : docs/adr/0010-systemd-worker-lifecycle.md.
- Plateforme : Linux avec systemd fonctionnel et cgroup v2.
- Principe : les mocks ne prouvent ni le comportement réel de systemd ni l'absence d'orphelins.

## 1. Contrat readiness proposé

Transport proposé : socket Unix locale créée par le superviseur dans un répertoire temporaire privé (0700), socket 0600. Le superviseur génère un jeton aléatoire propre à la tentative. Le worker envoie un unique message JSON borné à 4 Kio : version, instance ID, jeton, PID worker et nom exact du scope.

Le superviseur accepte le message uniquement si le jeton et l'instance correspondent, si le PID annoncé correspond au pair connecté (credentials du pair lorsque disponibles) et existe encore, si le scope correspond au nom généré, si le PID appartient au cgroup v2 exact et si memory.max correspond à la limite attendue. Le canal est à usage unique; timeout monotone configurable; toute erreur ferme le démarrage et déclenche le nettoyage.

Cette proposition est à tester; ce n'est pas encore une API implémentée.

## 2. Tests unitaires déterministes (sans systemd)

1. Sérialisation et lecture d'un message valide.
2. Rejet du mauvais jeton, autre instance, PID invalide, scope inattendu, message surdimensionné.
3. Rejet d'un doublon et d'une readiness après timeout.
4. Permissions et nettoyage du répertoire/socket.
5. Validation du chemin cgroup et des valeurs memory.current / memory.max.
6. Fichiers absents, erreurs de lecture, valeurs malformées et mémoire illimitée.
7. Horloge monotone injectée; aucun sleep réel.

## 3. Tests contrôleur/launcher simulés

1. systemd-run absent ou code retour non nul.
2. Échec avant création du scope et échec après création potentielle.
3. Timeout, socket fermée, payload invalide.
4. Worker terminé avant readiness ou juste après readiness.
5. PID hors scope ou déjà terminé.
6. Échec d'arrêt du scope et échec de récolte du launcher; conserver l'erreur initiale et joindre les erreurs de nettoyage.
7. Annulation avant lancement, pendant readiness et après readiness.
8. Vérifier l'ordre d'arrêt : arrêter scope, attendre avec borne, forcer si nécessaire, récolter launcher, vérifier l'absence de résidus.

Les mocks vérifient les décisions du contrôleur, pas systemd.

## 4. Tests réels Linux/systemd (gated)

Ces tests ne s'exécutent que si systemd, cgroup v2 et permissions sont présents. Sinon le résultat doit être explicitement « non démontré », jamais transformé en réussite.

1. Chaîne complète superviseur → launcher → scope → bootstrap → worker.
2. Readiness valide, PID worker dans le scope exact et memory.max vérifié.
3. Mauvais scope ou limite : bootstrap refuse avant la charge.
4. Timeout readiness : scope arrêté, aucun processus/unité résiduel.
5. Sortie normale et crash : code retour cohérent, scope nettoyé.
6. Annulation au démarrage et pendant l'exécution.
7. Descendant qui crée une nouvelle session : disparition à l'arrêt du scope.
8. Dépassement mémoire contrôlé : événement/arrêt cgroup observé sans tuer les autres processus du test.
9. Mort brutale du superviseur : scope et descendants disparaissent dans le délai fixé.
10. Mort brutale du launcher pendant que le worker tourne : mesurer si le scope persiste et prouver le nettoyage.

## 5. Gate bloquant : propriété du scope

Ne pas supposer que tuer le client systemd-run --scope arrête le scope. Le test 10 est bloquant. Si le scope persiste, le superviseur doit disposer d'un mécanisme indépendant et fiable de nettoyage après décès du launcher, puis ce mécanisme doit être testé avant l'intégration. Un PDEATHSIG installé uniquement dans le launcher ne prouve pas l'arrêt du scope.

Le test 9 doit tuer le superviseur depuis un parent de test indépendant et constater la disparition réelle de l'unité et de tous les descendants.

## 6. Non-régression Windows

Aucun changement du chemin Windows dans ce lot de conception. À l'implémentation, vérifier que le worker est créé suspendu, rattaché au Job Object avant reprise et tué à la fermeture du Job Object.

## 7. Critères de sortie

- Tous les tests unitaires et simulés passent.
- Les tests réels sont exécutés sur un hôte Linux admissible; aucun test critique n'est silencieusement ignoré.
- Les tests de mort superviseur et launcher prouvent la disparition du scope et des descendants.
- Readiness non falsifiable par une autre tentative.
- Mesure mémoire provenant du cgroup confirmé.
- CI Linux, Windows et PostgreSQL verte.
- Registre et passation mis à jour avec les commits et preuves exacts.

## 8. Ordre d'implémentation

1. Protocole readiness isolé et tests unitaires.
2. Contrôleur launcher derrière une interface dédiée et tests simulés.
3. Probe réel pour la mort du superviseur/launcher et résolution de la propriété du scope.
4. Connexion à Supervisor.spawn() uniquement après réussite des gates.
5. Migration du handle et du watchdog; chemin Windows inchangé.
6. Suite complète et revue du diff avant fusion.