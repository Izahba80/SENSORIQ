# Protocole de vérification navigateur — SEC-01

**Statut :** tests automatisés Chromium ajoutés dans la passe de stabilisation ; vérification manuelle multi-navigateurs complémentaire à exécuter.  
**Objectif :** vérifier le cycle de vie réel d'une session dans plusieurs onglets, notamment la propagation de déconnexion, l'expiration et l'effacement des données déjà affichées.

## Couverture automatisée disponible

La branche d'intégration déclare Playwright dans `web/package.json`, verrouille la dépendance dans `web/package-lock.json` et exécute les mêmes scénarios sur Chromium et Firefox via la matrice `Browser E2E` de `.github/workflows/ci.yml`. `SENSORIQ_E2E_BROWSER` sélectionne le moteur ; Chromium reste la valeur par défaut hors CI. Les scénarios automatisés sont répartis dans :

- `web/e2e/session.spec.ts` : déconnexion multi-onglets, invalidation avec réponse protégée retardée et erreurs de session ;
- `web/e2e/session-expiry.spec.ts` : expiration par inactivité, expiration absolue et retour au premier plan simulé ;
- `web/e2e/accessibility.spec.ts` : contrôles d'accessibilité du parcours navigateur.

La CI de la branche d'intégration a confirmé ces tests sur le SHA code `15e5e899d3978780d98c3572313c6ea9d56fcac1` (run `51254329258`, quatre jobs réussis ; 14 tests E2E Chromium réussis). La suite couvre également une réponse authentifiée retenue au-delà de l'expiration idle serveur : à sa réception, une échéance déjà passée ne réactive pas la session. Le protocole manuel ci-dessous reste utile pour une vérification exploratoire sur Chromium et Firefox réels. La passe Firefox en CI complète les preuves multi-navigateurs automatisées. Elle ne remplace pas la vérification manuelle sur les navigateurs et appareils réellement utilisés, ni l'essai avec lecteur d'écran ; ces résultats restent à consigner.

## Préparation isolée

Depuis la racine du dépôt, construire l'interface puis démarrer SensorIQ avec un répertoire de données temporaire, distinct des données habituelles :

```powershell
cd web
npm ci
npm run build
cd ..
uv run sensoriq serve --data-root ./.sensoriq-sec01-browser-test
```

Le serveur local ouvre le navigateur avec le jeton de lancement à usage unique. Ne pas partager l'URL contenant ce jeton.

## Scénario A — deux onglets et déconnexion

1. Dans le premier onglet, attendre que l'interface affiche la liste des espaces.
2. Ouvrir les outils de développement, onglet Console, et créer une donnée temporaire avec l'appel suivant :

   ```javascript
   await fetch("/api/v1/workspaces", {
     method: "POST",
     headers: { "Content-Type": "application/json" },
     body: JSON.stringify({
       name: "SEC-01-browser-check",
       description: "Donnée temporaire de vérification",
       retention_policy: {},
       settings: {}
     })
   }).then(async response => ({
     status: response.status,
     body: response.status === 201 ? await response.json() : await response.text()
   }))
   ```

3. Recharger le premier onglet et vérifier que `SEC-01-browser-check` est visible.
4. Dupliquer l'onglet dans le navigateur. Vérifier que le second onglet affiche également cet espace et qu'il ne demande pas un nouveau jeton de lancement.
5. Dans le premier onglet, cliquer sur le bouton de déconnexion.
6. Revenir au second onglet : il doit afficher l'état de session fermée et ne plus afficher le nom de l'espace temporaire.
7. Dans la console du second onglet, exécuter :

   ```javascript
   await fetch("/api/v1/workspaces").then(response => response.status)
   ```

   Résultat attendu : `401`. Le serveur doit refuser l'accès même si une ancienne vue était encore ouverte.

## Scénario B — onglet en arrière-plan

1. Recommencer avec une nouvelle session locale.
2. Ouvrir deux onglets authentifiés et laisser le second en arrière-plan.
3. Déconnecter la session depuis le premier onglet.
4. Revenir au second onglet.
5. Vérifier que l'état fermé est immédiatement affiché et qu'aucune donnée protégée ne réapparaît.

## Résultats à consigner

Pour chaque scénario, noter le navigateur et sa version, le système, le résultat observé, les éventuelles erreurs Console/Network et la date. Ne pas marquer SEC-01 comme clos si un seul onglet conserve des données protégées après révocation.

## Nettoyage

Arrêter le serveur avec `Ctrl+C`. Le répertoire `.sensoriq-sec01-browser-test` contient uniquement la base temporaire de ce protocole ; ne le supprimer qu'après avoir vérifié son chemin exact et confirmé qu'il ne contient aucune donnée utile.

**Limites :** les tests automatisés Chromium couvrent désormais les expirations idle/absolue, le retour au premier plan simulé et une réponse protégée retardée pendant la révocation. La vérification manuelle sur les navigateurs et appareils réellement utilisés, ainsi que l'essai avec lecteur d'écran, restent à consigner avant la clôture complète de SEC-01.
