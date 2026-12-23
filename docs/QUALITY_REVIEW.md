# Registre de revue corrective — SensorIQ Next

**Périmètre :** stabilisation et correction de l'existant avant toute nouvelle fonctionnalité.  
**Référence auditée :** dépôt Izahba80/SENSORIQ, main au commit a704fce9daf252b48dc6b8d46466d10d05feb5d3.  
**Date de l'audit :** 11 décembre 2026.

## 1. Corrections réalisées sur la branche de stabilisation

| ID | Priorité | Constat | Correction | Validation |
|---|---|---|---|---|
| DOC-01 | P1 | README décrivait encore la phase 0, présentait T-005/T-006 comme futures et ne distinguait pas le socle livré des fonctionnalités absentes. | README réécrit : état T-001 à T-007, périmètre livré, démarrage, commandes, architecture et décisions. | Relecture et CI requises. |
| DOC-02 | P1 | HANDOFF référençait le commit T-007 831f44e au lieu du commit de clôture 1e7fb03730364a41b3e4af059fe0c611f8bb316d. | Référence corrigée ; HEAD main, runs CI, PR ouvertes, contraintes et backlog consignés. | Comparaison GitHub effectuée. |
| DOC-03 | P1 | docs/architecture/README.md pointait vers architecture-v2.md et demandait un export alors que architecture_V2.md existe déjà. | Lien et description corrigés ; écarts ADR rappelés. | Chemin vérifié dans l'arbre Git. |
| DOC-04 | P2 | PARKING contenait une action d'architecture à réaliser avec T-002/T-003/T-004, déjà terminées. | Élément reclassé comme point à vérifier lors du futur pipeline d'import. | Relecture requise. |
| API-01 | P1 | Le gestionnaire HTTP convertissait les erreurs Starlette en RFC 9457 mais perdait les en-têtes standard, notamment Allow pour HTTP 405. | Conservation des en-têtes d'origine ; assertion ajoutée au test API. | Test ajouté, exécution locale/CI requise. |
| SEC-03 | P1 | Les pages Swagger/ReDoc par défaut de FastAPI chargent leurs scripts/styles depuis un CDN public, en contradiction avec l'exigence hors ligne. | Pages CDN désactivées ; endpoint OpenAPI JSON local conservé ; tests ajoutés. | CI Windows/Linux/PostgreSQL verte sur le commit 0b6b7a9 ; /docs et /redoc testés en 404, /openapi.json en 200. |
| SEC-02 | P2 | Journaux : le filtrage initial ne couvrait pas les secrets dans les messages libres, les clés JSON entre guillemets et toutes les variantes de noms de champs API key. | Filtrage des valeurs key=value et Bearer ; prise en charge des clés JSON citées ; normalisation des noms de champs (api_key, apiKey, api-key) dans les mappings imbriqués. | Tests unitaires de non-régression ; CI #156 (run `48980641779`) verte 3/3 sur Ubuntu, Windows et PostgreSQL au HEAD `e2a331be81d06e052509dc994d550682e1bc0994`. |

## 2. Corrections prioritaires restantes

| ID | Priorité | Domaine | Constat / action requise | Preuve ou critère de clôture |
|---|---|---|---|---|
| DB-01 | P1 | Persistance | SQLite utilise WAL, `busy_timeout=5000` et `BEGIN IMMEDIATE`. Après expiration du verrou, l'adaptateur traduit uniquement `sqlite3.OperationalError` contenant `locked` en `MetadataStoreUnavailableError`. La création d'espace et `workspace.created` reste atomique. | **Clôturé sur le périmètre audité** : tests couvrent le timeout sans écriture partielle, le rollback conjoint espace + audit sous verrou et la réponse API HTTP 503 `storage.temporarily_unavailable` au format RFC 9457. CI #168 (run `48983394259`) : 3/3 réussis sur Ubuntu, Windows et PostgreSQL, HEAD `59b89e58c3367669538c292af3563ccdea9d0490`. Aucun retry automatique ; les autres formes de contention restent à caractériser si elles apparaissent. |
| DB-03 | P2 | Concurrence / audit | Les tests concurrents déterministes sont maintenant présents sur SQLite et PostgreSQL : deux créations simultanées avec le même propriétaire/nom doivent produire un seul succès et un conflit ; huit insertions d'événements d'audit simultanées doivent toutes être conservées. L'append-only reste également vérifié par les tests dédiés. | CI verte sur Windows, Ubuntu et PostgreSQL pour le commit `1fac71409897e2b0465bff387579886e676bd004` (run `48894949091`). Couverture limitée à ces scénarios ; les autres formes de contention restent à caractériser. |
| DB-04 | P2 | Migrations PostgreSQL | Le test PostgreSQL validait l'upgrade et les triggers, mais n'exécutait pas la branche PostgreSQL de `downgrade()`. | Cycle `alembic downgrade base` puis `upgrade head` et `current` ajouté après les tests d'intégration PostgreSQL ; vérifier la CI sur les trois jobs. |
| AUD-01 | P1 | Traçabilité / audit | Le premier producteur métier `workspace.created` est maintenant implémenté : création de l'espace et événement d'audit sont écrits dans la même transaction. Les tests SQLite/PostgreSQL vérifient la persistance conjointe et le rollback si l'événement échoue ou si le nom d'espace entre en conflit ; le test API vérifie l'événement réellement produit. Le catalogue global reste incomplet, notamment suppressions/restaurations et autres opérations sensibles. | CI Windows, Ubuntu et PostgreSQL verte sur `b10b55ea6fb2581e0f1c10c2ff5745b511e50eea` (run `48895988717`). Poursuivre le catalogue d'événements et les tests d'absence de secrets ; chaque événement doit rester atomique avec l'opération métier. |
| AUD-02 | P2 | Catalogue d'événements | Les règles métier prévoient la traçabilité des suppressions/restaurations et des opérations sensibles, mais la surface applicative actuelle ne livre encore que la création d'espace et l'échange de session locale ; imports, versions, pipelines et exécutions ne sont pas implémentés. Ne pas créer de producteurs pour des cas d'usage absents. Définir le catalogue au fil des fonctions réellement livrées, avec liste blanche de contexte (identifiants, résultat, code de motif, corrélation) et exclusion stricte des mots de passe, jetons, contenus de fichiers et secrets. | Compléter le catalogue lors de l'ajout de chaque cas d'usage ; écrire l'événement dans la même transaction que l'opération métier lorsque possible, sinon concevoir une outbox transactionnelle. |
| DB-02 | P1 | Modèle de données | Le modèle livré est limité à utilisateur, espace et audit ; la persistance des jeux de données, versions, définitions de colonnes et correspondance c001... ↔ métadonnées n'est pas réalisée. | Comparaison modèle/migrations/ADR-005/006 ; plan correctif avant pipeline d'import. |
| SEC-01 | P1 | API/sécurité/session frontend | Le cycle serveur et le traitement SPA des sessions sont couverts : échange unique, jeton distinct, expiration idle/absolue, révocation, interception centralisée de `401 auth.required`, effacement des données protégées et synchronisation inter-onglets. | **Validé sur le périmètre livré** : CI #261 (run `49089159118`) verte 4/4 sur le HEAD `5e54401f11165d6a0ddeb93c2801d846559bb30d`. Le test E2E `openapi-fetch` prouve le 401 réel et la disparition de l'espace ; les tests Chromium existants couvrent expiration idle/absolue, révocation multi-onglets et réponse tardive. La revue statique de `App.tsx` et `session-coordination.mjs` ne révèle aucun heartbeat/polling périodique : les échéances ne sont rafraîchies que par une réponse authentifiée effective, sous plafond absolu. Limite : la coordination inter-onglets repose sur `BroadcastChannel` (pas de fallback explicite pour navigateurs qui ne le prennent pas en charge).

| API-02 | P2 | API | Les exceptions inattendues n'avaient pas de gestionnaire dédié et pouvaient contourner les en-têtes de sécurité du middleware. | **Validé sur le périmètre livré** : gestionnaire 500 RFC 9457, détails internes exclus, journal limité au type, méthode, chemin et identifiant de corrélation, en-têtes de sécurité réappliqués. Le test `test_unexpected_exception_returns_safe_problem_and_security_headers` vérifie le statut, le type de contenu, le code stable, l'absence du message interne, le correlation ID et les en-têtes. CI #263 / run `49089672466` réussie 4/4 sur le HEAD `46b56c2479e1c4c61bf5ed7b91a5aca187c76bb0`. |
| API-04 | P2 | API / HTTP | Les réponses d'authentification 401 au format RFC 9457 ne fournissaient pas de défi `WWW-Authenticate`, requis par la sémantique HTTP 401. | Ajout du défi local `SensorIQ realm="local"` au constructeur central des réponses 401 ; tests d'intégration sur l'accès non authentifié et l'échange de jeton invalide. **CI #99 verte** sur Ubuntu, Windows et PostgreSQL au commit `58b3aee67ec87e009385b5f855095c7c598ca41e`. |
| SEC-04 | P2 | Journaux / traçabilité | Le contexte structlog réutilisait un identifiant entre requêtes HTTP. | **Validé sur le périmètre livré** : middleware ASGI request-scoped, UUID distinct par requête, liaison/déliaison du contexte par tokens et propagation à `X-Correlation-ID`. `test_correlation_id_is_unique_and_bound_for_each_request` vérifie deux identifiants différents et leur cohérence entre contexte et réponse. Le test 500 vérifie également la présence d'un identifiant valide. CI #263 / run `49089672466` réussie 4/4 sur le HEAD `46b56c2479e1c4c61bf5ed7b91a5aca187c76bb0`. |
| API-03 | P2 | API | Pagination facultative de `GET /api/v1/workspaces` : `limit` (1–100), `offset` (>=0), tri stable et liste complète sans paramètre. La création d'espace applique désormais un plafond de corps HTTP de 256 Kio, des plafonds de 64 Kio par objet `settings`/`retention_policy`, une profondeur maximale de 16 et 4 096 nœuds par objet. Le middleware ne cible que `POST /api/v1/workspaces`, afin de ne pas limiter les futurs imports. | Pagination et limites de métadonnées/corps couvertes par tests API. Le test ASGI supplémentaire du corps fragmenté sans `Content-Length` vérifie le 413 sur la route protégée et l'absence de limitation sur une route distincte. CI #96 (run `48963392722`) verte sur Ubuntu, Windows et PostgreSQL au commit `21a8e7b9cbb9426122e3026400e4eb51d825233a`. |
| WEB-01 | P1 | Frontend | La SPA est un squelette : échange du jeton, affichage des espaces, chargement et erreurs ; ce n'est pas une interface d'analyse complète. | Documentation exacte ; tests UI et parcours navigateur documentés. |
| WEB-02 | P2 | Frontend / accessibilité | Lien d'évitement, focus visible, contrastes, tailles minimales, noms/états des commandes et parcours clavier/mobile protégés. Revue du rendu asynchrone : la liste ou l'état vide n'était pas annoncé explicitement après le chargement. Un conteneur de résultats nommé, `aria-live="polite"` et `aria-busy` porte désormais les changements ; les erreurs restent annoncées par `role="alert"`. | Test E2E Chromium vérifie la région nommée, le mode live, la fin du chargement et le rendu de la liste/état vide. Le premier run #269 a révélé une ambiguïté du sélecteur Playwright (la section et sa région interne étaient toutes deux des régions nommées) ; le test est corrigé en limitant la recherche à `#workspaces`. **Correction et test validés par CI #272 / run `49091294082` verte 4/4** sur le HEAD `db859de58df2696f86172e717922c0a12aebef1e` (Windows, Ubuntu, PostgreSQL, Chromium). L'audit manuel avec lecteur d'écran réel reste à faire ; WEB-02 n'est pas clôturé complètement avant cette vérification. |
| WEB-03 | P2 | Frontend / gestion des erreurs et préférences | Les erreurs de déconnexion et de bootstrap affichaient auparavant un titre générique/incorrect. Les erreurs GET espaces doivent également terminer l'état de chargement. Le thème et la langue doivent refléter leur état réel. | Titres distincts FR/EN pour déconnexion et ouverture de session ; tests Playwright pour DELETE 503, POST bootstrap 503, GET espaces 503 et bascule clair/sombre. Le changement de langue FR/EN reste couvert par WEB-02. CI du HEAD final à vérifier. |
| WEB-04 | P1 | Accessibilité | Les tokens muted/accent du thème clair, le focus clair/sombre et le focus du conteneur principal respectent les ratios WCAG AA calculés. | **Validé CI #112** (run `48974912602`) : tests automatisés de contraste clair/sombre (texte ≥ 4,5:1 ; focus ≥ 3:1) réussis sur Ubuntu et Windows. Audit clavier/lecteur d'écran manuel toujours requis. |
| WEB-05 | P2 | UX / session | En cas d'échec de l'échange initial du jeton, `loading` restait vrai et l'interface pouvait afficher le spinner et l'alerte d'échec ensemble. | Le catch du bootstrap remet désormais `loading` à faux. CI #110 et #112 valident le build ; ajouter un test de rendu App quand un harnais de test UI sera retenu. |
| TEST-01 | P1 | Qualité | Un rapport de couverture sans seuil est maintenant ajouté au workflow de la branche de stabilisation ; aucune couverture minimale n'est encore définie. | Vérifier le rapport CI, analyser les zones faibles et définir ensuite des seuils progressifs fondés sur les résultats. |
| TEST-02 | P1 | Packaging | La CI construit la roue puis l'installe dans un venv temporaire hors du dépôt ; le smoke test vérifie le CLI, le bundle web et l'exécution de la migration Alembic sur SQLite. | **Validé CI #104** (run `48971546297`) sur Ubuntu, Windows et PostgreSQL ; la roue fonctionne depuis l'environnement isolé. |
| TEST-03 | P2 | Qualité | Renforcer les tests des chemins d'échec, propriétés, concurrence et migrations depuis une base existante ; distinguer tests exécutés et ignorés. | Matrice des risques couverte par tests et rapports CI. |
| SUP-01 | P1 | Dépendances / CI | uv 0.13.13 est épinglé ; checkout v7.0.1, setup-python v7.1.0 et setup-node v7.1.0 utilisent des SHA complets vérifiés et le runtime Node 24. | **Validé CI #107** (run `48972390540`) : Ubuntu, Windows et PostgreSQL réussis ; avertissement Node 20 supprimé. Dependabot suit les mises à jour hebdomadaires. |
| SUP-02 | P2 | Sécurité supply-chain | Audit Python natif `uv audit --frozen` ajouté à la CI sur Ubuntu ; il lit le verrou et audite les groupes/options du projet. | **Validé CI #105** (run `48971776288`) : 62 paquets, aucune vulnérabilité connue ni statut défavorable ; `npm audit` : 0 vulnérabilité. `uv audit` reste expérimental dans uv 0.13.13 ; surveiller les évolutions et conserver l'audit régulier. |
| SUP-03 | P2 | Maintenance supply-chain | `.github/dependabot.yml` ajouté : mises à jour hebdomadaires groupées pour Actions, uv, npm, pre-commit et Docker Compose ; aucune fusion automatique. | Configuration syntaxiquement cohérente. **Prérequis d'ordre :** le manifeste Compose est apporté par PR #2 ; fusionner PR #2 avant PR #3, ou retirer temporairement l'entrée `docker-compose`, afin que Dependabot trouve `/deploy/compose.yaml` sur la branche par défaut. Vérifier les premières PR automatiques en CI/revue. |
| DEP-01 | P1 | PostgreSQL local | PR #2 contient `deploy/compose.yaml`, `.env.example` et README ; le workflow exécute `docker compose --env-file deploy/.env.example -f deploy/compose.yaml config --quiet` sur Linux. | **Validé CI #108** (run `48972332963`) : 3/3 jobs réussis. Le démarrage réel, la persistance après redémarrage et le `.env` local restent à vérifier sur la machine ; aucun secret local n'a été lu/modifié. |
| CI-01 | P2 | CI | just check couvre le backend Python ; contrôles web séparés dans CI et pas de commande locale complète clairement documentée. | Commandes cohérentes et documentation sans surpromesse. |
| CLI-01 | P2 | Bootstrap local | _ensure_local_owner effectue une lecture suivie d'une insertion ; deux démarrages simultanés sur le même data_root peuvent provoquer un conflit d'unicité et l'échec propre d'un démarrage. Le port fixe limite l'intérêt du multi-instance. | Différer tant que le démarrage multi-instance n'est pas supporté ; si nécessaire, implémenter un get-or-create atomique et un test concurrent SQLite. |
| DOC-05 | P1 | Documentation | PR #1 contient une première fiche T-008 courte ; la branche `docs/t-008-s2-spike-spec` ajoute une spécification S2 plus complète (199 lignes). Risque de maintenir deux références divergentes. | Comparer les deux versions, retenir une fiche canonique et rattacher la décision à PR #1 ; ne supprimer aucune branche avant consolidation vérifiée. |
| DOC-07 | P2 | Protocole T-008 S2 | La nouvelle fiche S2 encadre correctement la preuve expérimentale (multiprocessus, annulation, heartbeat, fencing, limites mémoire Windows/Linux). Avant les mesures, elle doit encore figer le nombre de répétitions, le profil/volume des tâches de charge, les critères mesurables définissant une tâche « lourde » et les ressources minimales des environnements. La limite Windows « par processus ou par job » doit aussi être tranchée dans le protocole d'exécution. | Compléter les paramètres reproductibles sans transformer les valeurs initiales en résultats ; valider le protocole avant tout prototype de production. |
| DOC-06 | P2 | Documentation | Vérifier statuts des actions ADR-005/006 ; ne pas confondre validation S1 et intégration stockage/import produit. | Matrice de traçabilité tâche ↔ ADR ↔ code ↔ test. |

## 3. Lacunes fonctionnelles connues — hors passe corrective

Ces éléments restent au backlog global, mais ne doivent pas être développés pendant la stabilisation sauf correction d'un défaut bloquant existant :

- Pipeline d'import complet CSV/XLS/XLSX/JSON et validation des formats.
- Persistance du schéma de jeu de données et correspondance des identifiants physiques avec les métadonnées.
- Modules scientifiques et suites de référence indépendantes.
- Exploration, transformation, visualisation, modélisation et rapports dans la SPA.
- Moteur d'exécution/queue/worker de production après décision ADR-007 et tâche T-008.
- Contrat SDK des modules (ADR-008), graphiques (ADR-010), distribution (ADR-012) et autres ADR différées/proposées selon le plan de jalons.

## 4. Décisions et précautions

- Les ADR acceptées ne sont pas modifiées implicitement par cette revue.
- ADR-007 reste « À valider » ; PR #1 est un brouillon documentaire et ne prouve pas la faisabilité S2.
- PR #2 reste ouverte et non fusionnée ; examiner sa configuration, ses tests et sa documentation avant toute fusion.
- Les modifications locales du propriétaire dans docs/tasks/T-002.md et docs/tasks/T-007.md doivent être préservées.
- Aucun résultat de test n'est déclaré réussi parce qu'un test a seulement été ajouté.
- Aucune modification directe de main. Les corrections passent par branches et PR.
- Les spécifications v1.0 ne sont pas réécrites sans ADR ; ordre de référence : ADR acceptée > architecture v2.0 > specs v1.0.

## 5. Séquence de stabilisation

1. Terminer la revue statique de tous les packages et des deux PR ouvertes.
2. Finaliser les corrections documentaires et vérifier les liens.
3. Exécuter localement les contrôles Python, frontend, PostgreSQL et packaging.
4. Corriger les défauts P1 prouvés, un domaine par PR si le périmètre est large.
5. Exécuter CI Windows/Linux/PostgreSQL et contrôles de sécurité.
6. Traiter les P2 selon risque et coût ; documenter les risques acceptés.
7. Mettre à jour HANDOFF et ce registre avec commits, tests, résultats et tâches restantes.
8. Reprendre les fonctionnalités uniquement après clôture formelle de la passe corrective.

**État vérifié le 12 décembre 2026 :** PR #3 est ouverte, en brouillon et non fusionnée. HEAD `98a5f5cc5d5568c51a34e323fc194fd9268a2884` ; CI #97 (`48964020298`) verte sur Ubuntu, Windows et PostgreSQL. Le run #97 exécute les trois jobs sur ce HEAD exact, y compris build de distribution, contrôles Python/web, couverture et intégration PostgreSQL. Le format Ruff du test ASGI de corps fragmenté est corrigé. La pagination facultative et les limites de création d'espace (256 Kio corps, 64 Kio par objet de métadonnées, profondeur 16, 4 096 nœuds) sont implémentées. Le middleware ASGI cible uniquement `POST /api/v1/workspaces`. Le test vérifiant les corps fragmentés sans `Content-Length`, le 413 sur la route protégée et l'absence de limitation sur une route distincte est validé par CI. Le producteur `workspace.created` est atomique ; le catalogue d'audit reste partiel. La stratégie de contention SQLite après 5 s reste à décider. Aucun contrôle local n'a été exécuté par l'assistant.


## 6. Revue complémentaire — contrat d'erreur HTTP et journalisation (12 décembre 2026)

- Revue statique effectuée sur `api/app.py`, `api/problems.py`, `api/workspaces.py`, `api/local_session.py`, `api/dependencies.py` et `adapters/logging.py`, ainsi que sur les tests d'intégration/API et unitaires de journalisation.
- Les erreurs connues sont traduites en réponses `application/problem+json` : validation 422, identité/jeton 401, conflit métier 409, route absente 404 et méthode non permise 405. Le gestionnaire HTTP conserve les en-têtes de l'exception Starlette, notamment `Allow` pour 405.
- Les réponses 401 portent `WWW-Authenticate: SensorIQ realm="local"`. Les réponses 500 exposent uniquement `http.internal_error`, sans message ni diagnostic interne ; les en-têtes de sécurité et `X-Correlation-ID` sont présents.
- Les journaux de panne inattendue ne consignent que le type d'exception, la méthode, le chemin et l'identifiant de corrélation. Le filtre de secrets traite les champs imbriqués, les secrets intégrés aux messages et les jetons Bearer. Aucun défaut bloquant démontré dans ce périmètre ; **aucune modification de code non justifiée**.
- Limite résiduelle : le test 500 vérifie l'absence de fuite dans la réponse HTTP, mais il ne teste pas directement par capture que le texte d'exception est absent des sorties de journal. Le gestionnaire actuel ne transmet pas ce texte au logger ; ajouter un test de capture lors d'une prochaine passe dédiée si le harnais de journalisation le permet sans couplage fragile.
- Cette revue est statique et s'appuie sur les tests présents. Elle ne constitue pas une nouvelle exécution locale. La CI #99 reste la validation de code connue : 3/3 jobs sur le commit `58b3aee67ec87e009385b5f855095c7c598ca41e` ; elle ne valide pas les commits documentaires ultérieurs.


## 7. Persistance — vérification complémentaire (12 décembre 2026)

- Migration `0001_metadata` et mapping SQLAlchemy comparés : tables utilisateur/espace/audit, contraintes d'unicité et d'état, clé étrangère espace→propriétaire, index d'audit, types UUID/JSON portables et horodatages UTC cohérents sur SQLite/PostgreSQL ; déclencheurs append-only présents sur les deux moteurs.
- Les opérations d'écriture utilisent le gestionnaire transactionnel SQLAlchemy ; SQLite active WAL, `busy_timeout=5000` et `BEGIN IMMEDIATE`. PostgreSQL repose sur transactions et contraintes natives.
- La création `workspace.created` est atomique avec la création de l'espace. Les tests d'intégration couvrent succès conjoint, conflit de nom, propriétaire absent, identifiant d'audit dupliqué et rollback associé. Les scénarios partagés s'exécutent sur SQLite et PostgreSQL.
- CI #100 (run `48967818615`) : **3/3 jobs réussis** sur le commit `48158cd191ac128a1eabd0c2adac1dec5df303a3` — Windows, Ubuntu et intégration PostgreSQL. Le test de rollback propriétaire absent est donc validé sur les deux moteurs.
- Aucun défaut bloquant supplémentaire démontré dans le périmètre inspecté ; aucune modification applicative additionnelle nécessaire.
- Risque encore ouvert DB-01 : après expiration du délai SQLite de 5 s, l'erreur DBAPI remonte ; aucune politique de reprise n'est définie. Ne pas ajouter de retry générique sans définir idempotence, nombre de tentatives et réponse API.
- AUD-01 reste partiel : seul `workspace.created` est produit atomiquement. Les opérations de suppression/restauration ne sont pas encore exposées comme cas d'usage dans la surface API actuelle ; le catalogue doit être aligné sur les fonctions réellement implémentées avant d'ajouter des producteurs fictifs.

**Prochaine séquence :** consolider les deux spécifications T-008 en une fiche canonique, puis compléter le catalogue d'audit en fonction des opérations métier effectivement livrées.

## 8. T-008 — consolidation de la spécification S2 (12 décembre 2026)

- Comparaison terminée entre la fiche courte de PR #1 et la fiche S2 étendue de la branche docs/t-008-s2-spike-spec.
- La fiche canonique est maintenant consolidée sur la branche de PR #1, dans docs/tasks/T-008.md (commit 7caee4588ce2a9b65c048cb3a392be9b8475be50). Elle reprend les scénarios S2-01 à S2-10 et ajoute les exigences oubliées de la fiche courte : état paused, au moins 100 tâches courtes, absence de relance implicite des tâches non idempotentes et nettoyage des processus enfants.
- Paramètres reproductibles proposés : 10 répétitions par configuration de concurrence, 100 tâches minimum par répétition, 1 producteur + 4 workers, charge courte calibrée 50–200 ms, deux tâches lourdes maximum, fixture lourde à 10 % de la RAM disponible pendant 5 s, budget global 60 %, ressources minimales 4 cœurs logiques / 8 Gio RAM / 2 Gio libres.
- Confinement : cgroups v2 par worker sous Linux ; Job Object dédié par worker sous Windows, avec limite mémoire par processus et fermeture tuant les enfants. Une mesure RSS seule ne prouve pas une limite stricte.
- PR #1 reste ouverte, en brouillon et non fusionnée. Le dernier run connu (#48542371979) valide l'ancien commit documentaire ; aucun nouveau run CI n'a encore validé le commit consolidé. La branche secondaire docs/t-008-s2-spike-spec est conservée, sans suppression.
- Le protocole reste à faire approuver avant les mesures et avant toute implémentation de production. Les paramètres sont des choix de protocole, pas des résultats expérimentaux.

**Point de contrôle suivant :** faire valider le protocole T-008, puis préparer le spike isolé seulement après cette validation. Aucun moteur de production n'est démarré.

## 9. Revue complémentaire — erreurs SQLAlchemy et invariants d'audit (12 décembre 2026)

- Revue statique de l'adaptateur SQLAlchemy, du port MetadataStore, du cas d'usage de création d'espace, de la route API, du bootstrap CLI et des tests d'intégration.
- Les erreurs d'intégrité attendues pour la création d'espace sont traduites en erreurs applicatives : conflit de nom et propriétaire absent. Les tests existants couvrent les chemins de rollback sur SQLite et PostgreSQL. Les autres erreurs DBAPI restent propagées vers le gestionnaire générique ; aucun détail SQL n'est exposé par le contrat HTTP.
- Deux méthodes de création d'espace coexistent : `create_workspace` (sans événement d'audit) et `create_workspace_with_audit_event` (atomique). Le cas d'usage applicatif actuel appelle la seconde. **Risque architectural AUD-03** : conserver deux chemins publics rend possible une future création sans audit. À traiter en supprimant le chemin non audité du port/adaptateur ou en le réservant explicitement aux fixtures/tests, après migration des appels existants.
- `create_user` ne traduit pas la violation d'unicité du nom d'utilisateur. Le bootstrap CLI fait une lecture puis une insertion ; deux démarrages simultanés sur le même répertoire peuvent conduire à un échec de démarrage sur conflit unique, sans corruption des données. Cas non démontré comme incident courant ; à couvrir ou à rendre idempotent si le lancement concurrent devient un scénario supporté.
- Aucune modification applicative n'est faite dans cette revue : ces points nécessitent une décision de contrat et des tests ciblés plutôt qu'un correctif opportuniste.
- CI PR #1, run `48968723565` : les trois jobs sont terminés avec succès (Ubuntu, Windows, PostgreSQL) pour la fiche T-008 consolidée au commit `7caee4588ce2a9b65c048cb3a392be9b8475be50`. PR #1 reste ouverte, en brouillon et non fusionnée.
- HEAD courant PR #3 : `94e4d6bbc880fadc6807998c3aeca6f4037f523a`. Les validations CI #99/#100 portent sur des commits de code antérieurs ; ne pas les présenter comme une exécution sur ce HEAD documentaire.

**Prochaine action :** traiter AUD-03 (garantir qu'aucun chemin applicatif de création d'espace ne contourne l'audit), puis examiner les tests d'installation isolée et la sécurité des dépendances. DB-01 reste ouvert ; aucun retry SQLite générique.


## 10. Clôture AUD-03 et contrôle du paquet installé (12 décembre 2026)

- **AUD-03 corrigé** sur la branche PR #3 : suppression de `create_workspace` sans audit du port `MetadataStore` et de l'adaptateur SQLAlchemy. Le seul chemin de création exposé au cas d'usage est désormais `create_workspace_with_audit_event`, qui écrit l'espace et `workspace.created` dans la même transaction.
- Les fixtures des tests de persistance et d'API ont été migrées vers le chemin atomique. Les tests de concurrence vérifient aussi le nombre d'événements d'audit correspondant aux créations réussies. Recherche sur les modules/tests Python de la branche : aucun appel résiduel à `.create_workspace(` ni méthode `def create_workspace(` dans le périmètre parcouru.
- CI #101 (run `48970139990`) : **3/3 jobs réussis** sur le commit `9bc46f27abada481835a69b69083cb564ac29b94` — Ubuntu, Windows et PostgreSQL. Cette validation couvre la suppression du chemin non audité et les tests associés.
- **TEST-02 / packaging :** le workflow construisait la roue avec `uv build`, mais ne l'installait pas hors de l'arbre source. Ajout d'un smoke test qui crée un environnement virtuel temporaire, installe la roue et vérifie le point d'entrée CLI, le bundle web embarqué et l'exécution de la migration Alembic sur une base SQLite temporaire. Le smoke test est validé par CI #104 (run `48971546297`) sur Ubuntu, Windows et PostgreSQL.
- **Intégrité documentaire :** `docs/HANDOFF.md` a été restauré à partir de sa dernière révision intacte (commit `94e4d6bbc880fadc6807998c3aeca6f4037f523a`) après détection d'un contenu réduit à `[object Object]` dans la branche de stabilisation. Les informations AUD-03 et packaging sont consignées dans la présente mise à jour et dans la passation restaurée.
- Pas de fusion, pas de modification de `main`. PR #3 reste ouverte et en brouillon.

**Suite :** audit des dépendances Python activé et validé ; poursuivre par la revue des actions GitHub référencées par tags majeurs, puis les tests de bootstrap concurrent `local-owner` si ce scénario est retenu.


## 11. Clôture packaging et audit supply-chain (12 décembre 2026)

- Le bundle web généré était absent de la roue parce que `uv build` construit d'abord la source distribution ; les ressources ignorées par Git n'étaient déclarées que pour la cible wheel. Ajout de `artifacts = ["src/sensoriq/_web/**"]` à la cible sdist, en conservant la déclaration wheel.
- `scripts/package_smoke.py` crée un venv temporaire, installe la roue depuis un répertoire hors dépôt, exécute `sensoriq --version`, vérifie le bundle et les ressources Alembic, puis exécute `0001_metadata` sur SQLite et contrôle les tables.
- CI #104 (run `48971546297`) : **3/3 jobs réussis** sur Ubuntu, Windows et PostgreSQL. Le smoke test d'installation de la roue est réussi dans les deux systèmes d'exploitation.
- CI #105 (run `48971776288`) : **3/3 jobs réussis** sur le HEAD PR #3 `f193c01a4dbfa1e22f6d9f50d7feff92dfeced75`. `uv audit --frozen` a audité 62 paquets : aucune vulnérabilité connue et aucun statut défavorable. `npm audit` rapporte également zéro vulnérabilité.
- `uv audit` affiche un avertissement de fonctionnalité expérimentale dans uv 0.13.13. Le contrôle reste utile et est conservé ; il faudra surveiller l'évolution de sa commande et de sa base de données d'avis. Aucun identifiant de vulnérabilité n'est ignoré.
- PR #3 demeure ouverte, en brouillon et non fusionnée ; `main` est inchangée.

**Prochaine action :** examiner le pinning des actions GitHub (tags majeurs vs SHA immuables) et les mises à jour contrôlées de l'outillage. Puis reprendre les tests de bootstrap `local-owner` seulement si le démarrage simultané de plusieurs instances est un scénario pris en charge.


## 12. Supply-chain — actions immuables et mises à jour suivies (12 décembre 2026)

- Le workflow utilise désormais des SHA complets vérifiés dans les références Git officielles : checkout v7 (3d3c42e5aac5ba805825da76410c181273ba90b1), setup-python v7.1.0 (6d4fd22b20465ccc0f7354476588e8df7c9ca0e0) et setup-node v7.1.0 (949feb2413d6458794dcd2491c4babbbce0c15c1). Les fichiers action.yml des trois révisions confirment Node 24.
- Ajout de .github/dependabot.yml : mises à jour hebdomadaires groupées pour GitHub Actions, uv, npm, pre-commit et Docker Compose. Les PR automatiques restent soumises à la CI et à une revue humaine.
- CI #106 (run `48972031222`) : 3/3 jobs réussis sur le commit documentaire précédent. CI #107 (run `48972390540`) : **3/3 jobs réussis** sur le HEAD PR #3 `820a0778925cd84ee0cc88d5bb1a3492f4cda14d`, y compris les actions épinglées par SHA.
- CLI-01 : _ensure_local_owner effectue une lecture puis une insertion. Deux démarrages simultanés sur le même data_root peuvent provoquer un conflit d'unicité et faire échouer un démarrage sans corruption. Le serveur est lié au port fixe 127.0.0.1:8000 ; le multi-instance n'est pas un scénario supporté/documenté. Pas de correction prématurée ; différer sauf décision de supporter ce scénario.
- SUP-02 reste validé par CI #105 : audit Python de 62 paquets sans vulnérabilité connue et npm audit sans vulnérabilité ; `uv audit` demeure expérimental.
- PR #2 : CI #108 (run `48972332963`) : **3/3 jobs réussis**. Le contrôle Compose exécute `docker compose config --quiet` avec `.env.example` sur Ubuntu. Le test réel avec le `.env` local et la persistance après redémarrage restent à faire sur la machine.
- Dependabot : les écosystèmes `uv`, `pre-commit` et `docker-compose` sont supportés. Le manifeste Compose se trouve uniquement dans PR #2 pour l'instant ; PR #2 doit précéder PR #3 dans l'ordre de fusion si l'entrée Docker Compose est conservée.


## 13. Résultats CI après pinning et contrôle Compose (12 décembre 2026)

- HEAD PR #3 : `820a0778925cd84ee0cc88d5bb1a3492f4cda14d`. CI #107 (run `48972390540`) : **3/3 réussis** — Ubuntu, Windows et PostgreSQL. Les actions checkout/setup-python/setup-node épinglées par SHA fonctionnent ; les avertissements Node 20 ont disparu sur les logs Ubuntu.
- HEAD PR #2 : `ea63382d1db1b91c4a6b3b84a9c721bb3d5fd083`. CI #108 (run `48972332963`) : **3/3 réussis**. La validation `docker compose config --quiet` passe avec `.env.example` sur Ubuntu.
- Dépendance entre PR : `.github/dependabot.yml` est sur PR #3, tandis que `deploy/compose.yaml` est sur PR #2. Si PR #3 est fusionnée en premier, la règle Dependabot `docker-compose` ne trouvera pas encore de manifeste dans la branche par défaut. Ordre recommandé : PR #2 avant PR #3, sans fusionner sans autorisation explicite.
- PR #2 est ouverte et non en brouillon ; PR #3 est ouverte et en brouillon. `main` reste inchangée.
- Validation locale restante : démarrer PostgreSQL via Compose avec le vrai `deploy/.env`, vérifier la santé, la persistance après arrêt/redémarrage et la procédure d'arrêt. Ne pas demander ni afficher le contenu du secret.

**Suite :** conserver les deux PR séparées, préparer la vérification locale de PR #2, puis reprendre l'audit du bootstrap concurrent et des migrations. Aucune fusion sans autorisation explicite.


## 14. Cycle de migration PostgreSQL testé (12 décembre 2026)

- Ajout dans le job PostgreSQL d'un contrôle après les tests d'intégration : `alembic downgrade base`, `alembic upgrade head`, puis `alembic current`. Le contrôle utilise la base PostgreSQL éphémère du job ; il ne touche aucune base locale ou persistante.
- Le journal CI confirme le downgrade de `0001_metadata`, la recréation du schéma et le retour à `0001_metadata (head)`.
- CI #109 (run `48972851962`) : **3/3 jobs réussis** — Ubuntu, Windows et PostgreSQL, sur le commit `50f4cdd5ba197e1f92f11efccbad545372bc932b`.
- Aucun défaut de migration supplémentaire constaté dans la revue statique : ordre de suppression compatible avec les clés étrangères, triggers retirés avant tables, fonction PostgreSQL supprimée après son trigger. Le risque DB-04 est couvert par ce contrôle.
- PR #3 reste ouverte, en brouillon et non fusionnée. PR #2 reste ouverte et non en brouillon ; son CI Compose #108 reste vert.

**Suite :** poursuivre la revue front-end sur l'accessibilité, les tests UI et les scénarios session/erreurs ; distinguer les défauts démontrés des améliorations de couverture. Ne pas ajouter de fonctionnalités produit dans cette phase.


## 15. Corrections front-end — bootstrap StrictMode et état de chargement (12 décembre 2026)

- Défaut WEB-03 reproduit par analyse du cycle React StrictMode : le premier effet retirait le fragment `#launch` avant la fin du POST ; le second effet relisait une URL sans jeton et pouvait lancer le GET des espaces avant l'établissement du cookie.
- Correction : `createLaunchTokenExchanger` conserve la promesse d'échange en cours au niveau du module ; les appels répétés partagent la même promesse. Le fragment est retiré une seule fois et le POST n'est pas dupliqué.
- Trois tests unitaires Node natifs ajoutés : appels répétés avec jeton, absence de jeton, échec sans nouvelle tentative POST. Aucun package supplémentaire n'a été ajouté.
- Défaut WEB-05 corrigé : l'échec du bootstrap remet maintenant `loading` à faux ; l'alerte d'erreur ne coexiste plus avec le spinner de chargement.
- CI #110 (run `48973846290`) : **3/3 jobs réussis** — Ubuntu, Windows, PostgreSQL. Les 3 tests Node passent sur les deux systèmes ; TypeScript et build passent également.
- WEB-03 reste partiellement ouvert pour les tests de rendu App et les parcours navigateur ; WEB-02 reste ouvert pour l'audit clavier/lecteur d'écran et les tests responsive manuels.

**Suite :** continuer la revue front-end en lecture seule, puis ajouter uniquement des tests ciblés aux états UI dont un défaut concret est identifié. Pas de nouvelle fonctionnalité produit.


## 16. Non-régression des contrastes des thèmes (12 décembre 2026)

- Ajout de trois tests Node natifs qui lisent les tokens réels de `web/src/index.css` et calculent la luminance relative / le ratio WCAG.
- Les tests imposent au minimum 4,5:1 pour les couleurs de texte muted/accent sur les surfaces clair/sombre, et 3:1 pour les indicateurs de focus sur page/surface.
- Aucun package ajouté ; le script `npm test` exécute désormais les tests bootstrap et contraste.
- Les tests ne remplacent pas une vérification visuelle ni un audit clavier/lecteur d'écran. WEB-02 reste ouvert.
- Résultat CI à compléter après le run déclenché par ce commit.


- Contrôle complémentaire WEB-02 : les boutons FR/EN mesuraient moins de 24 px de hauteur estimée ; une hauteur minimale de 32 px est maintenant imposée et testée. Ce correctif cible WCAG 2.2 AA 2.5.8 (taille minimale 24 × 24 CSS px), sans prétendre clôturer l'audit d'accessibilité complet.


- CI #140 (run `48974470280`) a détecté une erreur de syntaxe dans le nouveau test de taille des cibles (parenthèse fermante manquante) ; le lint l'a correctement bloqué avant les autres étapes. Correction appliquée, nouvelle CI requise sur le HEAD suivant.


- Le run suivant a exécuté les 7 tests Node : les 6 contrôles de contraste passent ; le test de taille de cible échoue car il lisait `index.css` au lieu de `App.css`, où la règle du bouton est définie. Test corrigé pour lire la feuille de style appropriée ; nouveau run à contrôler.


## 16. Clôture des tests de contraste et des cibles interactives (12 décembre 2026)

- Le test de contraste lit les variables réelles de `web/src/index.css` et vérifie les thèmes clair/sombre : texte au moins 4,5:1 et focus au moins 3:1.
- Le test de cible interactive lit `web/src/App.css`, pas `index.css`, et vérifie les deux dimensions : min-width 34 px et min-height 32 px, donc au-dessus du seuil 24×24 CSS px.
- CI #112 (run `48974912602`) : **3/3 jobs réussis** — Ubuntu, Windows, PostgreSQL. Les sept tests Node passent sur Ubuntu et Windows (3 tests bootstrap, 3 contraste, 1 cible interactive).
- Les échecs des premières itérations étaient des défauts des tests eux-mêmes (regex de parsing CSS doublement échappée puis lecture du mauvais fichier CSS), corrigés avant cette exécution verte.
- WEB-02 reste ouvert uniquement pour l'audit manuel/automatisé global : parcours clavier, ordre de focus, lecteur d'écran, zoom/réflow et responsive. WEB-03 reste ouvert pour les tests App/browser complets ; aucun framework UI lourd n'a été ajouté.
- PR #3 reste ouverte et en brouillon ; `main` inchangée.

**Suite :** finir la revue accessibilité globale sans changer les comportements validés ; ensuite reprendre l'audit des scénarios session/erreurs et préparer la validation locale PostgreSQL.

## 17. Revue responsive et navigation — correctif ciblé (12 décembre 2026)

- Revue statique de `App.tsx`, `App.css`, `index.css`, `main.tsx` et des ressources i18n.
- Points positifs confirmés dans le code : lien d'évitement vers `main` focusable, régions `nav` nommée et `main` unique, états de chargement/erreur annoncés (`role=status` / `role=alert`), focus visible, attribut `lang` synchronisé avec la langue active, respect de `prefers-reduced-motion`.
- Défaut responsive identifié par calcul de largeur minimale : à la largeur CSS minimale prise en charge (320 px), le header mobile conservait un espacement horizontal de 20 px entre breadcrumb et toolbar, alors que la sidebar fixe réduit déjà la largeur disponible. Le contenu intrinsèque du breadcrumb et de la toolbar pouvait dépasser la largeur intérieure.
- Correctif sur `web/src/App.css` : espacement du header réduit à 8 px au breakpoint 520 px et `min-width: 0` ajouté au breadcrumb pour autoriser sa contraction.
- Test Node de non-régression ajouté : vérifie les règles mobiles de gap et de contraction. Il protège le contrat CSS, mais ne remplace pas un test navigateur mesurant le débordement réel.
- **État de validation :** le HEAD précédent `1924f1a487a5dd42875e159426d63f44448d9304` est vert sur Windows, Ubuntu et PostgreSQL (run `48975153898`). Le correctif est commit `db6bfc523269edfe910e7dfbb88a73e3924050a3` ; sa CI propre doit être vérifiée avant clôture.
- WEB-02 reste ouvert : audit manuel clavier/lecteur d'écran, zoom/réflow et vérification responsive sur navigateur réel. WEB-03 reste ouvert pour les tests de rendu et parcours complets App/browser.

**Suite :** vérifier la CI du commit `db6bfc5`, puis poursuivre l'audit des erreurs de session et des journaux. Aucun framework UI supplémentaire ni fonctionnalité produit ajouté.


## 7. Mise à jour de validation — SEC-02 et revue sécurité (12 décembre 2026)

- SEC-02 est clôturé sur le HEAD `e2a331be81d06e052509dc994d550682e1bc0994`.
- Le filtre de journalisation masque les valeurs libres au format `clé=valeur`, les jetons Bearer, les secrets dans les chaînes JSON à clés entre guillemets et les valeurs de mappings structurés dont les noms sont écrits en snake_case, camelCase ou avec tirets (ex. `api_key`, `apiKey`, `api-key`).
- Tests unitaires ajoutés pour les valeurs citées contenant des espaces, les clés JSON et les variantes de noms de champs API key. Le filtre conserve les données source non mutées.
- CI #153 (run `48980326858`) : 3/3 réussis pour la couverture des clés JSON citées. CI #156 (run `48980641779`) : **3/3 réussis** sur le HEAD final — Ubuntu, Windows et PostgreSQL ; Format, types, tests/couverture, packaging et migrations validés.
- Revue statique complémentaire de l'authentification locale : jeton de lancement aléatoire, comparaison constante, cookie HttpOnly/SameSite=Strict, contrôles Host/Origin et identifiant de corrélation par requête. Aucun défaut supplémentaire démontré dans ce périmètre ; aucune modification applicative.
- DB-01 reste ouvert : comportement de contention SQLite après expiration du délai de 5 s à caractériser ; pas de retry ajouté sans contrat d'idempotence.
- PR #3 reste ouverte et en brouillon, non fusionnée. `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.

**Prochaine action :** poursuivre l'audit des erreurs de persistance et du bootstrap local-owner ; distinguer les risques démontrés des améliorations différées. Aucune fonctionnalité produit ni fusion.


## 8. Mise à jour de validation — contention SQLite (12 décembre 2026)

- DB-01 a reçu un test de caractérisation dans `tests/integration/test_metadata_store.py`.
- Le test ouvre une transaction SQLite avec `BEGIN IMMEDIATE`, tente une écriture concurrente via l'adaptateur, puis vérifie l'expiration du délai configuré (5 s) : l'adaptateur remonte une `DBAPIError` dont l'origine est `sqlite3.OperationalError` avec le message `database is locked`.
- Le test vérifie également qu'aucun événement d'audit n'est persisté après l'échec. La durée mesurée est bornée dans le test entre 4 et 10 secondes.
- Le job PostgreSQL de CI #160 exécute la suite d'intégration : **22 passed, 1 skipped, 3 deselected** en 9,23 s. Le test de verrou SQLite s'exécute dans cette suite d'intégration ; les tests PostgreSQL restent verts.
- CI #160 (run `48981216458`) : **3/3 réussis** — Ubuntu, Windows et PostgreSQL — sur le HEAD `f182446d186277492a15e34ff5a1c1204f12c728`.
- Décision provisoire : ne pas ajouter de retry automatique. Le timeout et l'absence d'écriture partielle sont désormais caractérisés. Le contrat API d'une contention prolongée et le chemin combiné création espace + audit sous verrou restent à examiner ; DB-01 demeure ouvert jusqu'à cette décision.

**Prochaine action :** vérifier le traitement API d'une contention SQLite prolongée et tester le chemin atomique espace + audit sous verrou, puis terminer l'audit du bootstrap `local-owner`. Ne pas modifier le délai de 5 s ni ajouter de retry sans justification mesurée.


## 9. Mise à jour de revue — bootstrap du propriétaire local (12 décembre 2026)

- Revue statique de `src/sensoriq/cli/main.py` et des tests CLI/intégration : `_ensure_local_owner` recherche le compte fixe `local-owner`, le crée s'il est absent, puis réutilise son identifiant aux démarrages séquentiels.
- Le test `test_serve_runs_migrations_before_starting_loopback_server` vérifie deux démarrages successifs sur le même `data_root` : même identifiant de propriétaire, jeton de lancement renouvelé, migrations présentes et serveur limité à `127.0.0.1:8000`.
- Le cas de deux démarrages réellement simultanés conserve le risque CLI-01 : lecture suivie d'une insertion unique, donc un des démarrages peut échouer sur conflit d'unicité. Aucun risque de double propriétaire ou de corruption n'est identifié ; un seul serveur sur le port fixe est le mode pris en charge.
- Décision : ne pas introduire de get-or-create concurrent tant que le multi-instance n'est pas un scénario supporté. CLI-01 reste P2 différé, sans correction applicative.
- CI #162 (run `48981480261`) : **3/3 réussis** — Ubuntu, Windows et PostgreSQL — sur le HEAD documentaire `5b77df68745020d0d74f472e57976fa4ba808f96`.

**Prochaine action :** terminer la caractérisation du contrat HTTP en cas de contention SQLite prolongée et couvrir le chemin création espace + audit sous verrou. CLI-01 demeure différé tant que le multi-instance n'est pas requis.


## 10. Clôture DB-01 — indisponibilité temporaire SQLite (12 décembre 2026)

- L'expiration du délai SQLite `busy_timeout=5000` pour une erreur `database is locked` est maintenant traduite par l'adaptateur en `MetadataStoreUnavailableError`, sans transformer les autres erreurs DBAPI en indisponibilité temporaire.
- La route de création d'espace convertit cette exception en HTTP 503 avec le code `storage.temporarily_unavailable` et une réponse `application/problem+json`. Les détails internes SQLite ne sont pas exposés au client.
- Le test d'intégration de contention sur `create_workspace_with_audit_event` vérifie le rollback complet : aucun espace ni événement d'audit partiel n'est conservé.
- Le test API vérifie le statut 503, le type de contenu, le code d'erreur, l'absence de fuite du message `locked` et la déclaration OpenAPI.
- Décision : aucun retry automatique n'est ajouté ; l'idempotence et les effets de bord ne justifient pas une relance implicite à ce stade.
- CI #168 (run `48983394259`) sur le HEAD `59b89e58c3367669538c292af3563ccdea9d0490` : **3/3 réussis** — `check (ubuntu-latest)`, `check (windows-latest)` et `PostgreSQL integration`.
- PR #3 reste ouverte, en brouillon et non fusionnée. `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.

**Suite :** poursuivre l'audit de sécurité session/API et des autres chemins de persistance sans ajouter de fonctionnalités produit. Toute nouvelle correction reste isolée, testée et soumise à la CI complète.


## 13. SEC-01 — cycle de vie de la session locale (12 décembre 2026)

- Le jeton de lancement transmis dans le fragment URL n'est plus accepté qu'une seule fois. La consommation est protégée par un verrou afin que des échanges concurrents ne puissent pas créer plusieurs sessions. Le serveur ne conserve que le condensat SHA-256 du jeton de lancement ; le jeton brut n'est pas publié dans app.state.
- L'échange émet un jeton de session aléatoire distinct. Le serveur conserve uniquement son condensat SHA-256, associé à l'instant de création et à la dernière activité. Les comparaisons de condensats utilisent secrets.compare_digest.
- L'authentification vérifie côté serveur une expiration glissante de 30 minutes d'inactivité et une durée absolue de 12 heures. Les vérifications utilisent une horloge monotone ; l'activité ne prolonge jamais la limite absolue.
- Les durées sont configurables dans le TOML ou par variables d'environnement : session_idle_timeout_seconds / SENSORIQ_SESSION_IDLE_TIMEOUT_SECONDS (1 à 43 200 s, défaut 1 800 s) et session_absolute_timeout_seconds / SENSORIQ_SESSION_ABSOLUTE_TIMEOUT_SECONDS (1 à 604 800 s, défaut 43 200 s). La commande sensoriq info affiche les valeurs et leur provenance.
- Le cookie sensoriq_launch reste HttpOnly, SameSite=Strict, limité à /api/v1, avec Max-Age égal à la durée absolue. Secure=False est conservé uniquement parce que le serveur local est servi en HTTP sur loopback ; un déploiement HTTPS devra adapter ce réglage.
- DELETE /api/v1/local/session révoque la session côté serveur et efface le cookie. La SPA expose maintenant l'action Déconnexion en français et anglais. Un redémarrage du serveur invalide les sessions en mémoire.
- Tests ajoutés : échange unique, échange concurrent (8 threads), jeton de session distinct, expiration d'inactivité, expiration absolue malgré l'activité, révocation idempotente, valeurs de durée invalides, cookie et accès après déconnexion. Les tests de durée utilisent une horloge simulée, sans attente réelle.
- Validation CI #174 (run 48986073190) sur le HEAD exact ce52afe3acaa16bb4a2ca57ddcd8959bed4cbea7 : Ubuntu 63 réussis / 4 ignorés, Windows 63 réussis / 4 ignorés, intégration PostgreSQL 24 réussis / 1 ignoré / 3 désélectionnés. Les trois jobs sont terminés avec succès. Le smoke test de roue, Ruff, mypy, contrats d'architecture, lint/build frontend et audit de dépendances ont également réussi sur les jobs correspondants.
- Limite acceptée : le registre des sessions est en mémoire dans un seul processus local ; un redémarrage révoque les sessions. Le multi-instance n'est pas pris en charge et reste hors périmètre (CLI-01 différé). Aucun test manuel sur le Dell de l'utilisateur n'a été exécuté par l'assistant.

Statut : SEC-01 est clôturé pour le cycle de vie de la session locale et ses tests automatisés. L'audit général de sécurité n'est pas déclaré terminé ; poursuivre les autres contrôles restants sans élargir le périmètre fonctionnel.


## 14. SEC-01 — audit SPA, expiration et décision de navigation (12 décembre 2026)

- Décision UX confirmée par le propriétaire : **navigation dans la même fenêtre par défaut**, chaque entrée de navigation affiche son propre espace fonctionnel dans la SPA ; les utilisateurs peuvent ouvrir plusieurs onglets du navigateur manuellement. Aucun clic de navigation ne doit ouvrir automatiquement une nouvelle fenêtre ou un nouvel onglet. Les liens doivent rester compatibles avec retour/avance, actualisation, URL directe et ouverture explicite dans un nouvel onglet.
- Exigence d'affichage : le shell de l'application (navigation latérale, barre supérieure et pied de page) reste contenu dans la hauteur du viewport ; le document global ne défile pas. Si une vue dépasse l'espace disponible, seul son panneau de contenu défile. Prévoir le réflow mobile et les hauteurs de fenêtre réduites.
- Revue statique de `web/src/App.tsx`, `web/src/App.css`, `web/src/index.css`, `web/src/api/client.ts`, `web/src/api/bootstrap.ts`, `web/src/api/bootstrap-core.mjs`, `src/sensoriq/api/local_session.py`, `src/sensoriq/api/dependencies.py`, `src/sensoriq/api/session_manager.py` et `src/sensoriq/api/app.py`.
- Constat frontend : `api/client.ts` ne définit aucun middleware de traitement central des réponses 401. `App.tsx` conserve les espaces chargés dans l'état React ; le traitement d'erreur du GET ne vide pas explicitement ces données ni ne ferme l'état de session. La déconnexion vide les données uniquement dans l'onglet qui déclenche l'action. Aucun canal de synchronisation entre onglets n'est implémenté.
- Conséquence : le serveur bloque correctement les requêtes après expiration/révocation, mais une autre vue ou un autre onglet peut continuer à afficher des données déjà chargées jusqu'à une action locale ou un rechargement. Il s'agit d'un défaut de confidentialité côté présentation, pas d'un contournement de l'autorisation serveur.
- Décision de correction à préparer : traiter centralement le 401 d'authentification, effacer immédiatement toutes les données protégées et basculer l'interface vers l'état session expirée ; propager déconnexion/expiration aux autres onglets avec un mécanisme inter-onglets résistant aux événements périmés. Ne pas utiliser de heartbeat ni de polling périodique pour maintenir la session. Les signaux d'activité éventuels doivent correspondre à de vraies requêtes API authentifiées et confirmées par le serveur, pas à l'activité clavier/souris seule.
- Critères de test à ajouter avant clôture : 401 sur une requête protégée efface les données locales ; déconnexion dans un onglet masque les données dans les autres ; expiration idle/absolue entraîne la même protection ; un message inter-onglets périmé ne déconnecte pas une session valide ; aucune requête périodique ne renouvelle l'inactivité ; les onglets nouvellement ouverts sans jeton de lancement ne créent pas de session implicitement.
- Revue UI : `App.tsx` ne présente actuellement qu'une entrée de navigation fonctionnelle (« Espaces de travail »), sans routeur ni vues fonctionnelles indépendantes. `App.css` utilise `min-height: 100vh` pour le shell et le panneau principal, sans hauteur viewport contrainte ni gestion globale `overflow` ; le défilement général est donc possible. Aucun changement applicatif n'a été effectué dans cette mise à jour.
- CI de référence du HEAD documentaire précédent `0e06f3395dbfd360defc4b724d750093ebf03801` : run #175 (`48986436178`), 3/3 jobs terminés avec succès — PostgreSQL integration, check Ubuntu, check Windows. Cela valide le HEAD précédent, pas une future correction du comportement SPA.

**Statut :** le cycle serveur SEC-01 reste couvert par ses tests et la CI #174 ; le contrôle global de session est réouvert/étendu jusqu'à correction et tests du comportement SPA multi-onglets. La décision de navigation et le contrat de page fixe sont enregistrés, sans implémentation de nouvelles vues pendant cette passe corrective.

## 15. Exigences UX à conserver pour la phase d'interface — 12 décembre 2026

Les exigences ci-dessous sont des critères de conception à planifier après la stabilisation ; elles ne constituent pas une autorisation d'élargir la passe corrective actuelle.

- Navigation SPA dans la même fenêtre par défaut ; chaque section possède son espace et son URL/historique propres. Les liens doivent rester ouvrables explicitement dans un nouvel onglet via les comportements natifs du navigateur ; aucun nouvel onglet/fenêtre automatique au clic.
- Plusieurs onglets navigateur doivent garder leur état de navigation indépendant, tout en partageant correctement l'état d'authentification et la propagation de révocation/expiration.
- Shell d'application (sidebar, topbar, footer) ajusté au viewport et fixe, sans défilement global du document ; le panneau de contenu est la zone défilante lorsqu'un contenu dépasse.
- Panneaux de données, tableaux et graphiques repliables/dépliables, avec état visuel et accessibilité clavier/lecteur d'écran.
- Pagination réelle dans les vues de tableaux : taille de page, navigation, position et total ; l'API workspaces possède déjà limit/offset, mais cela ne prouve pas une pagination UI.
- Prévoir recherche, tri, filtres, zoom/plein écran et export des graphiques ou tableaux lorsque le besoin fonctionnel est défini ; ne pas ajouter de contrôles sans action réelle.
- Icônes graphiques réelles via une bibliothèque cohérente (par exemple Lucide React après vérification de dépendance/licence), pas d'emojis ni de glyphes Unicode décoratifs à la place d'icônes. Chaque bouton icon-only doit avoir un nom accessible et une infobulle utile.
- Les contrôles doivent rester utilisables en petit écran, en zoom/réflow, avec de grands volumes ; le repli visuel ne doit jamais supprimer les données.

Constats statiques actuels : `App.css` contraint encore le shell par `min-height: 100vh`, sans `height: 100dvh` ni overflow de panneau ; la SPA ne contient qu'une entrée de navigation réelle ; `App.tsx` utilise des glyphes pour certains symboles ; aucune dépendance d'icônes n'est déclarée dans `web/package.json`. Ces points restent des écarts UX à traiter dans la phase dédiée, pas dans le correctif session prioritaire.


## 16. SEC-01 — coordination de session côté SPA (12 décembre 2026)

- Implémentation sur la branche de stabilisation : `web/src/api/session-coordination.mjs` gère l'échéance d'inactivité et l'échéance absolue à partir des en-têtes émis par l'API ; le délai local est toujours le plus proche des deux.
- Le client OpenAPI observe les réponses authentifiées et centralise le traitement du problème `auth.required`. L'interface vide les espaces conservés dans React et passe à l'état fermé lorsque la session est invalidée.
- Déconnexion et expiration sont propagées par `BroadcastChannel`. Les messages de révocation et d'échéance sont associés à un identifiant de session opaque ; un message d'une ancienne session est ignoré. Les réponses 401 retardées portent l'identifiant de session utilisé à l'émission de la requête afin qu'une ancienne réponse ne puisse pas fermer une session plus récente.
- Une activité API authentifiée acceptée dans un autre onglet propage la nouvelle échéance d'inactivité. La limite absolue ne peut pas être repoussée par ce mécanisme. Aucun heartbeat, polling ou appel réseau périodique n'est ajouté.
- Tests Node déterministes : échéance idle/absolue, renouvellement d'activité entre onglets, messages périmés, révocation correspondante, session inconnue et 401 d'une ancienne session. Le run CI #185 a exécuté 18 tests frontend avec 18 réussites et 0 échec.
- CI #185 (run `48994467617`) sur le commit `8b63537de1dffbc80132f6d7cc4aba9f3a5a5364` : **3/3 jobs réussis** — Windows, Ubuntu et intégration PostgreSQL. Format, lint, tests frontend, build/typecheck, tests/couverture Python, packaging et migrations PostgreSQL sont validés sur ce HEAD.
- PR #3 reste ouverte, en brouillon et non fusionnée ; `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.

**Limites et statut :** SEC-01 reste partiellement ouvert jusqu'à un test de rendu React et un test navigateur multi-onglets réel couvrant expiration, déconnexion, navigation/retour au premier plan et conservation/effacement des données protégées. Le timer côté navigateur ne remplace jamais l'autorisation serveur ; toute requête reste contrôlée par l'API. Si `BroadcastChannel` n'est pas disponible, la coordination inter-onglets n'est pas assurée par ce mécanisme. Aucun test manuel sur le poste Windows du propriétaire n'a été exécuté.

## 17. SEC-01 — tests complémentaires de rendu et de synchronisation native (12 décembre 2026)

- Le composant d'alerte de session a été extrait dans `web/src/api/session-notice.mjs` avec sa déclaration TypeScript `.d.mts`. Un test de rendu statique React vérifie le rôle accessible `alert`, le titre et le message.
- Un test supplémentaire instancie deux véritables objets Node `BroadcastChannel` sur un canal isolé et deux coordinateurs de session ; l'invalidation émise par l'un doit être reçue par l'autre et effacer sa session.
- Le script `npm test` exécute désormais également le test de rendu `session-notice.test.mjs`.
- CI #187 (run `48995336520`) sur le commit `a0e76e4a7e0e66604c499cad2089b6bef74fbec0` : **3/3 jobs réussis** — Ubuntu, Windows et intégration PostgreSQL. Les tests frontend, lint/build/typecheck, tests et couverture Python, packaging et cycle de migration PostgreSQL ont réussi sur les jobs correspondants.
- Ces tests renforcent la couverture automatisée mais ne constituent pas un test du cycle de vie complet de `App.tsx` dans un navigateur, ni un test réel de deux onglets Chromium/Firefox. Ils ne vérifient pas non plus les scénarios visuels d'expiration, de retour au premier plan et d'effacement des données déjà rendues dans un navigateur.

**Statut :** SEC-01 reste partiellement ouvert. Exiger un parcours navigateur multi-onglets réel et une vérification intégrée du cycle de vie React avant clôture. Aucun heartbeat ni polling réseau n'a été ajouté. La CI verte ne remplace pas les vérifications manuelles ultérieures sur le poste Windows du propriétaire.

## 18. SEC-01 — préparation du parcours navigateur réel (12 décembre 2026)

- CI #189 (run `48995944199`) sur le commit `a955116fe403c1afe612a13be3bd29f32edb0971` : **3/3 jobs réussis** — Windows, Ubuntu et intégration PostgreSQL.
- Inspection du dépôt : `web/package.json` et le workflow CI ne déclarent ni Playwright ni Puppeteer. Les tests actuels utilisent Node natif, React SSR et `BroadcastChannel` natif sous Node ; ils ne constituent pas une preuve du comportement DOM et navigateur réel.
- Décision : ne pas fabriquer le lockfile ni introduire une dépendance navigateur sans exécution de npm. Un protocole manuel reproductible est ajouté dans `docs/SEC-01-browser-verification.md`, avec une base temporaire isolée, deux onglets, révocation et contrôle du 401.
- Le protocole est préparé mais **non exécuté**. Aucun résultat navigateur ne doit être présenté comme acquis.

**Statut :** SEC-01 reste partiellement ouvert jusqu'à exécution du protocole navigateur, puis couverture des scénarios d'expiration idle/absolue et de réponse tardive. Une automatisation Playwright pourra être décidée après génération normale du lockfile et validation de son coût CI. La CI #189 valide le code sur son commit, pas les parcours manuels du navigateur.


## 19. SEC-01 — conception de l'automatisation navigateur (12 décembre 2026)

- Revue du code réel effectuée sur le HEAD `9f7ddb5e3ebdf0963bdb857654ef08df83a5797f` : la CLI `sensoriq serve --data-root` lance Uvicorn sur `127.0.0.1:8000`, exécute les migrations SQLite, crée/réutilise `local-owner`, génère un jeton de lancement aléatoire et tente d'ouvrir le navigateur. Ce démarrage automatique du navigateur n'est pas une interface de démarrage adaptée à un job CI headless.
- Le contrat de session est confirmé : `POST /api/v1/local/session` échange le jeton de lancement dans le corps JSON et pose le cookie HttpOnly ; `DELETE /api/v1/local/session` révoque la session ; `GET /api/v1/workspaces` exige le cookie ; la création d'espace exige `name`, `description`, `retention_policy` et `settings`.
- Choix technique proposé : Playwright Test avec Chromium seul pour le premier incrément ; un serveur E2E dédié construit autour de `create_app`, d'une base SQLite temporaire, d'un propriétaire local et d'un jeton aléatoire injecté uniquement dans l'environnement du test. L'application doit servir le build Vite de production afin que le navigateur teste le même bundle que celui distribué. Ne pas détourner la CLI utilisateur ni exposer le jeton dans les logs.
- Premier scénario automatisé ciblé : échange du jeton dans le premier onglet, création/affichage d'un espace, ouverture d'un second onglet dans le même contexte, déconnexion dans le premier, effacement de l'espace dans le second, puis vérification d'un HTTP 401 côté API. Les expirations idle/absolue et les courses de réponses tardives seront ajoutées après validation de ce socle.
- **Aucun code Playwright ni dépendance n'a été ajouté à ce stade.** Le lockfile npm doit être généré par une vraie exécution de `npm install` dans un environnement ayant accès au registre npm ; il ne doit pas être écrit ou reconstitué manuellement. La présente étape est une décision d'architecture et une revue de faisabilité, pas une preuve E2E.
- Le workflow CI actuel n'a pas de job navigateur ; la CI #190 verte sur `9f7ddb5` ne valide donc pas le parcours Chromium. Garder SEC-01 partiellement ouvert jusqu'à un test navigateur réellement exécuté et rapporté.
- PR #3 reste ouverte, en brouillon et non fusionnée ; `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.

**Prochaine étape :** générer normalement la dépendance et le lockfile Playwright, puis implémenter le serveur E2E isolé et le scénario logout multi-onglets. Exécuter le job Chromium et les trois jobs existants sur le même commit avant toute clôture.

## 20. SEC-01 — CI documentaire #191 validée (12 décembre 2026)

- Le commit documentaire `64564d6778bc2a747e80b159bb835716017b8d7c` (`64564d6`) a été validé par le run CI #191 (`48998219220`).
- Résultat : **3/3 jobs réussis** — `check (ubuntu-latest)`, `check (windows-latest)` et `PostgreSQL integration`.
- Cette validation confirme la cohérence du dépôt sur ce commit, mais n'ajoute aucune preuve de navigateur : aucun test Playwright/Chromium n'est encore présent.
- Aucun code applicatif, dépendance ou lockfile n'a été modifié dans ce commit ; il documente uniquement la conception E2E.

**Statut :** SEC-01 reste partiellement ouvert jusqu'à l'exécution réelle d'un test navigateur multi-onglets. La prochaine étape technique demeure l'installation contrôlée de Playwright avec npm dans un environnement ayant accès au registre, puis le serveur E2E isolé et le premier scénario logout/401. Ne pas fabriquer le lockfile.


## 21. SEC-01 — dépendance Playwright verrouillée, tests navigateur à implémenter (12 décembre 2026)

- La dépendance de test `@playwright/test` a été ajoutée par `npm install --save-dev` exécuté sur un runner GitHub Actions Node 22 ; version résolue : **1.66.0** (`package.json` déclare `^1.66.0`, le lockfile fixe la résolution exacte).
- Le `package-lock.json` a été généré par npm, jamais édité manuellement.
- Run de préparation #2 (`48999757599`) : génération npm, `npm ci`, `npm audit`, lint frontend, tests Node et typecheck réussis. `npm audit` signale zéro vulnérabilité. La CI standard doit encore valider les manifestes committés sur le HEAD final, sur Windows, Ubuntu et PostgreSQL.
- Aucun test navigateur, configuration Playwright, installation Chromium ni serveur E2E n'est encore ajouté. SEC-01 reste partiellement ouvert.
- Le workflow temporaire de génération sera retiré après cette étape ; il ne fait pas partie de l'architecture CI permanente.

**Prochaine action :** concevoir le serveur E2E isolé et le premier test Chromium multi-onglets, puis ajouter un job navigateur permanent seulement après revue du harness et de ses limites.


## 22. SEC-01 — premier harness Playwright multi-onglets ajouté (12 décembre 2026)

- La dépendance `@playwright/test` est déjà verrouillée dans `web/package-lock.json`. Le script `npm run test:e2e`, la configuration Chromium et le premier scénario navigateur sont maintenant ajoutés.
- `scripts/e2e_server.py` démarre une application FastAPI dédiée avec une base SQLite créée dans un répertoire temporaire, migrations Alembic appliquées, propriétaire local dédié et jeton de lancement fourni uniquement par l'environnement du processus de test. La CLI utilisateur n'est pas appelée et aucune donnée utilisateur n'est réutilisée.
- Le test ouvre l'application avec le jeton à usage unique, crée un espace via l'API authentifiée, ouvre un second onglet dans le même contexte Chromium, déclenche la déconnexion depuis le premier onglet, vérifie l'effacement de la donnée protégée dans le second et exige un HTTP 401 sur l'API.
- Le workflow ajoute un job isolé Ubuntu/Chromium ; les jobs Windows, Ubuntu et PostgreSQL existants restent inchangés. Le navigateur et ses dépendances sont installés par Playwright dans le runner.
- **Statut au moment de la préparation : code ajouté, validation CI en attente.** Ne pas présenter le scénario E2E comme réussi avant la réussite du nouveau job sur le même SHA que les trois jobs standards.
- Le test couvre le parcours de révocation multi-onglets. Il ne couvre pas encore expiration idle/absolue, retour au premier plan ni réponses réseau tardives en navigateur. SEC-01 reste partiellement ouvert.

**Prochaine étape :** vérifier la CI complète (4 jobs) sur le HEAD courant. En cas d'échec, examiner les logs Chromium/harness et corriger uniquement la cause démontrée.


## 23. SEC-01 — diagnostic premier run Chromium (12 décembre 2026)

- CI #198 (run `49000710971`) sur le commit `81ba3aa9d096e1a8a386a16b90de03f75b786c30` : Ubuntu, Windows et PostgreSQL réussis ; Browser E2E (Chromium) en échec.
- Le log Playwright échoue sur l'attente du titre français « Vos espaces ». Le composant utilise les traductions i18next sélectionnées depuis `navigator.language` ; la configuration Chromium ne fixait pas la locale. Le test dépendait donc implicitement de la langue par défaut du runner.
- Correction ciblée : fixer `locale: "fr-FR"` dans le contexte navigateur Playwright, cohérent avec les libellés français utilisés dans les assertions. Aucun code de session ou métier n'est modifié.
- Statut : correctif poussé, validation du nouveau commit par les quatre jobs CI en attente. SEC-01 reste partiellement ouvert jusqu'à preuve E2E verte.


## 24. SEC-01 — synchronisation du bootstrap E2E (12 décembre 2026)

- CI #199 (run `49001630116`) sur `9b3c1a6b8ff141d50091210719250c5a72b2739e` : Windows, Ubuntu et PostgreSQL réussis ; Chromium échoue sur le POST de création d'espace (`401` au lieu de `201`).
- Cause identifiée : l'assertion initiale attendait le titre « Vos espaces », rendu statiquement avant la fin du bootstrap React. Le test pouvait donc lancer la route protégée avant l'échange du jeton et la pose du cookie.
- Correction ciblée du test : attendre le bouton « Déconnexion », visible seulement après la résolution du bootstrap ; vérifier le cookie `sensoriq_launch` et ses attributs non secrets (`HttpOnly`, `SameSite=Strict`, `Path=/api/v1`) ; préciser `credentials: "same-origin"` sur le POST.
- Aucun changement du code d'authentification/session ni des contrôles de sécurité de production. `locale: fr-FR` reste nécessaire pour les libellés français.
- Validation du correctif en attente d'une CI complète sur le nouveau SHA. SEC-01 reste ouvert jusqu'à réussite du parcours Chromium multi-onglets.

## 25. SEC-01 — synchronisation du test sur l'échange HTTP (12 décembre 2026)

- CI #200 (run `49002876010`) sur `5e9a99cad1a7c09b2b5f45ff602020352b478f57` : Ubuntu, Windows et PostgreSQL réussis ; Chromium échoue car le bouton « Déconnexion » n'est pas trouvé dans les 5 secondes. Le journal ne permet pas de conclure si l'échange du jeton a échoué ou si seul l'état d'interface/son libellé diffère.
- Le test ne prend plus la présence d'un bouton traduit comme preuve de synchronisation. Il attend la réponse réelle `POST /api/v1/local/session`, vérifie le statut `204`, puis attend le cookie `sensoriq_launch` et contrôle uniquement ses attributs non secrets.
- Cette modification rend le point de défaillance observable : si l'échange échoue, l'assertion indique directement son statut HTTP ; si l'échange réussit, le test continue avec la session établie.
- Aucun changement des contrôles de sécurité ni de l'authentification de production. Validation CI du nouveau SHA requise ; SEC-01 reste ouvert.

## 26. SEC-01 — diagnostic isolé du jeton E2E (12 décembre 2026)

- CI #201 (run `49003469535`) sur `66fc2e0f86f65f672196b511f76684c6998f913a` : Windows, Ubuntu et PostgreSQL réussis ; Chromium échoue sur `POST /api/v1/local/session` avec HTTP 401 au lieu de 204.
- Le code de session indique que ce statut signifie que le jeton ne correspond pas au jeton attendu ou qu'il a déjà été consommé. Le journal CI ne permet pas de départager ces possibilités ni de prouver que Playwright et le serveur E2E utilisent la même valeur.
- Diagnostic ajouté uniquement à `scripts/e2e_server.py`, serveur éphémère réservé aux tests : avant la navigation, le test compare le jeton reçu à celui du serveur et au condensat configuré dans le gestionnaire, puis vérifie qu'il n'est pas déjà consommé. La réponse ne contient que trois booléens ; aucun jeton ni condensat n'est exposé. Cette route n'existe pas dans l'application de production.
- Aucun changement de l'authentification de production, des cookies ou des règles d'accès. Le diagnostic n'est pas une correction : il doit être validé par la CI sur le nouveau SHA.
- SEC-01 reste ouvert jusqu'à réussite du scénario Chromium multi-onglets. PR #3 reste ouverte, en brouillon et non fusionnée ; `main` reste inchangée.

**Prochaine action :** lire les trois résultats du diagnostic dans la CI, corriger uniquement la cause confirmée, puis exiger les quatre jobs verts sur le même commit.


## 27. SEC-01 — transmission fiable du jeton au worker Playwright (12 décembre 2026)

- CI #202 (run `49004829903`) sur le commit `526b95e8d008cc6e9808963102fe3b1d13f333a4` : PostgreSQL réussi ; Windows et Ubuntu échouent sur Ruff (ordre des imports dans `scripts/e2e_server.py`) ; Chromium échoue avant la navigation.
- Le diagnostic Chromium établit que `manager_token_matches_server=true` et `token_already_consumed=false`, mais `provided_token_matches_server=false`. La divergence se situe donc entre la valeur lue par le test Playwright et celle injectée dans le serveur éphémère ; ce résultat ne justifie aucun changement de l'authentification de production.
- Correction ciblée : le processus de configuration Playwright écrit le jeton aléatoire dans un fichier temporaire privé ; le worker du test lit exactement ce fichier. Le serveur continue de recevoir le jeton via son environnement. Le fichier est supprimé après le test. Le serveur existant n'est plus réutilisé, car il pourrait avoir été démarré avec un jeton différent.
- Correction Ruff : imports regroupés dans l'ordre attendu.
- Validation en attente : nouvelle CI sur le SHA résultant. SEC-01 reste ouvert jusqu'à réussite du parcours Chromium multi-onglets et des quatre jobs sur le même commit.


## 28. SEC-01 — transmission du jeton via l'environnement du runner Playwright (12 décembre 2026)

- CI #204 (run `49006085336`) sur `7d7b82a3715c839d3f0a8878eaafb0684953bfc7` : Windows, Ubuntu et PostgreSQL réussis ; Chromium échoue avant la navigation. Le diagnostic indique `manager_token_matches_server=true`, `token_already_consumed=false`, mais `provided_token_matches_server=false`.
- Le fichier temporaire partagé n'a donc pas fourni au worker la valeur attendue par le serveur. Le résultat confirme un défaut de transmission côté harness ; il ne justifie aucune modification de l'authentification de production.
- Correction ciblée : le processus de configuration Playwright définit désormais `SENSORIQ_E2E_LAUNCH_TOKEN` dans son propre environnement. Le worker de test lit cette variable héritée ; le serveur éphémère reçoit explicitement la même valeur dans `webServer.env`. Le fichier temporaire et sa logique de suppression sont supprimés.
- Le jeton reste aléatoire à chaque exécution et le serveur existant n'est pas réutilisé. La route de diagnostic reste temporairement présente dans le seul serveur E2E pour vérifier la transmission ; elle n'est pas ajoutée à l'application de production.
- Validation requise : les quatre jobs doivent réussir sur le même SHA avant de considérer le harness fiable. SEC-01 reste ouvert.


## 29. SEC-01 — jeton fourni directement par le serveur E2E (12 décembre 2026)

- CI #205 (run `49022570435`) sur `e34a8e52124d0b18f7fb8c7243782162d673db01` : Windows, Ubuntu et PostgreSQL réussis ; Chromium échoue toujours avant la navigation. Le test et le serveur n'utilisent pas le même jeton malgré les tentatives de partage par fichier puis par environnement.
- Pour supprimer entièrement cette synchronisation interprocessus, le serveur E2E génère maintenant lui-même un jeton aléatoire et le conserve dans l'application de test. Le test le récupère par une route dédiée du serveur E2E, lié exclusivement à `127.0.0.1`. La configuration Playwright ne génère ni ne transmet plus de jeton.
- Cette route n'est jamais montée dans l'application de production ; elle ne retourne le jeton que dans le serveur éphémère local du test. La base SQLite reste temporaire. Aucun code d'authentification de production n'est modifié.
- La route de diagnostic précédente est supprimée, car le nouveau mécanisme évite la divergence au lieu de seulement la mesurer. Validation CI requise sur le nouveau SHA ; SEC-01 reste ouvert jusqu'au succès complet du scénario multi-onglets.


## 30. SEC-01 — actualisation de la liste après création API (12 décembre 2026)

- CI #206 (run `49022882402`) sur `5aa68fe2a08a6bfa863e24d48203c36a3affbdd1` : Windows, Ubuntu et PostgreSQL réussis ; Chromium échoue après la création d'espace, sur l'attente de son titre dans la première page.
- Le POST de création exécuté directement par Playwright retourne bien HTTP 201. L'inspection de `web/src/App.tsx` montre que la liste est chargée au montage React et conservée dans l'état local ; une création HTTP directe ne déclenche pas de rafraîchissement de cet état. L'assertion immédiate sur la première page était donc incorrecte.
- Correction limitée au test : après le POST 201, recharger la première page. Le bootstrap sans fragment de lancement se termine immédiatement et la session existante reste portée par le cookie limité à `/api/v1` ; l'application relit alors la liste protégée. Le scénario ouvre ensuite le second onglet et vérifie la révocation multi-onglets comme prévu.
- Aucun changement du code métier, de l'authentification, des cookies ou des contrôles de sécurité de production.
- Validation requise : quatre jobs CI verts sur le nouveau SHA. SEC-01 reste ouvert jusqu'à réussite du parcours Chromium complet.


## 31. SEC-01 — empêcher la réactivation par une réponse tardive (12 décembre 2026)

- Revue du coordinateur SPA : après un appel à `invalidate()` alors qu'aucun identifiant de session n'a encore été observé, `observeResponse()` pouvait accepter une réponse authentifiée arrivée en retard et remettre le verrou interne `invalidated` à `false`.
- Ce cas peut se produire si une requête protégée est encore en vol au moment où la déconnexion ou l'invalidation locale se termine. Il s'agit d'une course d'état côté navigateur ; les autorisations serveur restent appliquées par l'API.
- Correction ciblée : `observeResponse()` ignore désormais toute réponse lorsque le coordinateur est déjà invalidé. Une nouvelle session dans un document neuf passe par un nouveau bootstrap ; une réponse d'une requête antérieure ne peut pas rétablir l'état local.
- Test de régression ajouté : invalider avant de connaître l'identifiant, puis livrer une réponse authentifiée tardive ; vérifier qu'aucun identifiant, échéance ou message de synchronisation n'est rétabli.
- Aucun changement de `App.tsx`, du serveur, des cookies, des routes métier ou du contrat d'authentification.
- Validation CI requise sur le nouveau SHA : les quatre jobs Windows, Ubuntu, PostgreSQL et Chromium doivent réussir. SEC-01 reste partiellement ouvert ; les tests Chromium d'expiration et de réponse tardive intégrée restent à compléter.


## 32. SEC-01 — invalidation inter-onglets avant la première réponse (12 décembre 2026)

- Nouvelle course identifiée à la relecture : un onglet qui n'a pas encore reçu sa première réponse authentifiée ne connaît pas son identifiant de session. Il ignorait donc le message d'invalidation émis par un autre onglet. Une réponse déjà autorisée par le serveur, mais retardée dans le réseau, pouvait alors établir l'identité locale après la déconnexion.
- Correction ciblée dans web/src/api/session-coordination.mjs : lorsqu'un document sans identité reçoit une invalidation inter-onglets portant un identifiant, il invalide également son état local et ignore toute réponse tardive. Un onglet qui connaît déjà un autre identifiant continue d'ignorer les messages obsolètes.
- Test unitaire ajouté pour l'invalidation reçue avant la première réponse authentifiée.
- Test Chromium étendu : troisième onglet, réponse authentifiée retenue après le serveur, déconnexion dans le premier onglet, puis libération de la réponse ; l'interface du troisième onglet doit rester fermée et ne pas réafficher l'espace.
- Cette correction ne modifie ni le serveur, ni les cookies, ni les délais de production, ni les autorisations API. Validation CI requise sur le nouveau SHA ; SEC-01 reste partiellement ouvert pour les expirations idle/absolue réelles et le retour au premier plan.


## 33. SEC-01 — expirations réelles dans Chromium (12 décembre 2026)

- Ajout d'un endpoint de préparation réservé au serveur E2E éphémère : chaque scénario reçoit un jeton de lancement et un gestionnaire de sessions neufs. Il ne modifie pas les routes ni les paramètres de l'application livrée.
- Les durées courtes sont limitées au harness : 8 s / 60 s pour le scénario d'inactivité et 60 s / 8 s pour le scénario de durée absolue. Le scénario par défaut du test multi-onglets conserve 120 s / 600 s.
- Test Chromium d'inactivité : l'onglet authentifié passe en arrière-plan au-delà de l'échéance, puis revient au premier plan. L'interface doit être invalidée et l'API protégée doit répondre 401.
- Test Chromium de durée absolue : la session doit être fermée à l'échéance absolue alors que sa limite d'inactivité est plus longue ; l'API protégée doit répondre 401.
- Les valeurs de production (1800 s d'inactivité et 43200 s absolues par défaut) ne sont pas modifiées.
- Validation CI requise sur le nouveau SHA. SEC-01 ne sera clôturé qu'après réussite de ces scénarios Chromium et examen des éventuelles courses restantes.


## 34. SEC-01 — robustesse du test de visibilité Chromium headless (12 décembre 2026)

- CI #211 : le scénario de durée absolue et le scénario multi-onglets ont réussi. Le test d'inactivité a échoué avant l'attente d'expiration, car Chromium headless conservait document.visibilityState à "visible" malgré l'ouverture d'une autre Page. Il s'agissait d'une hypothèse invalide du test, pas d'un défaut observé dans le coordinateur.
- Correction du harness Playwright : simuler explicitement le cycle hidden → visible et suspendre uniquement le minuteur client long du scénario pendant la phase masquée. Au retour visible, l'événement visibilitychange doit provoquer checkExpiry() et fermer la session expirée.
- Le gestionnaire serveur conserve le délai idle de 8 s / absolu 60 s pour ce scénario. Le code produit, les délais de production et le coordinateur ne sont pas modifiés.
- Nouvelle validation CI requise sur le commit de correction.


## 35. SEC-01 — effacement de données réellement affichées après expiration (12 décembre 2026)

- Renforcement des deux tests Chromium d'expiration : chaque scénario crée un espace protégé via l'API, recharge l'application avec le cookie HttpOnly existant, puis attend que le nom de cet espace soit réellement affiché.
- Après expiration idle ou absolue, le test exige simultanément l'alerte de session fermée, la disparition du titre de l'espace protégé, l'absence du bouton de déconnexion et une réponse 401 de l'API protégée.
- Le test couvre ainsi le chemin UI de nettoyage des données et la protection côté serveur, pas seulement le minuteur local.
- Aucun changement de code produit ni de configuration de session de production. Validation CI requise sur le nouveau SHA.


## 36. SEC-01 — clôture des scénarios d'acceptation (12 décembre 2026)

- Validation finale sur le commit bac62cc9b687916d40c003d1d0aed370240c2203, CI #214 : Windows, Ubuntu, PostgreSQL et Browser E2E Chromium réussis (4/4).
- Trois tests Chromium réussis : expiration idle avec simulation du cycle de visibilité hidden → visible et throttling du minuteur ; expiration absolue malgré une limite idle plus longue ; révocation multi-onglets avec réponse authentifiée retardée.
- Les deux scénarios d'expiration créent un espace réellement persisté et affiché, puis vérifient sa disparition de l'interface, la disparition du bouton de déconnexion, l'alerte de session fermée et le refus API HTTP 401.
- Le scénario multi-onglets vérifie également qu'une réponse protégée retardée ne réintroduit pas l'espace après révocation.
- Conclusion : SEC-01 est clôturé pour les scénarios d'acceptation définis et testés sous Chromium. Ce statut n'est pas une certification générale de sécurité ni une validation de tous les navigateurs ; l'automatisation du cycle de visibilité est simulée en headless pour tester le comportement de reprise.
- Les valeurs de production restent inchangées (1800 s idle / 43200 s absolu par défaut). Aucun changement des règles d'autorisation serveur.


## 37. WEB-A11Y — commandes et navigation clavier sur mobile (12 décembre 2026)

- Défaut constaté à 520 px et moins : le CSS masque le texte des boutons .theme-button. Le bouton Déconnexion ne contenait pas d'icône et devenait donc visuellement vide, malgré son nom accessible implicite.
- Correction : icône SVG visible pour déconnexion et thème, aria-label et title explicites ; remplacement des glyphes de navigation et de carte d'espace par des SVG décoratifs. Aucun caractère pictographique n'est requis pour comprendre les commandes.
- Nouveau test Chromium à 320 px : boutons déconnexion/thème visibles et nommés, SVG visibles, absence de débordement horizontal, premier arrêt clavier sur le lien d'évitement, puis focus sur main-content.
- Les styles de focus visibles existants sont conservés. Vérifier CI avant de poursuivre l'audit WCAG clavier/lecteur d'écran.


## 38. WEB-A11Y — parcours clavier et seuils responsive (12 décembre 2026)

- Extension du test Chromium : après le lien d'évitement et le focus du contenu, le parcours clavier inverse vérifie le focus visible sur thème, déconnexion, EN, FR, navigation et marque.
- Contrôle de débordement horizontal aux largeurs 320, 390, 520, 521, 600, 800, 801, 1024 et 1280 px afin de couvrir les seuils CSS de 520 et 800 px.
- Validation CI requise. Le contrôle actuel ne remplace pas un audit manuel lecteur d'écran ni une vérification des contrastes de tous les composants futurs.


## 39. WEB-A11Y — débordement au breakpoint 521 px (12 décembre 2026)

- CI #217 : le test keyboard passe, mais le contrôle responsive détecte un débordement horizontal à 521 px. Le breakpoint mobile était fixé à 520 px ; à 521 px, les boutons Déconnexion et thème retrouvaient leurs libellés longs alors que la barre latérale restait compacte jusqu'à 800 px.
- Correction : appliquer la disposition compacte des boutons à toute la plage tablette (max-width: 800 px), avec icônes SVG visibles, aria-label et title conservés. Le breakpoint 520 px ne porte plus seul la compaction des actions.
- Le test conserve les contrôles à 320, 390, 520, 521, 600, 800, 801, 1024 et 1280 px. Validation CI requise.


### Validation CI — WEB-A11Y responsive

- CI #218, commit dc510bf5b4a26c3a389d4ec08852c9ea457186e6 : Windows, Ubuntu, PostgreSQL et Browser E2E réussis (4/4).
- Les 4 tests Chromium réussissent, dont la matrice de débordement à 9 largeurs (320–1280 px) et le parcours clavier avec focus visible.
- Le débordement détecté à 521 px est corrigé par la compaction des actions sur toute la plage tablette jusqu'à 800 px.
- L'audit manuel lecteur d'écran et l'inspection visuelle sur appareils réels restent à faire.


## 40. PKG-01 — smoke test du bundle servi depuis la roue installée (12 décembre 2026)

- La revue de scripts/package_smoke.py a confirmé l'installation isolée, le CLI, la migration Alembic et l'existence de index.html, mais n'assertait pas que create_app reconnaissait l'interface complète ni que le répertoire assets contenait les fichiers JS/CSS.
- Renforcement du smoke test de roue : après installation isolée et migration, instancier SQLAlchemyMetadataStore et create_app depuis le package installé ; exiger web_available, la route racine, le montage /assets et la présence d'au moins un fichier JS et CSS dans les ressources packagées.
- Cela vérifie la composition de l'application et les ressources frontend de la roue, sans démarrer un serveur ni modifier le runtime.
- Validation CI requise sur le nouveau SHA.


### Validation CI — PKG-01

- CI #220, commit f35eee512ae3e37087491dc27ab674a54e2371ce : Windows, Ubuntu, PostgreSQL et Browser E2E réussis (4/4).
- Le smoke test de la roue s'exécute avec succès sur Windows et Ubuntu ; il vérifie maintenant le CLI, la migration, la création de l'application installée, web_available, les routes / et /assets et les fichiers JS/CSS packagés.
- PKG-01 est clôturé pour la validation de composition du package et des ressources frontend. Le lancement réel du serveur installé et les tests de déploiement restent à traiter dans la phase packaging/déploiement.


## 41. WEB-A11Y — noms accessibles des sélecteurs de langue (12 décembre 2026)

- Les boutons de langue exposaient seulement les libellés visibles « FR » et « EN ». Le groupe était correctement nommé « Langue » et aria-pressed indiquait la sélection, mais les noms des boutons n'étaient pas explicites pour les technologies d'assistance.
- Ajout de aria-label localisés (« Français » / « Anglais », « French » / « English ») tout en conservant les abréviations visuelles et l'état aria-pressed.
- Le test Chromium vérifie les noms accessibles, l'état sélectionné et le parcours clavier.
- Validation CI requise sur le nouveau SHA.


### Validation CI — noms accessibles des langues

- CI #222, commit 14f87d5aad8e81650d238b1ef632dc0d9c08aef5 : Windows, Ubuntu, PostgreSQL et Browser E2E réussis (4/4).
- Le test Chromium confirme les noms localisés Français/Anglais, les états aria-pressed et le parcours clavier complet vérifié sur la page d'espaces.


## 42. WEB-A11Y — changement de langue et mise à jour des noms accessibles (12 décembre 2026)

- Extension du test Chromium : basculer Français → English → Français et vérifier les noms accessibles des boutons, aria-pressed, le titre de page et l'attribut lang du document.
- Cela vérifie que les libellés accessibles suivent réellement la langue active, et pas seulement l'état initial français.
- Validation CI requise.


## 43. WEB-A11Y — précision du sélecteur de titre dans le test de langue

- CI #224 : l'E2E de bascule de langue a échoué car le sélecteur "Workspaces" correspondait à plusieurs titres dont le texte contenait ce terme.
- Correction du test : exiger le titre exact au niveau 1, sans modifier l'interface ni les traductions.
- Les tests session et les autres jobs de CI ont réussi sur ce run ; nouvelle validation CI requise.


### Validation CI — sélecteur de titre anglais

- CI #225, commit 5b66fcefdbcbef5eebd598e550ab5ce4b4db5eda : Windows, Ubuntu, PostgreSQL et Browser E2E réussis (4/4).
- Les quatre tests Chromium réussissent ; la bascule de langue Français → English → Français valide les noms accessibles, aria-pressed, le titre H1 et l'attribut lang.


## 44. WEB-A11Y — couverture contrastes et tailles des cibles (12 décembre 2026)

- CI #226 : 4/4 réussis sur le commit 8e7e246637e3f22750fc9568a07e01db2a5a441e.
- Renforcement des tests de contraste : texte principal sur page/surface en clair et sombre ; indicateur de focus sur accent-soft ; icône d'erreur sur son fond (seuil non-textuel 3:1).
- Renforcement du test E2E mobile : taille réelle des boutons déconnexion, thème et langue vérifiée à au moins 24 × 24 CSS px.
- Ratios calculés pour l'icône d'erreur actuelle : 4,75:1 ; indicateur de focus clair sur accent-soft : 5,28:1 ; focus sombre sur accent-soft : 5,60:1.
- Validation CI requise sur le nouveau SHA. L'audit lecteur d'écran manuel reste ouvert.


### Validation CI — contrastes et tailles des cibles

- CI #227, commit ce6cb8d76bc4babab1bfebccbe866fdfda15d6ce : Windows, Ubuntu, PostgreSQL et Browser E2E réussis (4/4).
- Les tests frontend vérifient le contraste du texte principal et secondaire, des focus rings sur page/surface/accent-soft, l'icône d'erreur, et les cibles interactives réelles de 24 × 24 px minimum.
- Les quatre tests Chromium réussissent.


## 45. DB-01 — revue complémentaire concurrence et atomicité (12 décembre 2026)

- Relecture de src/sensoriq/adapters/metadata_store.py et tests/integration/test_metadata_store.py : aucune anomalie supplémentaire identifiée dans le périmètre actuel.
- Couverture confirmée : SQLite WAL, foreign_keys, busy_timeout 5000 ms ; BEGIN IMMEDIATE pour les écritures ; création espace + événement d'audit atomique ; conflit de nom sous concurrence SQLite et PostgreSQL ; huit ajouts d'audit concurrents sans perte ; timeout de verrou SQLite sans événement partiel ; rollback complet espace + audit lors du timeout.
- PostgreSQL : migration, JSONB/UUID/timestamps timezone-aware, trigger append-only et concurrence de création/audit couverts par les tests d'intégration.
- Aucun correctif requis à cette étape. Limites restantes : stress prolongé multi-processus, crash/reprise après arrêt brutal, restauration/sauvegarde et scénarios d'indisponibilité PostgreSQL prolongée ; à traiter avec les tests de résilience avant déploiement.
- CI #228, commit 2d7b701aac57a1421757116b2568d9359508e187 : 4/4 réussis.


## 46. T-007 / ADR-005 / ADR-006 — revue du benchmark S1 (12 décembre 2026)

- Relecture de benchmarks/s1.py, benchmarks/s1_engine.py, tests/integration/test_s1_benchmark.py, du rapport JSON et des ADR-005/006 : le générateur est déterministe (seed), la matrice couvre 18 combinaisons + le cas cible 10 M × 10, les contrôles valident lignes, colonnes, types et taux de valeurs manquantes.
- Le banc isole ses fichiers dans un répertoire temporaire hors dépôt, vérifie l'espace disque, fixe threads/mémoire, désactive l'auto-chargement d'extensions et écrit le rapport JSON de façon atomique après chaque cas.
- Aucun défaut de correction ou de sécurité identifié dans le périmètre du spike. Les ADR restent acceptées pour la faisabilité S1.
- Limite importante confirmée : rapport de référence = une répétition par cas, un seul poste Windows et données synthétiques. Le résultat est reproductible, mais ne fournit ni médiane/variance ni qualification multi-matériel ou données réelles.
- À prévoir avant de figer les objectifs de production : au moins 3–5 répétitions par cas cible, médiane et dispersion, exécution Linux, données représentatives, mesures froides/chaudes et suivi du pic RSS/disque. Les cas 10 M × 100 montrent déjà que SUMMARIZE dépasse 30 s (40,44 s) ; la cible < 30 s ne s'applique qu'au cas 10 M × 10.
- Aucun changement de code requis maintenant : il s'agit d'un spike validé, pas d'une performance contractuelle. CI #229, commit b14ed0273762fc02eed3f813069028805c98be27 : 4/4 réussis.


## 47. WEB-A11Y — libellé du mode local et infobulle de navigation compacte (12 décembre 2026)

- Revue au HEAD `fce16f64003c9a57fb52ccdf07b60d23581e5ec2` : à 800 px et moins, le sélecteur responsive appliquait `display: none` au libellé « Mode local », le retirant de l'arbre d'accessibilité ; le lien actif « Espaces » n'avait pas de `title`.
- Correction ciblée : le libellé du mode local reste dans le DOM et est visuellement masqué avec une technique de texte accessible (positionnement/clipping), sans masquer le point d'état décoratif. Le lien actif reçoit un `title` traduit via i18next.
- Test Chromium étendu aux largeurs compactes 320, 390, 520, 521, 600 et 800 px ; vérification du libellé présent et non `display:none`, et du titre du lien en français et en anglais.
- CI #230 sur le HEAD précédent : 4/4 réussis. Le présent correctif doit encore être validé par une nouvelle CI sur son propre SHA.
- Aucun changement des sessions, de l'authentification, des autorisations ou des fonctions métier. Revue lecteur d'écran réelle et appareils physiques toujours à effectuer.


### Ajustement du test WEB-A11Y — assertion CSS calculée (12 décembre 2026)

- CI #231 sur `22cdd5d33f012a121470639192bf44f9737b490a` : Windows, Ubuntu et PostgreSQL réussis ; Chromium échoue uniquement parce que le test attendait `display: inline`, alors que le navigateur calcule `display: block` pour le `span`.
- Le journal confirme que le libellé « Mode local » est bien attaché au DOM ; l'échec concerne la valeur attendue par le test, pas sa présence ni son positionnement absolu.
- Ajustement du test : attendre la valeur CSS calculée `block`, conserver l'assertion `position: absolute` et les vérifications de titre localisé. Aucun changement du CSS ou du code applicatif.
- Nouvelle CI requise sur le nouveau SHA avant de considérer cette correction validée.


## 48. CI — version Python unique et cohérente (12 décembre 2026)

- Revue du workflow au HEAD `7cf45f4e76d2599b539ae446947f2df94fa8d631` : `.python-version` fixait Python 3.12.16, mais le job Windows imposait 3.12.10 ; Ubuntu, PostgreSQL et Chromium utilisaient 3.12.16. Aucun objectif de compatibilité multi-patch n'était documenté.
- Correction du workflow : les quatre jobs lisent désormais la version depuis `.python-version` via `python-version-file`. Le fichier devient l'unique source de vérité ; aucune version de dépendance ou contrainte `requires-python` n'est modifiée.
- CI #232 sur le HEAD précédent : 4/4 réussis (Windows, Ubuntu, PostgreSQL, Chromium). Cette validation ne couvre pas encore le changement de sélection Python ; la nouvelle CI doit valider le nouveau SHA.
- TEST-01 reste ouvert : la couverture est affichée dans les logs en format `term-missing`, sans seuil arbitraire ; l'archivage d'un rapport HTML/XML et l'analyse des zones faibles restent à décider.
- L'audit manuel avec lecteur d'écran et sur appareils réels reste hors de portée de la CI headless.


### Correction CI — version Python disponible sur Windows (13 décembre 2026)

- CI #233 sur le HEAD `0546d0787c23d3bf16010c6a448f540fb1c0686c` : Ubuntu, PostgreSQL et Browser E2E réussis ; Windows échoue avant l'installation des dépendances et avant les tests.
- Cause exacte dans les logs `actions/setup-python` : le runner `windows-2025` ne dispose pas de Python 3.12.16 x64 dans son cache/manifeste. Le job s'arrête à l'étape de sélection de l'interpréteur ; aucun test Windows n'a été exécuté.
- Le correctif précédent avait centralisé la sélection sur `.python-version`, mais la valeur 3.12.16 n'était pas installable sur ce runner. La version 3.12.10 avait déjà été utilisée avec succès par le job Windows dans la CI #232.
- Ajustement minimal : `.python-version` passe à `3.12.10`. Les quatre jobs continuent à lire ce fichier via `python-version-file`, ce qui conserve une source unique et une version commune. Aucun changement de code applicatif, de dépendances verrouillées, de `requires-python` ou de tests.
- Ce choix doit être confirmé par la CI déclenchée sur le nouveau SHA, en particulier Windows ; ne pas déclarer la correction validée avant 4/4 jobs réussis sur le même SHA.


### Correction CI — sélection de la série Python 3.12 (13 décembre 2026)

- CI #234 sur le HEAD `05ca33040ddc81db9d9a58d892a09133c6a0cf15` : Windows réussit avec Python 3.12.10 ; Ubuntu, PostgreSQL et Browser E2E échouent tous avant les tests.
- Cause commune dans les logs : Python 3.12.10 x64 n'est pas disponible pour le runner Ubuntu 26.04. La tentative précédente en 3.12.16 avait échoué sur Windows 2025. Les deux patch versions sont donc trop spécifiques pour être garanties sur les images de runners utilisées.
- Correction : `.python-version` passe à `3.12`, en conservant `python-version-file` dans les quatre jobs. `actions/setup-python` sélectionne ainsi une version stable disponible de la série 3.12 sur chaque OS ; uv lit également la série 3.12. Aucun changement des dépendances verrouillées, de `requires-python`, du code applicatif ou des tests.
- La version patch exacte peut différer selon le runner ; le contrat commun devient Python 3.12.x. La CI doit confirmer que chaque plateforme sélectionne un patch compatible et exécute réellement ses tests.
- Ne pas considérer le correctif validé avant 4/4 jobs réussis sur le nouveau SHA.


## 49. TEST-01 — revue de couverture et conversions SQL portables (13 décembre 2026)

- CI #235 sur le commit `767d205f7cd10e6f3a94093cda170e64da1a784b` : 4/4 jobs réussis (Windows, Ubuntu, PostgreSQL, Chromium).
- Le job Ubuntu rapporte 64 tests réussis, 4 ignorés faute d'URL PostgreSQL dans ce job (les tests PostgreSQL sont exécutés dans le job dédié), et 90 % de couverture Python avec branches : 1 009 instructions, 70 manquantes, 188 branches, 42 branches partielles.
- La couverture n'est pas publiée comme artefact : aucun artefact n'est attaché au run #235 ; le tableau `term-missing` est seulement dans les logs.
- Le module `adapters/db_types.py` est le moins couvert (74 %). Il porte des invariants de persistance importants : UUID, normalisation UTC et objet JSON entre SQLite et PostgreSQL. La revue des tests existants montre que les chemins d'intégration sont couverts, mais que plusieurs branches de conversion et rejets de valeurs invalides ne sont pas testés directement.
- Action ciblée ajoutée dans le commit en cours : tests unitaires des conversions et cas limites de `UUIDText`, `UTCDateTime` et `JSONDocument`, sans modifier le code de production ni fixer de seuil arbitraire. Les résultats doivent être confirmés par la CI sur le nouveau SHA.
- Les autres taux (logging 85 %, session_manager 87 %, CLI 87 %) seront analysés après cette vérification, selon les risques fonctionnels et non par simple optimisation du pourcentage.
- TEST-01 reste ouvert jusqu'à l'analyse du rapport complet et à la décision sur l'archivage HTML/XML. Aucun seuil global n'est adopté à ce stade.


### Suivi TEST-01 — correction de la règle Ruff PT011 (13 décembre 2026)

- CI #236 sur le commit `111ae52861400e7498adb079cfb10de8926fb6a0` : PostgreSQL et Chromium réussissent ; Windows et Ubuntu échouent tous deux à l'étape Ruff.
- Cause précise : l'assertion du rejet d'un nombre JSON non fini utilisait `pytest.raises(ValueError)` sans `match`, ce qui déclenche PT011. Il ne s'agit pas d'un échec fonctionnel observé dans le code de production.
- Le message d'erreur est vérifié dans l'implémentation : `json.dumps(..., allow_nan=False)` lève `ValueError` avec le texte `Out of range float values are not JSON compliant`. Le test est resserré sur ce message exact.
- Correctif limité au test et à la traçabilité ; aucun changement du code applicatif ou de la configuration Ruff. La CI du nouveau SHA doit confirmer les quatre jobs avant de clôturer cette action.


### Suivi TEST-01 — correction des erreurs Mypy strict dans les tests SQL (13 décembre 2026)

- CI #237 sur le commit `4311a33e5409d3246a46affbfe3584c30cb0674a` : PostgreSQL et Chromium réussissent ; Windows et Ubuntu échouent tous deux à l’étape Mypy, après réussite de Ruff.
- Les cinq diagnostics sont confinés à `tests/unit/test_db_types.py` : trois appels au constructeur `sqlite.dialect()` non annoté dans les stubs SQLAlchemy, et deux incompatibilités d’invariance de `dict` causées par l’inférence du dictionnaire JSON de test.
- Correction : obtenir le dialecte SQLite via `create_engine("sqlite://").dialect` (API typée ; aucune connexion n’est ouverte et le moteur est libéré), puis annoter explicitement le document comme `dict[str, object]`. Les appels PostgreSQL existants ne déclenchaient aucun diagnostic et sont conservés.
- Aucun assouplissement de `mypy strict`, aucune exclusion, aucun `type: ignore`, aucune modification du code de production ou des dépendances. Validation attendue sur le nouveau SHA : Ruff, Mypy, tests unitaires et quatre jobs CI.


### Suivi CI #238 — correction Ruff RUF002 (13 décembre 2026)

- Run `49042444042` sur `d388975f75b78556ee3925099a8058e456faa95d` : Windows et Ubuntu échouent tous deux à `uv run ruff check`, règle RUF002.
- Cause exacte : apostrophe typographique U+2019 dans la docstring du helper `_sqlite_dialect` (`l’API`). Le contrôle `Ruff` échoue avant Mypy ; l'étape Mypy est donc `skipped`. Ce run ne permet pas de conclure sur Mypy.
- Correction : remplacer cette apostrophe par l'apostrophe ASCII dans la docstring, sans changement fonctionnel. Le correctif précédent des types reste en place ; il devra être effectivement revalidé lorsque la CI atteindra Mypy.
- Les autres étapes précédant Ruff, dont build de roue, smoke test de package, lint et build frontend, ont réussi sur les deux plateformes. PostgreSQL et Chromium ont réussi dans ce run.
- TEST-01 reste ouvert jusqu'à réussite des quatre jobs et validation effective des étapes Mypy et pytest.


### Suivi CI #239 — diagnostics Mypy sur les tests SQL (13 décembre 2026)

- Run `49042708681` sur HEAD `5f37ef99441e006861342644ceebd7f800dd1e4d` : PostgreSQL et Browser E2E Chromium réussissent ; Windows et Ubuntu échouent tous deux à l'étape `Types`.
- Les journaux confirment trois diagnostics `no-untyped-call`, tous dans `tests/unit/test_db_types.py`, sur les appels à `postgresql.dialect()` (lignes 27, 44 et 68). Ruff passe cette fois ; Mypy est effectivement exécuté.
- La correction précédente du dialecte SQLite et l'annotation du document JSON ne déclenchent plus de diagnostic. Le défaut restant est isolé à la fabrique PostgreSQL non typée des stubs SQLAlchemy.
- Correctif ciblé proposé : centraliser cette fabrique dans `_postgresql_dialect()`, en typant explicitement le callable avec `cast(Callable[[], Dialect], ...)`. Aucun assouplissement de Mypy strict, aucun `type: ignore`, aucune modification du code de production ou des dépendances.
- Validation attendue : Ruff, Mypy, tests Python et quatre jobs CI sur le nouveau SHA. TEST-01 reste ouvert jusque-là.


### Suivi — implémentation du helper PostgreSQL (13 décembre 2026)

- Le helper `_postgresql_dialect()` est implémenté dans `tests/unit/test_db_types.py` et les trois appels directs ont été remplacés.
- Le type du callable est explicité via `Callable[[], Dialect]` et `cast`, sans neutraliser le contrôle strict.
- HEAD correctif : `236d3d4d7bf2a5a3378326512d74c47532979bfa`. La validation Ruff/Mypy/tests et la CI 4/4 restent en attente ; ne pas considérer TEST-01 comme clôturé.

## 50. TEST-01 — validation des conversions SQL et couverture actualisée (13 décembre 2026)

- CI #242 (run `49043831746`) sur HEAD `d4f3cd40c83cb41bf570ff402249715b93b77d8e` : les quatre jobs réussissent (Windows, Ubuntu, PostgreSQL, Browser E2E Chromium). Les étapes Ruff, Mypy strict, tests Python/couverture, build et smoke test de la roue passent sur Windows et Ubuntu.
- Le rapport de couverture Ubuntu affiche 93 % avec branches incluses : 1 009 instructions, 56 manquantes, 188 branches, 28 branches partielles. `src/sensoriq/adapters/db_types.py` passe à 100 % (75 instructions, 32 branches, aucune manquante), contre 74 % avant les tests ajoutés.
- Autres zones à examiner selon le risque : `api/session_manager.py` 87 %, `adapters/logging.py` 85 %, `cli/main.py` 87 %. Les écarts de couverture ne constituent pas à eux seuls des défauts.
- Aucun artefact de couverture n'est attaché au run #242 ; le rapport reste disponible dans les logs du job Ubuntu. La publication HTML/XML reste une décision ouverte de TEST-01.
- Revue ciblée du gestionnaire de sessions : les tests existants couvrent échange unique/concurrent, expirations à l'authentification, révocation et calcul des échéances. Des branches de rejet (jeton absent/incorrect/non ASCII), jeton de session inconnu, expiration détectée par `status()` et révocation d'une entrée non ASCII ne sont pas directement exercées.
- Ajout en cours, limité à `tests/unit/test_local_sessions.py` : tests déterministes de ces chemins, sans modification du gestionnaire, des règles d'authentification ou des délais par défaut. La validation Ruff/Mypy/pytest et la CI 4/4 du nouveau SHA restent obligatoires.

### Correction CI #243 — formatage des tests de session (13 décembre 2026)

- Run `49044410553` sur le commit `c5711940b8db3184495d6327f057e7caf1f2045a` : Windows et Ubuntu échouent uniquement à l'étape Ruff Format ; Ruff signale un espacement de lignes dans `tests/unit/test_local_sessions.py` autour de la ligne 148.
- PostgreSQL et Browser E2E Chromium réussissent. Les étapes pytest et Mypy ne sont pas atteintes sur Windows/Ubuntu : aucun résultat sur les nouveaux tests ne peut être déduit de ce run.
- Correction strictement cosmétique : ajout de la ligne vide requise entre deux fonctions de test. Aucune assertion, logique, configuration ou production code modifié.
- Nouveau run obligatoire pour confirmer Format, Mypy, pytest et les quatre jobs.


## 51. TEST-01 — validation des sessions et revue du filtrage des journaux (13 décembre 2026)

- CI #244 (run `49044709069`) valide le HEAD `d64001c8ed9039d9c33fd6285be06c99eb08b0b0` : 4/4 jobs réussis (Windows, Ubuntu, PostgreSQL, Browser E2E Chromium).
- Sur Windows et Ubuntu, Ruff Format, Ruff, Mypy strict, contrats d'architecture, tests Python/couverture, analyse et build web, construction de roue et smoke test du package réussissent.
- Les tests Python donnent 72 réussis et 4 ignorés dans chaque job Windows/Ubuntu ; les 4 ignorés dépendent de l'URL PostgreSQL et sont exécutés dans le job PostgreSQL dédié, lui-même réussi.
- Couverture Ubuntu : 94 % avec branches, 1 009 instructions, 49 manquantes, 188 branches et 22 partielles. `api/session_manager.py` atteint 100 % ; les nouveaux tests de rejet/expiration/révocation sont effectivement exécutés.
- Revue statique de `adapters/logging.py` : pas de défaut de production confirmé. Les chemins tuples et rendu console étaient présents dans le code mais non directement testés. Ajout ciblé de tests pour vérifier la récursivité du masquage des secrets dans les tuples, la préservation des données d'entrée et le masquage des messages en rendu console.
- Ces deux nouveaux tests et la présente mise à jour documentaire sont postérieurs au HEAD validé par CI #244 ; ils restent à valider par la prochaine CI. Aucun changement du code de production, de la configuration de journalisation ou des dépendances.

## Revue CLI — chemins d'échec du démarrage (13 décembre 2026)

- Revue statique de `src/sensoriq/cli/main.py` et de `tests/unit/test_cli.py` : configuration, migration, initialisation du propriétaire local, bind loopback et ouverture navigateur sont structurés avec retours d'erreur stables.
- Aucun défaut de production démontré dans le périmètre inspecté ; aucun changement de code applicatif.
- Lacunes de tests ciblées : serveur qui termine avant `server.started` et navigateur qui refuse l'ouverture. Deux tests ajoutés pour vérifier les codes `server.startup_failed` et `server.browser_open_failed`, ainsi que l'arrêt demandé du serveur dans le second cas.
- Validation CI requise sur le nouveau SHA. L'audit CLI n'est pas clôturé avant réussite des quatre jobs et exécution réelle des tests Python.

## Revue du chargeur de configuration — chemins d'erreur (13 décembre 2026)

- Rapport CI #247 : `src/sensoriq/adapters/settings_loader.py` à 91 % de couverture (branches incluses dans le calcul global).
- Inspection du chargeur et de `tests/unit/test_settings_loader.py` : les priorités défaut/fichier/environnement/CLI et les rejets de clés inconnues TOML/environnement sont déjà testés.
- Trois chemins insuffisamment couverts ont été ciblés : fichier illisible (PermissionError), valeur invalide d'une variable d'environnement connue et surcharge CLI inconnue.
- Tests ajoutés uniquement dans `tests/unit/test_settings_loader.py`. Aucun changement des règles de configuration, du chargeur, des dépendances ou du code de production.
- CI du nouveau SHA requise avant clôture.


### Suivi CI #248 — correction du formatage settings_loader (13 décembre 2026)

- CI #248 (run `49047352157`) sur le HEAD `578177b76141aa3514b6371ea336cb79a5aacdca` : Windows et Ubuntu échouent à l'étape Ruff Format ; les deux signalent une ligne vide manquante avant `test_unreadable_config_file_has_stable_error` dans `tests/unit/test_settings_loader.py`.
- PostgreSQL et Browser E2E Chromium réussissent. Les étapes Ruff, Mypy et pytest/couverture n'ont pas été exécutées sur Windows/Ubuntu après l'échec du formatage.
- Correctif limité à l'espacement PEP 8 dans le fichier de tests ; aucun changement d'assertion, de logique de configuration ou de code de production.
- La CI du nouveau SHA doit confirmer Format, Mypy, pytest/couverture et les quatre jobs avant clôture de la revue du chargeur.


## Revue API — erreurs HTTP et cohérence de l'authentification (13 décembre 2026)

- Revue statique de `api/app.py`, `api/problems.py`, `api/dependencies.py`, `api/workspaces.py` et `api/local_session.py`, avec lecture des tests d'intégration et de sécurité.
- Les contrats courants sont déjà testés : problèmes RFC 9457, 401 avec `WWW-Authenticate`, 404, 405 avec `Allow`, validation 422 sans écho des valeurs, 409, 413, 500 sans détails internes, 503, correlation ID et en-têtes de sécurité.
- Aucun défaut de production démontré. Deux chemins limites étaient insuffisamment exercés : statut HTTP générique hors des codes 404/405, et session qui expire entre `authenticate()` et `status()`. Ajout de tests d'intégration dédiés : conservation des en-têtes d'une HTTPException 418 et refus 401 lorsque le statut de session est devenu indisponible après authentification.
- Modification limitée à `tests/integration/test_api.py`. Aucun changement de production, des règles de session, des statuts existants, de la sécurité ou des dépendances. Validation Ruff/Mypy/pytest et CI 4/4 requise avant clôture.
- Couverture observée au HEAD `7f230e6` : `api/app.py` 93 %, `api/dependencies.py` 92 %, `api/problems.py` 96 %, `api/workspaces.py` 94 %. Ces pourcentages servent à repérer les chemins non exercés, pas à imposer 100 %.


### Suivi CI #250 — correction Ruff Format des tests API (13 décembre 2026)

- Sur le HEAD `381b5dd7824536e86cc8bddec3818a9da83ce9ff`, le job Ubuntu de CI #250 échoue à Ruff Format dans `tests/integration/test_api.py` : une ligne vide excédentaire avant le nouveau test HTTP 418.
- Le job PostgreSQL réussit. Au moment du relevé, Windows et Chromium sont encore en cours ; ne pas conclure sur leur résultat final.
- Correction limitée à l'espacement entre fonctions de test. Aucun changement d'assertion, de logique ou de code de production.
- La validation complète des deux tests API est reportée au run du SHA correctif.


### Revue API — cas limites Host/Origin (13 décembre 2026)

- La CI #251 valide le HEAD `214ebb3efe3db56c4268ba721680401cb9df80db` sur les quatre jobs : Windows, Ubuntu, PostgreSQL et Browser E2E Chromium.
- Revue de `_local_authority`, `_origin_authority` et du middleware `enforce_local_request_security` : les contrôles rejettent les hôtes non loopback, ports non autorisés, userinfo, chemins, query strings, fragments et origines hors HTTP ou non concordantes. Aucun défaut de production démontré.
- Couverture de sécurité renforcée dans `tests/security/test_api_identity.py` par des cas Host/Origin malformés et non locaux, et vérification des en-têtes de sécurité ainsi que du correlation ID sur les réponses rejetées.
- Aucun changement du code de production, des règles de confiance, des ports, des sessions ou des dépendances. Validation CI 4/4 du nouveau SHA requise.
- Point suivant de la revue API : limites de métadonnées JSON (valeurs non finies, nombre de nœuds) et chemins de limite du middleware de corps.


### Revue API — bornes des métadonnées et précontrôle du corps (13 décembre 2026)

- CI #252 (run `49049279806`) valide le HEAD `7b83f3a62fdf2864669d53c06bea45fc7ddc52e9` : Windows, Ubuntu, PostgreSQL Integration et Browser E2E Chromium réussissent (4/4).
- Revue de `WorkspaceCreate.validate_metadata_bounds` : le code rejette déjà les nombres JSON non finis avec `allow_nan=False`, et compte les nœuds de l'arbre JSON avec une limite inclusive de 4 096 par objet. Aucun défaut de production démontré.
- Les tests antérieurs couvraient la profondeur et la taille en octets, mais pas explicitement NaN/±Infinity ni la frontière exacte 4 096/4 097 nœuds. Tests d'intégration ajoutés pour ces cas, sans modification du validateur.
- Revue de `RequestBodyLimitMiddleware` : le précontrôle d'un `Content-Length` supérieur à la limite renvoie déjà 413 avant lecture du flux ; le contrôle streaming demeure en défense complémentaire. Test ASGI direct ajouté pour prouver l'absence de lecture et d'appel de la route lorsque la longueur déclarée dépasse la limite.
- Aucun changement du code de production, des limites 256 KiB/64 KiB/16 niveaux/4 096 nœuds, des contrats HTTP, des dépendances ou de la sécurité. Validation Ruff/Mypy/pytest et CI 4/4 du nouveau SHA requise.


### Correction du banc de test des valeurs JSON non finies (13 décembre 2026)

- CI #253 (run `49049594409`) a échoué : les trois cas NaN/±Infinity étaient rejetés par l'encodeur JSON de TestClient avant l'envoi HTTP. Le test ne sollicitait donc pas le validateur de l'API. Aucun défaut de production n'est établi.
- Correction du test : envoi du corps JSON brut contenant les tokens NaN/Infinity, afin que le parseur JSON serveur puis le validateur `allow_nan=False` soient effectivement exercés.
- Ruff a également demandé un reformatage d'une expression `next(...)` dans le test ASGI Content-Length ; correction de présentation uniquement.
- Le job Chromium était vert ; les échecs des jobs Linux/PostgreSQL et Windows sont attribués aux défauts de test/formatage identifiés. Nouvelle CI obligatoire sur le nouveau SHA.


### Revue persistance — récupération après rollback transactionnel (13 décembre 2026)

- La revue de `SQLAlchemyMetadataStore._write_session` confirme que chaque opération d'écriture utilise une session/transaction dédiée ; les exceptions de flush doivent annuler toute la transaction.
- Les tests existants vérifient déjà le rollback d'une création d'espace lorsque l'insertion de l'événement d'audit échoue, ainsi que les conflits de nom et de propriétaire absent. Ils ne prouvaient pas explicitement qu'une écriture valide suivante réussit sur le même objet store après ces échecs.
- Test complémentaire ajouté dans le helper d'intégration partagé SQLite/PostgreSQL : après les scénarios de rollback et de contraintes, créer un nouvel espace avec son événement, puis vérifier les deux persistances. Aucun changement de production, de schéma, de délai, de configuration ou de dépendance.
- Validation attendue : CI complète Windows, Ubuntu, PostgreSQL et Chromium sur le nouveau SHA. La revue de récupération transactionnelle reste ouverte jusqu'à cette validation.


### Correction CI #257 — formatage du test de récupération transactionnelle (13 décembre 2026)

- CI #257 (run `49052412658`) : Ubuntu et Windows échouent tous deux à l'étape `ruff format --check` sur la même assertion de `tests/integration/test_metadata_store.py`. Ruff demande de reformater le set-comprehension sur plusieurs lignes en une assertion compacte avec l'ensemble attendu réparti sur plusieurs lignes.
- PostgreSQL Integration et Browser E2E Chromium réussissent. Les étapes ultérieures d'analyse statique, de typage et de tests Python sont sautées sur Windows/Ubuntu à cause de l'échec précoce du formatage ; il ne s'agit pas d'échecs de tests métier.
- Correction strictement conforme au format Ruff. Aucune assertion, logique de persistance, transaction, production, migration ou dépendance modifiée.
- Relancer la CI complète sur le SHA correctif avant de conclure le point.


### Validation CI #258 — récupération transactionnelle (13 décembre 2026)

- HEAD validé : `4fa9381471d84062c8649119ff2db6abf8810cac`. CI #258 / run `49052769733` réussit sur les quatre jobs : Windows, Ubuntu, PostgreSQL Integration et Browser E2E Chromium.
- Windows et Ubuntu exécutent effectivement Format, Ruff, Mypy strict, contrats d'architecture et pytest/couverture. Ubuntu : 97 tests réussis, 4 ignorés (cas PostgreSQL réservés au job dédié) ; couverture globale 96 % (1 009 instructions, 27 manquantes, 188 branches, 15 partielles).
- Le test de récupération après rollback passe sur SQLite et PostgreSQL via le helper partagé : après les échecs d'écriture, une nouvelle création conserve l'espace et son événement d'audit. Le point de récupération transactionnelle est clôturé pour les scénarios couverts.
- Aucun changement de production, migration, dépendance ou configuration dans le correctif Ruff ; seul le format de l'assertion a changé.
- Prochaine revue ciblée : SEC-01, test d'intégration de l'intercepteur frontend `openapi-fetch` sur HTTP 401 `auth.required`. Les tests Chromium actuels couvrent la déconnexion multi-onglets et l'expiration, mais leur requête 401 de vérification utilise `fetch` natif et ne sollicite pas directement l'intercepteur `web/src/api/client.ts`. Aucun défaut de production n'est encore démontré.



### SEC-01 — test E2E de l'intercepteur openapi-fetch ajouté (13 décembre 2026)

- Ajout dans `web/e2e/session.spec.ts` d'un parcours navigateur dédié : échange d'un jeton de lancement, création puis affichage d'un espace protégé, révocation côté serveur, rechargement de l'application et observation du GET des espaces en HTTP 401.
- Le GET de vérification est exécuté par le code applicatif via `openapi-fetch`, donc traverse réellement l'intercepteur de `web/src/api/client.ts`. Le test vérifie ensuite l'affichage de l'état « déconnecté », la disparition de l'espace et l'absence du bouton de déconnexion.
- Aucun code de production, schéma API, dépendance ou configuration modifié. Le test est ajouté mais reste **non validé** jusqu'à réussite de la CI Chromium et des quatre jobs sur le nouveau HEAD.
- Le scénario complète le test multi-onglets existant, qui continue de vérifier la révocation et les réponses tardives.


## SEC-01 — clôture après CI #261 (13 décembre 2026)

- CI #261 / run `49089159118` valide le HEAD `5e54401f11165d6a0ddeb93c2801d846559bb30d` : Windows, Ubuntu, PostgreSQL Integration et Browser E2E Chromium réussissent (4/4).
- Le nouveau test E2E traverse le client `openapi-fetch` de l'application : après révocation serveur, le GET des espaces retourne 401 ; l'intercepteur invalide la session et l'interface retire les données protégées et le contrôle de déconnexion.
- Les tests E2E existants vérifient également expiration idle/absolue, révocation multi-onglets et neutralisation d'une réponse authentifiée tardive. Les tests unitaires de `session-coordination.mjs` vérifient le plafond absolu, l'invalidation et le rejet des messages de session obsolètes.
- Revue statique de `App.tsx`, `client.ts` et `session-coordination.mjs` : aucun heartbeat ou polling périodique n'est implémenté. Une réponse authentifiée effective peut actualiser l'échéance idle ; l'échéance absolue ne peut pas être prolongée. Aucune modification de production n'était nécessaire.
- SEC-01 est clôturé pour le périmètre livré. Risque résiduel documenté : pas de fallback explicite si `BroadcastChannel` est indisponible ; à réévaluer si la matrice de navigateurs supportés l'exige.


## Revue WEB-02 — annonces des résultats asynchrones (13 décembre 2026)

- Revue statique de `web/src/App.tsx`, `web/src/api/session-notice.mjs`, `web/src/i18n.ts`, `web/src/App.css`, `web/src/index.css` et `web/e2e/accessibility.spec.ts`.
- Les contrôles principaux possèdent des noms accessibles et des états FR/EN exposés par `aria-pressed`. Le lien d'évitement cible un `main` focusable ; le focus visible est défini pour les liens/boutons et le conteneur principal. Le chargement est représenté par un état de statut, les erreurs par une alerte, et les icônes décoratives sont masquées aux technologies d'assistance.
- Lacune confirmée : après le chargement, le remplacement du message de chargement par la liste ou l'état vide n'était pas contenu dans une région live persistante. Le changement asynchrone pouvait donc ne pas être annoncé clairement à un lecteur d'écran.
- Correction limitée à `web/src/App.tsx` : ajout d'une région nommée « Vos espaces » avec `aria-live="polite"` et `aria-busy={loading}`. Les résultats (liste ou état vide) sont rendus dans cette région ; les erreurs restent dans leur alerte dédiée. Aucun changement API, backend, dépendance ou logique métier.
- Test E2E Chromium renforcé dans `web/e2e/accessibility.spec.ts` : vérifie le nom de région, `aria-live`, `aria-busy=false` après stabilisation et la présence de la liste ou de l'état vide.
- Le test automatise les attributs et le rendu, mais ne remplace pas un essai manuel avec NVDA/VoiceOver/TalkBack. La CI complète sur le HEAD final reste requise avant de déclarer la correction validée.


### Ajustement du test WEB-02 après CI #269 (13 décembre 2026)

- CI #269 / run `49091146016`, HEAD `993ac935d2c3e35b0180459b989e4f39b7b00915` : Ubuntu et PostgreSQL réussissent ; Browser E2E échoue sur le nouveau test d'accessibilité ; Windows était encore en cours lors de la lecture du log.
- Cause exacte : Playwright `getByRole("region", { name: "Vos espaces" })` correspondait à deux éléments : la section `#workspaces` (landmark implicite) et la région live interne. Il s'agit d'une ambiguïté du sélecteur de test, pas d'un défaut de l'interface.
- Correction limitée au test : restreindre le locator à `page.locator("#workspaces").getByRole("region", { name: "Vos espaces" })`. Aucun changement de production.
- Vérifier les quatre jobs CI sur le nouveau HEAD avant de considérer WEB-02 validé.


## Revue WEB-03 — cohérence des erreurs de déconnexion (13 décembre 2026)

- Revue statique de `web/src/App.tsx`, `web/src/api/client.ts`, `web/src/api/bootstrap.ts`, `web/src/api/session.ts`, `web/src/i18n.ts`, ainsi que des parcours E2E de session.
- Les erreurs de bootstrap et de lecture de la liste disposent de messages dédiés ; le client centralise le traitement de `401 auth.required`. Le changement de thème et de langue repose sur des contrôles React/i18next et le test d'accessibilité vérifie déjà le changement de langue FR/EN.
- Défaut confirmé : si la requête de déconnexion échouait, `errorCode` devenait `session.logoutFailed`, mais le composant `SessionNotice` conservait le titre `workspaces.errorTitle`. L'alerte associait donc un titre de chargement des espaces à une erreur de déconnexion.
- Correction minimale : sélection du titre d'alerte selon le code d'erreur et ajout des libellés `session.logoutErrorTitle` en français et anglais. Aucune modification du contrat API, de la session ou de la logique métier.
- Test E2E ajouté : réponse simulée HTTP 503 sur le DELETE de session ; vérifie le titre « Déconnexion impossible », le message traduit, le maintien du contrôle de déconnexion (la session n'a pas été fermée) et l'absence du titre erroné.
- La validation CI du HEAD final est requise. Portée restante WEB-03 : ajouter des tests navigateur dédiés aux échecs de bootstrap et du GET des espaces en 5xx, et vérifier les interactions de thème ; le changement de langue est déjà couvert par WEB-02.


### Extension WEB-03 — bootstrap, chargement et thème (13 décembre 2026)

- Défaut complémentaire confirmé par revue : l'échec du POST d'échange de jeton passait bien l'interface en état `failed` et arrêtait le spinner, mais le titre de l'alerte restait « Impossible de charger les espaces ». Il s'agit d'un libellé incohérent avec l'échec d'ouverture de session.
- Correction : titre dédié « Ouverture de session impossible » / « Unable to open session », sélectionné lorsque `session === "failed"`. Le titre de déconnexion corrigé précédemment reste distinct.
- Tests E2E ajoutés dans `web/e2e/session.spec.ts` : bootstrap POST 503 (titre/message, spinner absent, bouton de déconnexion absent) et GET espaces 503 (titre/message de chargement, `aria-busy=false`, spinner absent, session prête).
- Test E2E ajouté dans `web/e2e/accessibility.spec.ts` : force le thème système clair, bascule vers sombre puis revient au clair ; vérifie `data-theme` et le nom accessible du bouton après chaque changement.
- Le test de changement de langue FR/EN existait déjà dans le parcours d'accessibilité WEB-02. **CI #285 / run `49099001394` verte 4/4** sur le HEAD `1ca3f62d0871211a19903caed539154bdaf95e92` (Windows, Ubuntu, PostgreSQL Integration, Browser E2E Chromium) ; les tests navigateur des trois scénarios et du thème passent. La seule limite observée : après un échec GET, l'utilisateur doit recharger la page pour relancer la lecture ; aucun bouton de nouvelle tentative n'est proposé.


### WEB-03 — reprise ciblée après échec du chargement des espaces (13 décembre 2026)

- Revue du HEAD précédent : CI #287 / run `49099214275` verte 4/4 (Windows, Ubuntu, PostgreSQL Integration, Browser E2E Chromium). Le test existant prouvait le rendu d'une erreur GET 503, mais aucun moyen de relancer la requête n'était fourni sans recharger la page.
- Correction de `web/src/App.tsx` : ajout d'un compteur de tentative qui relance uniquement le GET `/api/v1/workspaces` via le client OpenAPI. Le contrôle « Réessayer » n'est affiché que lorsque la session est prête et que l'erreur ne concerne pas la déconnexion. Il remet la région de résultats en chargement et efface l'erreur avant la nouvelle lecture.
- Traductions FR/EN ajoutées dans `web/src/i18n.ts`. Style dédié ajouté dans `web/src/App.css` afin que le contrôle reste visible sur petits écrans, où les boutons de la barre d'outils masquent leur texte.
- Test Playwright remplacé/étendu dans `web/e2e/session.spec.ts` : première lecture GET simulée en 503, clic sur « Réessayer », deuxième lecture transmise au serveur ; vérifie la disparition de l'alerte, le retour de l'état vide et le maintien de la session. Aucun changement backend, API, stockage, authentification ou dépendance.
- Statut : correction et test ajoutés ; **CI du HEAD final à vérifier** sur les quatre jobs avant clôture. Vérifier en particulier le parcours Chromium et le build/typecheck web.


### Ajustement du test de reprise après CI #293 (13 décembre 2026)

- CI #293 / run `49101144607` sur le HEAD `4b72eb1652e359acfe98eb8e0f91aa146a721af4` : Ubuntu et PostgreSQL Integration réussissent ; Browser E2E échoue uniquement sur l'assertion qui attendait systématiquement `.empty-panel` après la reprise. Le job Windows a été annulé lors du déclenchement du run suivant ; il n'a donc pas de verdict pour ce SHA.
- Cause : la base de test peut déjà contenir un espace créé par un scénario précédent. La seconde lecture réussit, mais le résultat légitime peut donc être une liste plutôt que l'état vide. Le test faisait une hypothèse injustifiée sur le contenu de la base ; aucun défaut de production n'est établi.
- Correction du test : exiger exactement un des deux états possibles dans la région de résultats (`.workspace-list` ou `.empty-panel`), tout en conservant les assertions sur la disparition de l'alerte, la fin du chargement et le maintien de la session.
- Aucun code applicatif, backend, API, authentification, stockage ou dépendance modifié par cet ajustement. CI complète à relancer sur le nouveau HEAD ; ne pas clôturer WEB-03 avant réussite des quatre jobs.


### Validation WEB-03 après correction du test — CI #297 (13 décembre 2026)

- HEAD validé : `71746119a757aae87b9937bc8522d2fe1d881146`, CI #297 / run `49101358322` verte 4/4 : Windows, Ubuntu, PostgreSQL Integration et Browser E2E Chromium.
- Le test de reprise couvre désormais les deux résultats de lecture valides (liste non vide ou état vide) ; le scénario Chromium passe, ainsi que les contrôles web, types, Format/Ruff/Mypy, tests Python/couverture, build de roue et migrations PostgreSQL.
- La correction UX « Réessayer » est validée sur ce HEAD. WEB-03 peut être clôturé pour les scénarios automatisés couverts. La vérification manuelle avec lecteur d'écran réel de WEB-02 reste indépendante et ouverte.
- Cette note documentaire crée un nouveau commit : vérifier de nouveau les quatre jobs CI sur le HEAD qui la contient avant de reprendre l'audit.


## Revue CLI — exceptions au démarrage du serveur et du navigateur (13 décembre 2026)

- HEAD de départ : `e3943e135822c429fec59d41ae4cc6bc77905351`, CI #299 / run `49101590309` verte 4/4 (Windows, Ubuntu, PostgreSQL Integration, Browser E2E Chromium).
- Revue de `src/sensoriq/cli/main.py` et `tests/unit/test_cli.py` : les retours négatifs simples étaient déjà couverts (serveur terminé avant `started`, navigateur qui retourne `False`). Deux chemins d'exception n'étaient pas normalisés : exception levée par `server.serve()` avant le démarrage et exception levée par `webbrowser.open()`.
- Correction ciblée : ces deux cas retournent désormais les codes stables `server.startup_failed` et `server.browser_open_failed`. En cas d'échec du navigateur, la CLI demande l'arrêt du serveur avant de retourner. Les exceptions ne sont pas exposées à l'utilisateur dans le message CLI.
- Tests ajoutés dans `tests/unit/test_cli.py` : `OSError` lors du démarrage serveur et `webbrowser.Error` lors de l'ouverture du navigateur ; les tests existants de retour normal et de refus `False` sont conservés.
- Aucun changement de contrat CLI, de configuration, de réseau, de dépendance ou de fonctionnalité métier. La CI #301 est déclenchée sur le HEAD de code `255f1a1ab31d82e8cfb4cff2196b10104f9421d3` ; la validation complète reste en attente jusqu'à réussite des quatre jobs sur le HEAD final documentaire.


### Revue CLI — validation CI #303 (13 décembre 2026)

- HEAD validé : `8713d68a34fe6b79b0d294565dbc65ee70950187`, CI #303 / run `49104298732` verte 4/4 : Windows, Ubuntu, PostgreSQL Integration et Browser E2E Chromium.
- Les deux tests de non-régression couvrant l'exception de démarrage serveur et l'exception d'ouverture navigateur passent dans la suite Python ; les contrôles web, le packaging isolé et le cycle Alembic PostgreSQL passent également.
- La correction CLI est validée par la CI complète sur le HEAD contenant les deux fiches documentaires. Clôture de ce point pour le périmètre automatisé couvert ; aucun changement de contrat CLI ni de fonctionnalité métier.


### SEC-02 — extension du filtrage des noms de secrets en texte libre (13 décembre 2026)

- Revue de src/sensoriq/adapters/logging.py et tests/unit/test_logging.py : le filtrage récursif des champs structurés couvre déjà les clés composées, mais le filtre des messages libres ne reconnaissait que les noms courts (password, secret, token, api_key, etc.).
- Risque identifié : des noms fréquents comme client_secret, access_token, refresh_token, x-api-key et X-Auth-Token pouvaient laisser leur valeur visible dans un message de journal.
- Correction ciblée : le motif des messages libres reconnaît maintenant les variantes préfixées/suffixées autour des familles de noms sensibles. Les formats JSON/console, les clés structurées et le contexte de corrélation ne sont pas modifiés.
- Test de non-régression ajouté avec ces cinq variantes et vérification de l'absence de chacune des valeurs sensibles.
- Commits de code/test : 04d4a15c30ef91dbe863b07e766fb8052e8b22b6 et 5f2884111159268896703128c7f47c6a4b9666be. Validation CI en attente sur le HEAD documentaire final ; ne pas clôturer SEC-02 avant les quatre jobs verts.


### SEC-02 — extension aux autres identifiants d'authentification (13 décembre 2026)

- Après validation CI de la première extension, poursuite de la revue des noms de champs sensibles : private_key, access_key, credential, passwd et passphrase n'étaient pas explicitement couverts par le filtre des messages libres ni par la liste des clés structurées.
- Le filtre reconnaît maintenant ces familles de noms, avec normalisation des séparateurs déjà appliquée aux clés structurées. Les tests vérifient les cinq variantes en texte libre et dans un objet structuré, tout en confirmant qu'un champ non sensible reste visible.
- Commits : correctif 10e6d574fda1900fed923f2fd64a23f367921e83 ; tests d2d13abce211ad447c19fe7ee9262f83a0fd2285.
- Validation CI sur le HEAD documentaire final en attente. Ne pas considérer SEC-02 entièrement clos avant réussite des quatre jobs sur ce HEAD.


### SEC-02 — correction du formatage du test (13 décembre 2026)

- CI #311 / run `49108078955` : Windows et Ubuntu échouaient tous deux à l’étape `Format` ; PostgreSQL Integration et Browser E2E Chromium réussissaient.
- Les journaux Ruff identifient un seul bloc non formaté dans `tests/unit/test_logging.py` : cinq valeurs d’essai placées sur une seule ligne. Aucun échec de test fonctionnel ou de logique de masquage n’a été observé.
- Correction limitée au formatage de cette liste, sans modification des assertions ni du code de production. Commit `efcedc4ee83db9aba29a413612204039a580e2cd`.
- CI du nouveau HEAD documentaire à vérifier avant clôture de SEC-02. Ne pas poursuivre l’audit tant que les quatre jobs ne sont pas verts.


### SEC-02 — masquage des en-têtes HTTP Authorization Basic (13 décembre 2026)

- Après validation CI #314 (run \`49109061395\`) sur le HEAD \`fd002c85fc50c4e32b94400ca88f65bd211b4eb2\`, la revue des messages libres a identifié un cas non couvert : \`Authorization: Basic <base64>\`. Le motif générique pouvait masquer le schéma \`Basic\` sans masquer la valeur encodée.
- Ajout d'un motif ciblé qui remplace l'en-tête Basic complet avant les autres filtres ; ajout d'un test unitaire vérifiant l'absence de la chaîne Base64 et la conservation du libellé masqué.
- Modifications : \`src/sensoriq/adapters/logging.py\` (commits \`665d19d\`, puis correction du motif \`46a8d56\`) et \`tests/unit/test_logging.py\` (commit \`b2f64f7\`). Aucun changement du format JSON/console ou des contrats applicatifs.
- CI complète requise sur le HEAD documentaire final avant clôture de SEC-02.


### SEC-02 — correction du formatage du test Authorization Basic (13 décembre 2026)

- CI #319 / run `49109939508` sur le HEAD `70f849b881869316d439e98d8d6da49516d44e69` : Windows et Ubuntu échouaient uniquement à l'étape Ruff `Format`; PostgreSQL Integration et Browser E2E Chromium réussissaient.
- Cause : appel `structlog.get_logger().error(...)` dans le nouveau test `test_basic_authorization_header_is_fully_redacted` réparti sur plusieurs lignes alors que Ruff le compacte sur une ligne.
- Correction strictement stylistique dans `tests/unit/test_logging.py`, commit `44fa46c1c20dedca064e67e23bb6ee22011384d3`. Assertions et logique de masquage inchangées.
- Relancer et vérifier les quatre jobs sur le HEAD documentaire final avant de clôturer SEC-02.


### SEC-02 — masquage complet des en-têtes HTTP d'authentification (13 décembre 2026)

- Poursuite de la revue après CI #321 verte 4/4 : le masquage spécifique de Basic ne couvrait pas tous les schémas d'authentification HTTP. Un en-tête Digest peut contenir notamment une preuve de réponse et un nonce client ; Proxy-Authorization peut également transporter un jeton NTLM.
- Remplacement du motif Basic spécialisé par un filtre des en-têtes `Authorization` et `Proxy-Authorization` complets, quel que soit le schéma, jusqu'à la fin de la ligne. Le filtre Bearer générique reste présent pour les jetons Bearer rencontrés hors d'un en-tête.
- Tests de non-régression ajoutés pour Digest et Proxy-Authorization/NTLM ; ils vérifient l'absence des valeurs sensibles et la présence du libellé masqué.
- Commits : implémentation `578acfa`, correction de la frontière de ligne `4ebf7c4`, tests `2cff52c`. Validation CI complète requise sur le HEAD documentaire final. SEC-02 reste ouvert.


### SEC-02 — blocs PEM de clés privées dans les messages libres (13 décembre 2026)

- Après la validation CI #325 / run `49112359645` (HEAD `16fd346c76541720d25e9346ec278516dda11a27`, 4/4), la revue du filtre a identifié un dernier cas concret : un message libre contenant un bloc PEM multilignes (`BEGIN/END PRIVATE KEY`, y compris `ENCRYPTED PRIVATE KEY`) n’était pas couvert par les motifs `clé=valeur`.
- Ajout d’un filtrage du bloc PEM complet avant les autres substitutions. Les tests vérifient que les charges utiles de clés privées et chiffrées ne paraissent plus dans l’événement journalisé, tout en conservant le contexte non sensible après le bloc.
- Fichiers touchés : `src/sensoriq/adapters/logging.py` et `tests/unit/test_logging.py`. Aucun changement de format de journal, de corrélation, de niveau, de configuration ou de comportement métier.
- Commits de code/test : `883690d9b1d08d6df09aded022d40130e410982b`, `f410e6ce1697ef8a96703d1a8c1da907c7c9cbca`, `83037d91059ab07fad6f9bbfced80779527e7392`, `226abcf4f2d60bae03a5b3c5ce563e291a59f19f`. La CI complète sur le HEAD documentaire final reste nécessaire avant clôture SEC-02.


### SEC-02 — correction de formatage après CI #331

- La CI #331 / run `49113014090` a échoué uniquement à l’étape `ruff format --check` sur Windows et Ubuntu, au même emplacement : `tests/unit/test_logging.py:244`, nouvelle fonction de test PEM. Les autres étapes précédant le formatage étaient réussies sur les deux plateformes ; les jobs PostgreSQL et Chromium ne signalent pas de problème lié à cette modification.
- Cause exacte : une ligne blanche supplémentaire avant `test_pem_private_key_blocks_are_redacted_from_multiline_messages`. Correction minimale : suppression de cette ligne superflue, sans toucher au code de masquage ni aux assertions.
- Commit de correction : `9584ff0ac9b1479f6a0306d1311d0db357b69908`. La validation complète de la CI sur le HEAD final reste obligatoire.

## 17. SEC-02 validé et revue navigateur de la CSP (13 décembre 2026)

- SEC-02 est validé sur le périmètre de filtrage testé : CI #334 / run `49119355614`, HEAD `ae60436a2e84f91a50e69c24455aed90181015a3`, 4/4 jobs réussis (Windows, Ubuntu, PostgreSQL Integration, Browser E2E Chromium). Les tests couvrent les secrets structurés imbriqués, les formes clé=valeur, Bearer, les en-têtes Authorization/Proxy-Authorization (Basic, Digest, NTLM) et les blocs PEM privés/encryptés.
- Revue statique de `src/sensoriq/api/app.py`, `web/index.html`, `web/src/main.tsx`, `web/src/App.tsx`, `web/src/App.css`, `web/src/index.css` et `web/vite.config.ts) : la CSP est same-origin, sans CDN ; les ressources JS/CSS et favicon sont locales. Le frontend examiné n'utilise pas de scripts ni de styles inline, ni de police distante. Aucun conflit évident avec `script-src 'self'` et `style-src 'self'` n'a été trouvé.
- Limite détectée dans la preuve existante : le test API vérifiait les directives CSP, mais aucun test navigateur n'écoutait les événements `securitypolicyviolation`. Un test Chromium dédié est ajouté dans `web/e2e/session.spec.ts` : il vérifie l'en-tête CSP de la réponse, le chargement de la SPA, les interactions de thème et de langue, puis l'absence d'événement de violation.
- Commits du test : `e54f8e9a287031c8e8dfdc23f1d1cfd740a431b5` (ajout initial) et `3a6d51b1a135f6ad5c23e7d76228d321ed2b80c8` (libellé accessible FR corrigé). La CI du HEAD courant après ce test et les mises à jour documentaires reste à vérifier ; aucun résultat n'est présumé.
- Ce test complète la preuve automatisée de compatibilité CSP, sans constituer un audit complet de sécurité navigateur. WEB-02 conserve la vérification manuelle clavier/lecteur d'écran. PR #3 reste ouverte, en brouillon et non fusionnée ; `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.

## 18. TEST-01 — analyse de couverture Python (13 décembre 2026)

- Mesure de référence extraite du job `check (ubuntu-latest)` de CI #338 / run `49120069416`, commit testé par le workflow PR : merge ref `1c1b1e70f649d2c991ffef3df3f37f244ebefc71`, intégrant le HEAD de branche `cf6dba7ba6be2863ada3cc8dc5c34bac8ca9f006`.
- Commande exécutée : `uv run pytest --cov=sensoriq --cov-branch --cov-report=term-missing`. Résultat : **104 passed, 4 skipped**, 1 023 instructions, 190 branches, 27 instructions manquantes, 16 branches partielles ; couverture globale affichée **96 %**. Les quatre tests ignorés dans ce job nécessitent `SENSORIQ_TEST_POSTGRES_URL` et sont couverts séparément par le job PostgreSQL.
- Couverture par module notable : `api/dependencies.py`, `api/problems.py`, `api/session_manager.py`, `adapters/db_types.py`, `adapters/settings_loader.py` et les modules de domaine mesurés à 100 % ; `api/app.py` 95 %, `api/workspaces.py` 94 %, `adapters/logging.py` 94 %, `cli/main.py` 91 %. `__main__.py` est à 0 %, mais ne contient que l'import de `main` et le `SystemExit(main())` : faible valeur de risque, à ne pas optimiser isolément.
- Les zones CLI non couvertes concernent principalement les branches d'échec de chargement de configuration, d'initialisation du propriétaire local, de démarrage du serveur et la fermeture du store après échec. Elles sont plus importantes que le simple pourcentage global, car elles touchent au cycle de vie de la base et à la disponibilité du service.
- Ajout de trois tests ciblés dans `tests/unit/test_cli.py` : erreur de chargement des paramètres avec code stable ; fermeture du store si l'initialisation du propriétaire local échoue ; fermeture du store si le serveur renvoie une erreur de démarrage. Ils vérifient aussi que le diagnostic SQL interne n'est pas renvoyé au client CLI.
- Aucun seuil arbitraire de couverture n'est fixé : le 96 % est une mesure de départ, pas un objectif de conformité. La couverture doit être interprétée avec les branches, les scénarios critiques et la nature des lignes manquantes.
- La CI ne publie pour le moment que le rapport texte `term-missing` dans les logs ; aucun artefact XML/HTML durable n'est configuré. Ce point est une amélioration de visibilité facultative, distincte de la qualité des tests.
- Les trois tests CLI ajoutés et la présente mise à jour sont en attente de validation CI sur le HEAD résultant. TEST-01 ne sera clôturé qu'après vérification du nouveau rapport et des quatre jobs ; aucun résultat post-correction n'est présumé.

### Validation finale TEST-01 — 13 décembre 2026

- Après ajout des trois tests CLI et correction de format Ruff, CI #343 / run `49121406274` est **verte 4/4** sur le HEAD `af4fdd01607020309a564b3add8f0ff5712662b9` : Windows, Ubuntu, PostgreSQL et Chromium.
- Nouveau rapport Ubuntu : **107 passed, 4 skipped**, 1 023 instructions, 190 branches, 18 instructions manquantes, 14 branches partielles ; couverture globale affichée **97 %**. Le module CLI passe de 91 % à **97 %**.
- Les tests ajoutés couvrent les erreurs de chargement de configuration, l'échec d'initialisation du propriétaire local et l'échec de démarrage serveur ; les deux derniers vérifient la fermeture du store et la réponse CLI stable.
- TEST-01 est clôturé pour la mesure et l'analyse initiales. Restent à évaluer par priorité, sans courir après un chiffre : le chemin d'échec de migration `cli/main.py:214-221`, les chemins de rejet ASGI atypiques dans `api/app.py`, et certaines branches défensives des adaptateurs.

## 19. CLI — échec de migration au démarrage (13 décembre 2026)

- Après la clôture de la mesure TEST-01, la revue des instructions manquantes a confirmé que le bloc `cli/main.py:214-221` traitant `OSError`, `CommandError` et `SQLAlchemyError` pendant la préparation de la base n'était pas couvert.
- Ajout de `test_serve_reports_migration_failure_without_creating_metadata_store` : simule une erreur Alembic `CommandError`, vérifie le code de sortie 2, le code d'erreur stable `server.startup_failed`, l'exposition limitée au type d'erreur et l'absence de création du store après l'échec de migration.
- Aucun changement applicatif : le test verrouille le comportement existant. Commit : `f31573475fceb8b0f150d332c7b0ae40e7863f6a`.
- Référence précédente : CI #345 / run `49121695763` verte 4/4 sur le HEAD documentaire `2b70d19e731200e848f3a147ebe9dc5b086e4ad5`.
- CI #349 / run `49122131469` est **verte 4/4** sur le HEAD `6d5136c9f8f9113cd5faf9b0d20810c6c5808dfe` (Windows, Ubuntu, PostgreSQL, Chromium). Le rapport Ubuntu affiche **108 passed, 4 skipped**, 1 023 instructions, 190 branches, 15 instructions manquantes, 14 branches partielles et **98 %** de couverture globale ; `cli/main.py` passe à **98 %**. Le chemin d'échec Alembic est désormais couvert. Les quatre tests ignorés dans le job Ubuntu nécessitent la base PostgreSQL et sont exécutés dans le job PostgreSQL dédié.

### Revue API — cohérence de l'identifiant de corrélation (13 décembre 2026)

- L'examen de `RequestCorrelationMiddleware` a montré qu'un en-tête `X-Correlation-ID` déjà émis par une réponse aval était conservé, alors que le middleware avait généré et lié un autre identifiant au contexte de requête. La réponse et les journaux pouvaient donc référencer des identifiants différents.
- Correction : le middleware retire toute occurrence préexistante de cet en-tête, puis ajoute l'identifiant unique qu'il a lié au contexte. Les autres en-têtes sont conservés.
- Trois tests unitaires couvrent la réponse aval avec des identifiants conflictuels/dupliqués et le passage transparent des scopes WebSocket dans les deux middlewares ASGI. Aucun changement au contrat HTTP public, à l'authentification ou aux routes.
- Commits : correctif `d560eb8`, tests `26a0f24`. Vérifier la CI complète avant clôture. Les cas de Content-Length malformé/dupliqué et les branches de bundle web indisponible restent à examiner ; aucune conclusion de couverture n'est tirée avant le rapport CI.

### Résolution CI #355 — formatage des tests ASGI (13 décembre 2026)

- La CI #355 a échoué uniquement sur l'étape `Format` des jobs Windows et Ubuntu. Les journaux désignent la même ligne trop longue dans `tests/unit/test_api_middleware.py` (autour de la ligne 77) ; aucun échec fonctionnel n'a été signalé dans ces deux jobs.
- Chromium E2E et PostgreSQL integration ont réussi sur le même commit.
- Correction minimale : application du formatage Ruff attendu à l'expression `next(...)` dans le test. Aucun changement de logique ni de comportement applicatif.
- Commit de formatage : `50ff666`. La CI du nouveau HEAD doit confirmer la correction avant validation.


### API-04 — validation de Content-Length dans le middleware ASGI (13 décembre 2026)

- Revue de `RequestBodyLimitMiddleware` : le code ne lisait que la première occurrence de `Content-Length` et convertissait une valeur malformée en zéro. Le comptage du corps réellement lu limitait encore la taille, mais l'en-tête ambigu ou invalide n'était pas rejeté explicitement.
- Correction ciblée dans `src/sensoriq/api/app.py` : validation de tous les éléments d'en-tête, y compris les valeurs combinées par virgule ; rejet HTTP 400 RFC 9457 pour les valeurs non décimales ou contradictoires ; acceptation de doublons identiques après normalisation ; rejet HTTP 413 anticipé des longueurs supérieures à la limite. La comparaison décimale évite de convertir des valeurs arbitrairement longues en entier.
- Tests ajoutés dans `tests/unit/test_api_middleware.py` : valeur malformée, doublons contradictoires, doublons identiques, valeur combinée identique et longueur numérique de 5 000 chiffres. Vérification que les cas rejetés ne lisent pas le corps et n'appellent pas l'application aval.
- Commits code/test : `b074257` et `e4d2e7c`. **Validation CI du HEAD documentaire final requise avant clôture.**
- Périmètre inchangé : route POST de création d'espace uniquement, plafond de 256 Kio, comptage du corps réellement reçu maintenu. PR #3 reste ouverte/en brouillon/non fusionnée ; `main` reste inchangée.


### Reprise CI #362 — formatage API-04 (13 décembre 2026)

- CI #362 / run `49134783600` sur le HEAD `c5cad05343e0ce7c5b317d89e92c6fe51fb5f7f0` : Ubuntu échoue à l'étape Ruff `Format`, sur deux expressions dans `src/sensoriq/api/app.py` et `tests/unit/test_api_middleware.py`. PostgreSQL Integration réussit ; les autres jobs n'avaient pas encore terminé au moment du diagnostic.
- Correction de formatage uniquement : commits `a41ec26` (application) et `9ef8c74` (tests). Aucun changement de comportement.
- La validation API-04 reste ouverte jusqu'à la CI verte sur le HEAD documentaire final.


### API-05 — disponibilité de l'API sans bundle web complet (13 décembre 2026)

- Revue de `create_app()` : le frontend est facultatif au démarrage. Le montage des ressources statiques et la route `/` ne sont créés que si `index.html` et `assets/` existent ensemble ; les routes API et `/health` sont enregistrées indépendamment.
- Ajout d'un test d'intégration paramétré pour trois états dégradés : répertoire web absent, `index.html` absent, ou répertoire `assets/` absent. Dans chaque cas, l'application démarre, `/health` et `/openapi.json` répondent, tandis que `/` et les ressources statiques répondent 404.
- Aucun changement du comportement applicatif n'a été nécessaire : le code existant respecte déjà cette séparation. La correction porte sur la couverture de test uniquement.
- CI #364 / run `49134939531` est verte 4/4 sur le HEAD précédent `51dcd3602b1ad5696a40cbd9ed2497d3968400d2`; elle valide API-04. Le nouveau test API-05 doit être validé par la CI du HEAD documentaire final avant clôture.


### PKG-01 — contenu de la distribution source (13 décembre 2026)

- La CI construit les distributions wheel et sdist avec `uv build`, mais le smoke test `scripts/package_smoke.py` n'installait et ne contrôlait que la wheel. La présence des ressources web dans la distribution source n'était donc pas vérifiée explicitement.
- Extension du smoke test : il exige exactement une archive source `.tar.gz` et vérifie qu'elle contient `pyproject.toml`, la migration initiale, `src/sensoriq/_web/index.html`, ainsi que des bundles JavaScript et CSS sous `_web/assets/`.
- Le test de wheel existant (installation isolée, CLI, migration, routes API et ressources web) reste inchangé. Aucun code applicatif ni format de distribution n'est modifié.
- PKG-01 reste provisoire jusqu'à la réussite de la CI sur le HEAD documentaire final, notamment sur Windows et Ubuntu où le smoke test s'exécute.


### Reprise CI #369 — formatage du smoke test de distribution (13 décembre 2026)

- CI #369 / run `49136333607` sur le HEAD `e1b60ae8d68ab9853272926169724462d8651eb8` : Windows et Ubuntu échouent uniquement à l'étape Ruff `Format`, sur `scripts/package_smoke.py`. Les logs indiquent trois différences de formatage : guillemets d'une chaîne f, compréhension d'ensemble et compréhension de liste.
- Les étapes précédentes de construction/installation et le smoke test de package ont réussi dans les deux environnements. PostgreSQL Integration et Browser E2E Chromium ont également réussi.
- Correction minimale appliquée au seul formatage du script, sans changement de logique : commit `e4f972af16b4627bd3258fddfc947fc329bc423a`.
- PKG-01 reste provisoire jusqu'à la CI verte sur le nouveau HEAD.


### Reprise CI #372 — longueur de lignes Ruff dans le smoke test (13 décembre 2026)

- CI #372 / run `49136756684` sur le HEAD documentaire `4d3f9faa9e4af5fe64d7b539cd557d55dfd73a6c` : Windows et Ubuntu échouent à l'étape `Analyse statique`, sous-étape `ruff check`.
- Les deux journaux rapportent exactement deux erreurs E501 dans `scripts/package_smoke.py` : ligne 36 (101 caractères) et ligne 135 (109 caractères), au-delà de la limite de 100. Le formatage `ruff format --check` passe désormais (84 fichiers), et le smoke test de distribution réussit dans les deux environnements.
- Correction minimale : découpage des deux chaînes sur plusieurs lignes, sans changement de contenu ni de logique. Commit `5a6f039d75fd0ed0d3d71a19d6efaa07319e8a59`.
- PostgreSQL Integration et Browser E2E Chromium réussissent sur #372. PKG-01 reste provisoire jusqu'à CI complète verte sur le nouveau HEAD.

### Clôture PKG-01 — installation de la distribution source (13 décembre 2026)

- Le smoke test valide maintenant les deux formats : installation de la wheel dans un environnement virtuel temporaire, vérification du CLI, des ressources web et de la migration Alembic ; puis désinstallation de la wheel, installation de l'archive source avec `pip install --no-deps` et répétition des mêmes vérifications.
- Le contrôle de contenu de l'archive source exige `pyproject.toml`, la migration initiale, `_web/index.html` et les bundles JavaScript/CSS.
- L'installation depuis la sdist utilise l'environnement de build isolé par défaut de pip ; `--no-deps` évite de retélécharger les dépendances d'exécution déjà installées depuis la wheel dans le venv de test.
- CI #376 / run `49137905894`, HEAD `ca09fc276d6dbff0fcd3d109f806c625d740a7c5` : **4/4 réussis** (Windows, Ubuntu, PostgreSQL Integration, Browser E2E Chromium).
- **PKG-01 clôturé** pour les contrôles automatisés décrits ci-dessus. Cela ne constitue pas une preuve de publication sur PyPI ni de compatibilité avec toutes les versions de Python.

### DOC-05 / DOC-07 — consolidation de la spécification T-008 (13 décembre 2026)

- Comparaison effectuée entre la fiche de la PR #1 (`spike/t-008-s2-execution-queue`, 231 lignes) et la branche de préparation `docs/t-008-s2-spike-spec` (200 lignes).
- La fiche portée par la PR #1 est retenue comme référence canonique : elle ajoute les répétitions et volumes de charge, la définition mesurable des tâches lourdes, les ressources minimales et les mécanismes précis de confinement mémoire Windows/Linux. La version de préparation est antérieure et ne doit pas être maintenue comme une deuxième spécification concurrente.
- Incohérence DOC-07 corrigée dans la fiche de la PR #1, commit `b3de79d44c003d3a294366f9db6edd2d69a487b7` : le tableau §2 parle désormais de **budget mémoire global applicatif** (60 % de la mémoire disponible), cohérent avec le protocole §4.3. La limite OS par worker reste un mécanisme distinct (§3.5 et §4.4).
- La PR #1 reste ouverte/en brouillon/non fusionnée. Le commit documentaire T-008 n'a pas de run CI associé dans les résultats GitHub consultés ; ne pas lui attribuer la validation CI #376, qui porte exclusivement sur le HEAD de la PR #3.
- DOC-05 est résolu par le choix de la référence canonique ; DOC-07 est corrigé dans le texte, sous réserve de validation/relecture du protocole avant le spike. Aucun prototype de production n'est autorisé par cette fiche.


## 20. PR #14 — lot de corrections A3 / TEST-01 (22 décembre 2026)

### Registre de correction — état avant / après

- **Branche / rôle :** `integration/pr2-pr3-stabilization`, branche temporaire d'intégration PR #2 + PR #3.
- **PR :** #14, base `main` ; SHA de base `339f0598287432ad65ba05babea389a684a764b3`.
- **SHA audité avant correction :** `8d143a0a9252c96c2bb031ac338d1068f3ad63b3`.
- **SHA après correction :** `bcd6e5fe14b312895f057db8cb3dd8d7b95c9686`.
- **Commits propres à ce lot :** `69fa10392b6bd22ad09ae5e55db1a1866b2f83f5` et `bcd6e5fe14b312895f057db8cb3dd8d7b95c9686`. Aucun commit commun ou cherry-pick d'une autre branche dans ce lot.
- **Fichiers modifiés :** `pyproject.toml`, `src/sensoriq/application/metadata_store.py`, `src/sensoriq/adapters/metadata_store.py`, `src/sensoriq/api/dependencies.py`, `src/sensoriq/api/workspaces.py`, `src/sensoriq/application/workspaces.py`, `tests/integration/test_api.py`, `tests/integration/test_metadata_store.py`, `tests/security/test_api_identity.py`.

### Findings confirmés avant correction

- **A3-112 — P2, confirmé :** `get_current_owner_id()` validait la session locale et l'UUID du propriétaire, mais ne consultait pas l'état persistant de `app_user`. Les états `disabled` et `locked` n'empêchaient donc pas l'accès API avec une session déjà émise.
- **A3-101 — P2, confirmé :** la route, le cas d'usage et le port de stockage autorisaient `limit=None`. Sans paramètre, l'adaptateur SQL omettait `LIMIT` et pouvait renvoyer toute la liste.
- **TEST-01 — P2, confirmé comme absence de garde CI :** la couverture était mesurée mais aucun seuil minimal n'était imposé. La mesure de référence immédiatement avant ce lot était de 98 % sur le run `51151898204` (115 tests réussis, 4 ignorés dans le job Ubuntu).

### Corrections appliquées

- **A3-112 :** ajout de `MetadataStore.get_user_by_id()` et de son implémentation SQLAlchemy. Après authentification de la session, l'API exige un propriétaire présent et à l'état `active`. Un propriétaire absent, désactivé ou verrouillé reçoit une réponse 403 `auth.identity_inactive` ; la session concernée est révoquée immédiatement. La réponse 403 est déclarée dans OpenAPI.
- **A3-101 :** taille de page par défaut centralisée à 50 dans le port, l'adaptateur et le cas d'usage. La route accepte explicitement de 1 à 100 éléments et conserve le paramètre `offset`. Le stockage applique désormais toujours `LIMIT`.
- **TEST-01 :** ajout de `--cov-fail-under=95` aux options pytest. Le seuil conserve une marge par rapport aux 98 % observés avant correction ; il ne remplace pas l'analyse des branches et des scénarios critiques.
- **Dépendances :** aucune nouvelle dépendance externe ; `pytest-cov` était déjà présent dans le groupe de développement verrouillé.

### Tests et preuves CI

- Tests ajoutés/étendus : recherche utilisateur par UUID et utilisateur absent ; refus des propriétaires `disabled` et `locked` ; révocation de la session après refus ; pagination par défaut limitée à 50 sur un jeu de 51 espaces ; requête explicite à 100 éléments.
- **CI run `51155507440`**, SHA `bcd6e5fe14b312895f057db8cb3dd8d7b95c9686` : **completed / success, 4/4 jobs** — Windows, Ubuntu, Browser E2E Chromium, PostgreSQL Integration.
- Ubuntu et Windows : **118 passed, 4 skipped**, couverture **97,98 %** ; le seuil de 95 % est effectivement appliqué et atteint. Les quatre tests ignorés dans ces jobs dépendent de l'URL PostgreSQL et sont exécutés dans le job PostgreSQL dédié.
- Lien CI : https://github.com/Izahba80/SENSORIQ/actions/runs/51155507440.

### Anomalies, conflits et statut

- **A3-112, A3-101 et TEST-01 : corrigés et validés par CI** sur le SHA post-correction indiqué.
- Aucun doublon détecté dans ce lot ; aucun conflit de fusion signalé. La PR #14 est fusionnable, mais reste en brouillon et non fusionnée.
- `main` est inchangée. Ce lot ne clôt pas les autres findings A3-119/120, A3-121/122, A3-125, A3-126 et A3-127, ni les risques T-008 déjà enregistrés.
- **État de production :** cette validation CI ne vaut pas acceptation de production de T-008 et ne remplace pas les validations runtime systemd.


## 21. PR #14 — lot Web / session / contrat OpenAPI (22 décembre 2026)

### Registre de correction — état avant / après

- **Branche / rôle :** `integration/pr2-pr3-stabilization`, intégration des PR #2 et #3.
- **PR :** #14, base `main` ; SHA de base `339f0598287432ad65ba05babea389a684a764b3`.
- **SHA de baseline avant ce lot :** `e986c3207cff0f11cd1a3189880ff1347ba745ec`.
- **SHA post-correction validé par CI :** `878835638efca0f8269796ad254d41600f300e2e`.
- **Commits propres au lot :**
  - `6d8c1eb7918c1f0da05a9e44495977579eac9e3d` — gestion des erreurs/session, validation HTTP 204, tests E2E et garde de dérive OpenAPI.
  - `e06602b9937b25cde2f787c525c0945135f61e96`, `4f1204422b7d0a7ec2e20e587451b15461d77018`, `84440f37b24046b1d97083d09bcb9cbfd1950814`, `a52364bb097eca37ca292dc6e5898b78f92a2abc`, `639bc2e26396885e1366f06451b43326f314c5b9`, `08f79a64eb94ac692fd58c32d7f7dcdb2608de29`, `878835638efca0f8269796ad254d41600f300e2e` — synchronisations successives du schéma généré, chacune motivée par le diff exact relevé dans CI. Seul le dernier blob `schema.d.ts` constitue l'état final ; les variantes intermédiaires ont été remplacées.
- **Fichiers modifiés :** `web/src/api/client.ts`, `web/src/App.tsx`, `web/src/i18n.ts`, `web/src/api/bootstrap.ts`, `web/src/api/bootstrap-core.mjs`, `web/src/api/bootstrap-core.d.mts`, `web/src/api/bootstrap-core.test.mjs`, `web/package.json`, `web/e2e/session.spec.ts`, `web/src/api/schema.d.ts`.

### Findings confirmés avant correction

- **A3-119 — P2 :** les codes d'erreur API connus étaient trop largement ramenés au message générique de chargement ; la correspondance code-problème / message localisé n'était pas centralisée.
- **A3-120 — P2 :** `auth.identity_invalid` ne déclenchait pas l'invalidation de session côté client et ne disposait pas d'un message métier distinct. Le code `auth.identity_inactive` introduit dans le lot précédent devait également fermer proprement la session côté navigateur.
- **A3-121 — P2 :** l'échange du jeton de lancement vérifiait l'absence d'erreur, mais pas le statut HTTP exact `204` attendu par le contrat.
- **A3-122 — P2 :** la fermeture de session devait être terminale et explicite après invalidation ; aucune tentative automatique de reconnexion ne doit créer une boucle avec un jeton à usage unique déjà consommé.
- **A3-125 — P2 :** le build régénérait `web/src/api/schema.d.ts` sans vérifier que le fichier suivi par Git était synchronisé avec l'OpenAPI du backend.

### Corrections appliquées

- **A3-119 :** ajout d'une table de correspondance des codes API vers les clés i18n, avec repli générique pour les codes inconnus. Ajout des messages français/anglais pour indisponibilité du stockage et erreurs d'identité.
- **A3-120 :** `client.ts` invalide la session pour `401 auth.required`, `401 auth.identity_invalid` et `403 auth.identity_inactive`. Un événement dédié transmet le code à l'interface après invalidation afin de préserver le message spécifique malgré l'annulation de la requête. Les erreurs d'identité ont un titre et un message distincts.
- **A3-121 :** ajout de `assertLaunchTokenExchangeResponse()` ; tout statut autre que 204 provoque `auth.launch_invalid`. Tests unitaires des statuts 200, 201, 202, 400, 401 et 500.
- **A3-122 :** l'invalidation ferme l'état React, efface les données protégées, n'affiche ni bouton de reconnexion ni bouton de déconnexion et n'émet pas de nouvelle requête. Le message demande de fermer puis relancer SensorIQ pour obtenir un nouveau jeton ; aucune relance automatique du processus local n'est simulée depuis le navigateur.
- **A3-125 :** ajout de `api:check` (`api:generate` puis `git diff --exit-code -- src/api/schema.d.ts`) et intégration dans `npm run build`. Le schéma versionné a été régénéré/synchronisé avec les routes DELETE de session, paramètres de pagination, réponses 403/413/503 et validation 422 de la pagination.

### Tests et preuves CI

- Tests unitaires : statut HTTP 204 strict et refus des statuts alternatifs.
- E2E Chromium : **12 tests réussis** ; cas `auth.identity_invalid` (401) et `auth.identity_inactive` (403) vérifient le message précis, la fermeture de session et l'absence de boucle de retry.
- Ubuntu et Windows : **118 passed, 4 skipped**, couverture **97,98 %** ; seuil `--cov-fail-under=95` respecté.
- Browser E2E Chromium : réussi ; PostgreSQL Integration : réussi.
- **CI run `51158645097`**, SHA `878835638efca0f8269796ad254d41600f300e2e` : **completed / success, 4/4 jobs** (Windows, Ubuntu, Browser E2E Chromium, PostgreSQL Integration).
- Le contrôle `api:check` a été exécuté dans le build final et a passé sans diff.
- Lien CI : https://github.com/Izahba80/SENSORIQ/actions/runs/51158645097.

### Anomalies, conflits et statut

- **A3-119, A3-120, A3-121, A3-122 et A3-125 : corrigés et validés par CI** sur le SHA post-correction indiqué.
- Les premiers essais du garde `api:check` ont échoué parce que le schéma généré contenait des réponses 422 et des descriptions de réponses qui n'étaient pas encore synchronisées. Ces différences ont été corrigées ; le run final valide l'égalité du schéma.
- Aucun conflit de fusion signalé. PR #14 fusionnable, toujours en brouillon et non fusionnée ; `main` inchangée.
- **Findings restant ouverts :** A3-126 (bibliothèque d'icônes), A3-127 (persistance thème/langue), ainsi que les autres findings déjà consignés dans le registre.
- Ce lot ne change pas l'état d'acceptation de production de T-008.


## 22. PR #14 — icônes Lucide et persistance des préférences (22 décembre 2026)

### Registre de correction — état avant / après

- **Branche / rôle :** `integration/pr2-pr3-stabilization`, intégration des PR #2 et #3.
- **PR :** #14, base `main` ; SHA de base `339f0598287432ad65ba05babea389a684a764b3`.
- **SHA de baseline avant ce lot :** `83ef58df6aaaa58b2a5c191928c3fb97df98a9b4`.
- **SHA post-correction validé par CI :** `296052463469663b70288b5399e6e97e4c222bcc`.
- **Commits propres au lot :** `e5667a69e13ec6d6a247e88c70165c169d975614` (icônes, préférences et tests) ; `3d29402c8b60d68e0d4b8d64160e0f256e7e9fb0` (dépendance runtime Lucide déclarée) ; `059e5bf001478c5a49ee75caa8924638c4b626ff` (première correction du sélecteur de langue E2E) ; `296052463469663b70288b5399e6e97e4c222bcc` (sélecteur localisé final).
- **Fichiers modifiés :** `web/src/App.tsx`, `web/src/App.css`, `web/src/i18n.ts`, `web/src/api/session-notice.mjs`, `web/src/preferences.mjs`, `web/src/preferences.d.mts`, `web/src/preferences.test.mjs`, `web/package.json`, `web/package-lock.json`, `web/e2e/session.spec.ts`.

### Findings confirmés avant correction

- **A3-126 — P2 :** les icônes fonctionnelles de navigation, de thème, de déconnexion, d'espaces de travail et de notification étaient dessinées à la main en SVG ; aucune bibliothèque d'icônes n'était déclarée.
- **A3-127 — P2 :** le thème suivait uniquement la préférence système et la langue le navigateur ; les choix effectués dans l'interface n'étaient pas persistés entre deux chargements.

### Corrections appliquées

- **A3-126 :** ajout de `lucide-react@1.77.0` comme dépendance runtime, verrouillée dans `package-lock.json`. Les icônes fonctionnelles utilisent désormais Lucide : `LayoutGrid`, `LogOut`, `Moon`, `Sun`, `FolderOpen` et `AlertCircle`. Le SVG de marque reste un élément d'identité visuelle, pas une icône d'interface générique.
- **A3-127 :** ajout d'un module de préférences isolé et testable. Les valeurs sont stockées dans `localStorage` sous `sensoriq.theme` et `sensoriq.language`. Le système et la langue du navigateur ne servent que de valeurs initiales en l'absence de préférence enregistrée. Les erreurs d'accès au stockage sont interceptées et ne bloquent pas l'application.
- Les tests unitaires couvrent les valeurs enregistrées, les valeurs invalides, les replis système/navigateur et les erreurs de stockage.
- Le test E2E vérifie le changement vers anglais et thème sombre, le rechargement de la page, puis la conservation de `lang`, `data-theme` et des deux clés de stockage.

### Tests et preuves CI

- Tests de préférences : exécutés dans le job d'interface Ubuntu et Windows.
- E2E Chromium : **13 tests réussis**, dont `theme and language preferences persist across a page reload`.
- Ubuntu et Windows : **118 passed, 4 skipped**, couverture **97,98 %** ; seuil `--cov-fail-under=95` respecté.
- `npm audit` : **0 vulnérabilité** sur les deux plateformes.
- PostgreSQL Integration : réussi.
- **CI run `51161254909`**, SHA `296052463469663b70288b5399e6e97e4c222bcc` : **completed / success, 4/4 jobs** (Windows, Ubuntu, Browser E2E Chromium, PostgreSQL Integration).
- Lien CI : https://github.com/Izahba80/SENSORIQ/actions/runs/51161254909.

### Anomalies, conflits et statut

- **A3-126 et A3-127 : corrigés et validés par CI** sur le SHA post-correction indiqué.
- Le premier run E2E de ce lot a révélé un sélecteur de langue utilisant le libellé anglais alors que l'interface initiale était en français ; le test a été corrigé pour cliquer sur `Anglais`, puis vérifier le libellé anglais après changement. Le run final passe.
- Aucun conflit de fusion signalé. PR #14 fusionnable, toujours en brouillon et non fusionnée ; `main` inchangée.
- Les findings A3-112, A3-101, TEST-01, A3-119, A3-120, A3-121, A3-122 et A3-125 sont également corrigés et consignés dans les sections précédentes.
- Ce lot ne clôt pas les risques T-008 d'intégration systemd/runtime ni les autres findings du registre global.


## 23. PR #14 — redaction des URL de connexion et des exceptions (A3-83, 22 décembre 2026)

### Registre de correction — état avant / après

- **Branche / rôle :** `integration/pr2-pr3-stabilization`, intégration des PR #2 et #3.
- **PR :** #14, base `main` ; SHA de base `339f0598287432ad65ba05babea389a684a764b3`.
- **SHA de l'audit initial du finding :** `781f36fd60439920b5c4e93876a53454e7e11a6c`.
- **SHA de baseline de cette branche avant correction :** `38817cfffe7cc7037e25817649bd29c9176ed8f3`.
- **SHA post-correction validé par CI :** `165c1a5bf77624febd1a7aa4a778ec86334faecb`.
- **Commits du lot :** `bde1009dc66938fe11d5b0a32262e3b928cecf6d` (correction fonctionnelle et test) ; `f4b5026140313f45fb421789cd1ef528597fbe0f`, `99648ac54117bf01b33b09b6e502afb4c1624643`, `165c1a5bf77624febd1a7aa4a778ec86334faecb` (ajustements de formatage Ruff révélés par CI).
- **Fichiers modifiés :** `src/sensoriq/adapters/logging.py`, `tests/unit/test_logging.py`.

### Finding confirmé avant correction

- **A3-83 — P2 :** la redaction récursive masquait les valeurs dont le nom de champ était sensible et couvrait déjà certains secrets en texte libre (Bearer, en-têtes, tokens inline et blocs PEM). Elle ne masquait toutefois pas les identifiants dans l'userinfo d'une URL de connexion, les champs `connection_string` / `database_url`, ni le texte d'un objet exception passé comme valeur.

### Correction appliquée

- Ajout de `connection_string` et `database_url` à la liste des champs sensibles : leurs valeurs sont entièrement masquées.
- Ajout de `URL_USERINFO_PATTERN` : l'userinfo d'une URL de type `postgresql://user:password@host/db` est remplacé par `***`, y compris dans les messages texte libres.
- Les objets `BaseException` sont convertis en texte puis soumis au même pipeline de redaction ; les secrets inline du message d'exception sont donc masqués.
- Les parcours existants des mappings, listes et tuples sont conservés.

### Tests et preuves CI

- Nouveau test unitaire : URL PostgreSQL dans le message, champs `connection_string` / `database_url` et message d'exception contenant un token.
- Ubuntu et Windows : **119 passed, 4 skipped**, couverture **97,99 %** ; seuil de couverture de 95 % respecté.
- Browser E2E Chromium : réussi ; PostgreSQL Integration : réussi.
- `npm audit` : 0 vulnérabilité.
- **CI run `51163636440`**, SHA `165c1a5bf77624febd1a7aa4a778ec86334faecb` : **completed / success, 4/4 jobs**.
- Lien CI : https://github.com/Izahba80/SENSORIQ/actions/runs/51163636440.

### Anomalies, conflits et statut

- **A3-83 : corrigé et validé par CI.**
- Les runs intermédiaires `51162557375` et `51162945242` ont signalé uniquement le formatage Ruff du nouveau test ; les lignes concernées ont été corrigées. Le run final `51163636440` est vert.
- Aucun conflit de fusion signalé. PR #14 fusionnable, toujours en brouillon et non fusionnée ; `main` inchangée.
- **A3-132 — P2 reste ouvert :** aucune modification de migration n'a été faite dans ce lot. Le chemin exact des protections SQLite A2 à comparer au code A3 doit être identifié dans les branches A2/PR11 avant toute modification, afin de ne pas introduire une migration destructive ou une hypothèse non vérifiée.


## 24. T-008 / A3-132 — clôture du finding sur PR #12 (22 décembre 2026)

A3-132 concernait la disparition, dans le chemin A3 du prototype T-008 S2, du contrôle strict du schéma SQLite `resource_governor_config` présent dans A2.

- **État avant correction :** branche `fix/t008-adr007-controlled-integration`, SHA `41db70b9eb4bc1d75714c24c050fba02f1a0a83c`.
- **État code validé :** SHA `3193f568cb750d85360df0e68ec47c989fec3b93`, PR #12 (base `spike/t-008-s2-v2-review`).
- **Correctif :** `SQLiteResourceGovernor._validate_configuration_schema()` est appelé dans la transaction d'initialisation avant l'utilisation de la configuration. Il vérifie le contrat exact des colonnes, contraintes, PK/index, triggers, FK, options SQLite, valeurs par défaut/colonnes générées et collations ; tout schéma non canonique est refusé et la transaction est annulée.
- **Tests :** six fonctions / sept cas dans `benchmarks/s2_executions/tests/test_resource_governor_config_schema.py`, couvrant PK/CHECK absents, trigger, DEFAULT, CHECK supplémentaire, FK et collation non standard, avec vérification de conservation de la base.
- **Fichiers code/tests :** `benchmarks/s2_executions/resource_governor.py`, `benchmarks/s2_executions/tests/test_resource_governor_config_schema.py` ; formatage Ruff aussi appliqué à `benchmarks/s2_executions/tests/test_resource_governor_migration_schema.py`.
- **CI code :** run `51167313123`, **completed / success, 4/4 jobs** (Windows, Ubuntu, PostgreSQL integration, T-008 Linux parent-death diagnostic). Ubuntu : 363 pass / 4 skip ; Windows : 335 pass / 32 skip ; PostgreSQL : 11 pass / 1 skip / 3 deselected. Les sept cas A3-132 passent sur Windows et Ubuntu.
- **CI documentation de PR #12 :** run `51167999063`, sur le HEAD documentaire `c92a6ea9021520fc15a771828891d4800bee4c94`, **success 4/4**.
- **Statut du finding :** A3-132 est **corrigé et validé sur PR #12**. Cela ne signifie pas que PR #12 est fusionnée ni que T-008 est accepté en production : C1-C, C9/C10 et l'intégration systemd dans le vrai `Supervisor.spawn()` restent des gates distinctes.
- PR #14 reste brouillon et non fusionnée ; `main` inchangée.
- CI code : https://github.com/Izahba80/SENSORIQ/actions/runs/51167313123. CI documentaire : https://github.com/Izahba80/SENSORIQ/actions/runs/51167999063.


## 25. T-008 / PR #12 — timeout systemd, code de sortie et verrou SQLite (22 décembre 2026)

Ce lot a été développé **sur la branche T-008 distincte** `fix/t008-adr007-controlled-integration`, et non dans la branche d'intégration PR #14. Cette entrée centralise son statut sans déplacer ni fusionner le code.

### Registre avant / après

- **Branche / PR :** `fix/t008-adr007-controlled-integration`, PR #12 vers `spike/t-008-s2-v2-review`, draft/non fusionnée.
- **SHA baseline :** `f86da12ce899086eae54648fc0c4e79018f2f630`.
- **SHA code final validé :** `4e8aa92dd02269bca97af94fb30af8a957fd22c3`.
- **14 commits propres au lot :** `aeb0b505531087f74d632b0732609e7367b9eee7`, `a186ac8694f0e2d78c9b9aa3d200cc077fea6fb8`, `7ea3a9c02359455b2d956c4f6e9fb9416eb73cbd`, `d969ba7fc0904e1fc41c8f4d3a02f2d1725d778a`, `2cdf9767817fe6e41362c7c865d4277cf7c59996`, `1a0ee2df7073ce238f47fef64f31b48e73bcc013`, `cfefcc82b559a06f2f4685bba9f98e8bf7c665f4`, `91b85ea127af0c2536de4a0ff7552f6285f6043d`, `839d36e463a244a124cab027b32ad704f711f8e5`, `77b2d375f292f90b1c42e61bb0aa21fbcaec3cd2`, `f02c71e0b3ac3d3e5fed0df313910b3db369379a`, `a7b42efdd389fabeb9ea4c17bd1f7745c29b2336`, `88b0df442ea5ad86fb2b1f2ca9aa9e5b458b601b`, `4e8aa92dd02269bca97af94fb30af8a957fd22c3`.
- **Fichiers :** modules lifecycle, controller, properties, resource governor, et quatre fichiers de tests T-008 concernés.

### Corrections confirmées

- **Timeout de `systemd-run` — P2 :** `TimeoutExpired` n'abandonne plus une unité qui pourrait être créée malgré l'expiration du client. Le contrôleur attend l'apparition de l'unité, récupère son ControlGroup, ordonne l'arrêt, attend un état terminal et vérifie le cgroup vide. Un délai global borne le nettoyage ; tout échec est explicite.
- **`ExecMainCode` — P2 :** le code de terminaison systemd est parsé. `CLD_EXITED` est retourné comme code positif ; `CLD_KILLED` et `CLD_DUMPED` deviennent des codes négatifs de type Popen. Valeur inconnue/incohérente = échec fermé.
- **Fermeture Popen/Job Object — P3 :** fermeture idempotente après destruction du containment, sans modification du backend Windows.
- **Initialisation SQLite concurrente :** retry borné des erreurs de verrou à `BEGIN IMMEDIATE`, au plus cinq secondes ; la voie d'acquisition du gouverneur n'est pas ralentie.

### Tests et validation

- Timeouts : expiration ambiguë, unité apparaissant en retard, unité jamais apparue, échec de stop, deadline commune.
- Exit code : retour normal, signal, core dump, metadata absente/inconnue/incohérente.
- Cycle de vie : fermeture Popen/containment idempotente.
- Concurrence : `test_concurrent_initialization_adds_owner_id_once` passe sur Windows et Ubuntu.
- **CI run `51176665829`**, SHA `4e8aa92dd02269bca97af94fb30af8a957fd22c3` : **success 4/4 jobs**.
  - Windows : général 54 pass / 2 skip ; T-008 S2 347 pass / 32 skip.
  - Ubuntu : général 54 pass / 2 skip ; T-008 S2 375 pass / 4 skip.
  - PostgreSQL : 11 pass / 1 skip / 3 deselected.
  - Diagnostic Linux parent-death : success.
  - Ruff Format/Check, typage et npm audit réussis ; 0 vulnérabilité npm sur les deux OS.
- Lien CI : https://github.com/Izahba80/SENSORIQ/actions/runs/51176665829.

### Anomalies restantes et statut

- Les trois constats de ce lot sont corrigés/validés sur PR #12, SHA code `4e8aa92...`.
- **C1-C reste ouvert** : le contrôleur autonome n'est toujours pas utilisé par le véritable `Supervisor.spawn()`. Le contrat d'identité durable et de propriété systemd par génération doit être établi avant raccordement.
- **C9/C10 restent ouverts** : l'exécution CI/probes ne prouve pas encore que la mort indépendante du vrai superviseur supprime l'unité systemd et tous ses descendants.
- PR #12 reste draft/non fusionnée. PR #14 reste draft/non fusionnée. `main` inchangée.
- Ce lot n'est pas une acceptation production T-008/ADR-007.


## 26. PR #14 — révocation multi-onglets sans identité observée et PostgreSQL Compose (23 décembre 2026)

### Registre de correction — état avant / après

- **Rôle / branche :** stabilisation de l'intégration PR #2 + PR #3, branche `integration/pr2-pr3-stabilization`.
- **PR :** #14, base `main`, SHA de base `339f0598287432ad65ba05babea389a684a764b3`.
- **SHA de baseline auditée avant correction :** `2592fbf6d492a3f113838df09cad456574b5550b`.
- **SHA post-correction validé par CI :** `203c6374476cb7c57446510b36a0f51aeaab1c16`.
- **Commit unique propre au lot :** `203c6374476cb7c57446510b36a0f51aeaab1c16` — `fix(stabilization): correct PostgreSQL CI environment export`. Aucun cherry-pick ou commit commun de PR #12.
- **Fichiers modifiés :** `web/src/api/session-coordination.mjs`, `web/src/api/session-coordination.test.mjs`, `web/e2e/session.spec.ts`, `.github/workflows/ci.yml`, `deploy/README.md`, `docs/SEC-01-browser-verification.md`, `docs/QUALITY_REVIEW.md`, `docs/HANDOFF.md`.

### Findings confirmés avant correction

- **A3-133 — P2 :** si l'onglet qui déclenche la déconnexion n'a pas encore observé sa première réponse authentifiée, son coordinateur ne connaît pas `sessionId`. L'ancien `invalidate()` n'émettait alors aucun message BroadcastChannel ; les onglets déjà authentifiés pouvaient garder leur vue protégée jusqu'à leur prochaine requête ou échéance locale.
- **A3-134 — P2 :** le job CI PostgreSQL utilisait un service container propre au workflow, différent du service `deploy/compose.yaml` fourni pour l'usage local. La CI ne validait donc que la syntaxe Compose dans le job général, pas le démarrage réel, le healthcheck, les identifiants ou la connectivité du service local.

### Corrections appliquées dans ce lot

- **A3-133 :** ajout du message global `session-invalidated-all` lorsque l'onglet initiateur ne connaît pas encore l'identifiant. Les onglets récepteurs ferment leur état local sans rebroadcast ; les réponses réseau tardives restent incapables de ressusciter la session. Ajout de tests unitaires, d'un test natif BroadcastChannel et d'un E2E qui déclenche le logout depuis l'onglet à réponse retardée.
- **A3-134 :** le job PostgreSQL démarre désormais le service `deploy/compose.yaml` avec un mot de passe éphémère, attend son healthcheck, exécute les tests d'intégration et le cycle Alembic avec l'utilisateur applicatif défini par Compose, puis supprime le conteneur et le volume de CI.
- **Documentation :** commandes PostgreSQL localisées pour PowerShell et Bash/WSL ; mise à jour des scénarios E2E réellement présents et des limites restantes de SEC-01.

### Tests, CI et anomalies

- Tests unitaires ajoutés : invalidation globale reçue avant la première réponse authentifiée ; émission de l'invalidation globale sans `sessionId` ; propagation réelle BroadcastChannel d'un onglet sans identité vers un onglet authentifié.
- E2E modifié : l'onglet dont la réponse protégée est retardée déclenche lui-même la déconnexion ; les autres onglets perdent les données affichées et la réponse retardée ne rétablit pas l'état.
- **CI run `51250183150`**, SHA `203c6374476cb7c57446510b36a0f51aeaab1c16` : **completed / success, 4/4 jobs** (Windows, Ubuntu, Browser E2E Chromium, PostgreSQL integration). [Run CI](https://github.com/Izahba80/SENSORIQ/actions/runs/51250183150).
- Windows et Ubuntu : **119 tests Python réussis, 4 ignorés**, couverture **97,99 %** ; contrôles Ruff, mypy, import-linter et build/smoke test du paquet réussis ; `npm audit` : **0 vulnérabilité** sur les deux plateformes.
- E2E Chromium : **13 tests réussis**, dont le scénario multi-onglets où l'onglet initiateur n'a pas encore observé l'identifiant et où sa réponse protégée est retardée.
- PostgreSQL Compose : conteneur `healthy`, publication `127.0.0.1:5432`, **37 tests réussis / 1 ignoré / 3 désélectionnés** ; downgrade/upgrade/current Alembic réussis ; nettoyage du conteneur et du volume réussi.
- **A3-133 et A3-134 : corrigés et validés par cette CI 4/4.**
- **Anomalie restante :** vérification manuelle multi-navigateurs SEC-01 (notamment Firefox) à consigner. Aucune acceptation production de T-008 impliquée.
- **Doublons / conflits :** aucun doublon constaté ; aucun conflit de fusion signalé. PR #14 est ouverte, brouillon et fusionnable ; aucune fusion effectuée. `main` et PR #12 restent inchangées.


## 27. PR #14 — échéances absolues de session (A3-135, 23 décembre 2026)

### Registre de correction — état avant / après

- **Rôle / branche :** intégration et stabilisation PR #2 + PR #3, branche `integration/pr2-pr3-stabilization`.
- **PR :** #14, base `main`, SHA de base `339f0598287432ad65ba05babea389a684a764b3`.
- **SHA de baseline avant correction :** `db0598305ed307823bf9917459e13dd5b6ad35b9`.
- **SHA post-correction code validé :** `15e5e899d3978780d98c3572313c6ea9d56fcac1`.
- **Commits uniques du lot sur la branche :**
  - `42fb9c4fcb0e90b35ce9fb9379ee0ee5adb6cda8`
  - `7748751af574cec096a5cfa323547443ece922bc`
  - `0283e681ddbc0ca3976facd07120a92ab018b578`
  - `f070b3a9915456f5d38ed3f4b5eb2509cff90f01`
  - `6ca8e743f6eda01d4db2200b9f814aad3a0337f4`
  - `3783afcbf2ec9d568db9274f5229641349037d30`
  - `ded96959143ad0e6fcb37daaf272eb2ce1afb168`
  - `58df4acca7a69185960c4067931f1ac84cfa3672`
  - `15e5e899d3978780d98c3572313c6ea9d56fcac1`
  - Aucun cherry-pick ni commit commun issu de PR #12.
- **Fichiers code/tests :** `src/sensoriq/api/dependencies.py`, `src/sensoriq/api/app.py`, `web/src/api/session-coordination.mjs`, `web/src/api/session-coordination.test.mjs`, `tests/integration/test_api.py`, `web/e2e/session-expiry.spec.ts`.

### Anomalie confirmée avant correction

- **A3-135 — P2 :** les durées idle/absolue étaient capturées pendant l'authentification dans `src/sensoriq/api/dependencies.py`, puis copiées après la route dans `src/sensoriq/api/app.py`. Le client ajoutait les secondes à l'heure de réception dans `web/src/api/session-coordination.mjs`. Une réponse réseau lente pouvait donc repousser l'expiration côté navigateur ; une réponse ancienne reçue après une réponse plus récente pouvait également étendre artificiellement l'échéance locale.

### Corrections appliquées

- `dependencies.py` ne conserve plus les durées relatives dans l'état de requête ; il conserve l'identifiant de session authentifié.
- `app.py` relit `LocalSessionManager.status()` après l'exécution de la route et émet les échéances absolues en millisecondes Unix dans `X-SensorIQ-Session-Idle-Expires-At` et `X-SensorIQ-Session-Absolute-Expires-At`. Aucune échéance n'est émise si la session a été révoquée ou expirée avant la fin de la route.
- Le coordinateur navigateur compare maintenant des timestamps absolus : il conserve la date idle la plus tardive connue et le plafond absolu le plus proche. Une réponse reçue après sa propre échéance ne peut pas créer une nouvelle session locale valide ; une réponse plus ancienne ne peut pas prolonger une échéance plus récente.
- Aucun heartbeat ni polling périodique n'a été ajouté.

### Tests et validation

- Tests unitaires du coordinateur : réponse hors ordre ne prolongeant pas une échéance plus récente ; première réponse authentifiée reçue après expiration rejetée immédiatement.
- Test d'intégration API : horloge monotone du gestionnaire avancée de dix secondes pendant l'exécution de la route ; vérification que les échéances émises ne reflètent que les vingt/quatre-vingts secondes restantes.
- Test E2E Chromium : réponse authentifiée retenue neuf secondes alors que l'inactivité serveur est réglée à huit secondes ; l'interface ferme la session à la réception tardive et ne restitue aucune donnée protégée.
- **CI run `51254329258`**, SHA code `15e5e899d3978780d98c3572313c6ea9d56fcac1` : **completed / success, 4/4 jobs** (Windows, Ubuntu, Browser E2E Chromium, PostgreSQL Compose). [Run CI](https://github.com/Izahba80/SENSORIQ/actions/runs/51254329258).
- Windows et Ubuntu : **120 tests Python réussis / 4 ignorés** chacun ; couverture **97,91 %** ; Ruff format/check, mypy, import-linter, build et smoke test du paquet réussis ; audits et contrôles web réussis.
- PostgreSQL Compose : **38 tests réussis / 1 ignoré / 3 désélectionnés** ; démarrage/healthcheck, migrations downgrade/upgrade/current et nettoyage réussis.
- E2E Chromium : **14 tests réussis**, incluant le nouveau scénario de réponse retardée.

### Statut

- **A3-135 : corrigé et validé par CI 4/4** sur le SHA code indiqué.
- Aucun conflit de fusion signalé dans ce lot ; aucun changement dans `main` ou dans la branche T-008.
- PR #14 reste ouverte, en brouillon et non fusionnée.
- **SEC-01 n'est pas entièrement clos :** la vérification manuelle multi-navigateurs, notamment Firefox, reste à consigner. Cette validation ne vaut pas acceptation production de T-008.


## 28. PR #14 — matrice navigateur Chromium/Firefox (A3-136, 23 décembre 2026)

### Registre de correction — état avant / après

- **Rôle / branche :** stabilisation de l'intégration PR #2 + PR #3, branche `integration/pr2-pr3-stabilization`.
- **PR :** #14, base `main`, SHA de base `339f0598287432ad65ba05babea389a684a764b3`.
- **SHA de baseline avant correction :** `31a16e26cf54ccdfeb352de07e663a1fa0467ccb`.
- **SHA code post-correction :** `80867f8d8efc524593a3b9a2f6deffb2abcce189`.
- **SHA documentaire final validé par CI :** `c76190b4e83df358b2feca70b5c039f4c894ea1c`.
- **Commits propres au lot :**
  - `ad2a04f76954b71ff3601da4efb20ffe08ab2be8` — sélection du moteur navigateur par variable d'environnement dans Playwright.
  - `80867f8d8efc524593a3b9a2f6deffb2abcce189` — matrice CI Chromium/Firefox.
  - `c76190b4e83df358b2feca70b5c039f4c894ea1c` — documentation SEC-01.
  - Aucun commit commun ou cherry-pick de PR #12.
- **Fichiers :** `web/playwright.config.ts`, `.github/workflows/ci.yml`, `docs/SEC-01-browser-verification.md`.

### Finding confirmé avant correction

- **A3-136 — P2 :** les scénarios Playwright de session, expiration et accessibilité étaient exécutés uniquement sur Chromium. Le protocole SEC-01 demandait aussi une preuve sur Firefox ; l'absence de couverture automatisée pour ce moteur laissait une lacune dans la validation de compatibilité navigateur.

### Correction appliquée

- `playwright.config.ts` sélectionne `firefox` si `SENSORIQ_E2E_BROWSER=firefox`, et garde Chromium par défaut.
- `.github/workflows/ci.yml` exécute le même ensemble de scénarios avec une matrice `[chromium, firefox]`, en installant les navigateurs et leurs dépendances système dans le runner Ubuntu.
- Le protocole SEC-01 distingue maintenant la couverture automatisée des deux moteurs des essais manuels sur appareils réels et avec lecteur d'écran.
- Aucun code de production, contrat API, dépendance applicative, règle de session ou donnée utilisateur n'a été modifié.

### Tests et preuves CI

- **CI run `51256148361`**, SHA final `c76190b4e83df358b2feca70b5c039f4c894ea1c` : **completed / success, 5/5 jobs** (Windows, Ubuntu, PostgreSQL Compose, Browser E2E Chromium, Browser E2E Firefox). [Run CI](https://github.com/Izahba80/SENSORIQ/actions/runs/51256148361).
- Chromium : **14 tests E2E réussis**.
- Firefox : **14 tests E2E réussis**.
- Windows et Ubuntu : **120 tests Python réussis / 4 ignorés** chacun, couverture **97,91 %** ; contrôles Format/Ruff, mypy, import-linter, build et smoke test du paquet réussis ; `npm audit` signale **0 vulnérabilité**.
- PostgreSQL Compose : **38 tests réussis / 1 ignoré / 3 désélectionnés** ; migrations downgrade/upgrade/current et nettoyage réussis.

### Statut

- **A3-136 : corrigé et validé par CI 5/5.**
- La couverture E2E automatisée Firefox est maintenant présente. **SEC-01 reste partiellement ouvert** pour l'essai manuel avec lecteur d'écran et l'inspection sur les navigateurs/appareils réellement utilisés.
- Aucun conflit de fusion signalé. PR #14 reste ouverte, en brouillon et non fusionnée ; `main` et PR #12/T-008 restent inchangées.

## 29. PR #14 — DOC-11, synchronisation de la fiche de passation (23 décembre 2026)

### Registre du finding et de la correction

- **Rôle / branche :** correction documentaire de la branche `integration/pr2-pr3-stabilization`.
- **PR :** #14, base `main`, SHA de base `339f0598287432ad65ba05babea389a684a764b3`.
- **SHA de baseline avant correction :** `1a0c01c703b396c31a445dbfe42a87a536e6f18b`.
- **État de la branche à la baseline :** 49 commits d'avance sur `main`, 0 en retard ; PR ouverte, draft, fusionnable et non fusionnée.
- **Dernière CI de la baseline :** run `51256648227`, completed / success, **5/5 jobs** (Windows, Ubuntu, PostgreSQL Compose, E2E Chromium, E2E Firefox).
- **Finding confirmé — DOC-11, P3 :** le résumé initial de `docs/HANDOFF.md` présentait encore `c76190b4e83df358b2feca70b5c039f4c894ea1c` et le run `51256148361` comme l'état le plus récent, alors que quatre commits documentaires supplémentaires avaient porté la branche au SHA `1a0c01c703b396c31a445dbfe42a87a536e6f18b`, déjà validé par le run `51256648227`.
- **Vérification du delta :** entre `c76190b4e83df358b2feca70b5c039f4c894ea1c` et `1a0c01c703b396c31a445dbfe42a87a536e6f18b`, seuls `docs/HANDOFF.md`, `docs/QUALITY_REVIEW.md` et `docs/SEC-01-browser-verification.md` ont changé ; aucune modification du code applicatif ou des tests.

### Correction appliquée

- `docs/HANDOFF.md` distingue maintenant le SHA de code A3-136, la validation documentaire initiale et le dernier HEAD documentaire pré-DOC-11 avec son run CI exact.
- Le résumé indique explicitement que la CI de référence sur `1a0c01c...` a réussi 5/5 et que le lot DOC-11 est documentaire uniquement.
- `docs/QUALITY_REVIEW.md` conserve ce finding, sa baseline, les preuves de la CI préalable, les fichiers concernés et le statut de validation à effectuer sur le nouveau HEAD.
- **Fichiers du lot :** `docs/HANDOFF.md`, `docs/QUALITY_REVIEW.md`. Aucun changement de production, d'API, de dépendance, de configuration CI ou de test.

### Validation et statut

- La CI `51256648227` prouve l'état automatisé de la baseline avant ce lot ; elle n'est pas présentée comme la validation du commit DOC-11.
- **CI run `51258395803`**, SHA testé `b890de11ed4eec04880f4f920e05dff495d6fd46` : **completed / success, 5/5 jobs** (Windows, Ubuntu, PostgreSQL Compose, Browser E2E Chromium, Browser E2E Firefox). [Run CI](https://github.com/Izahba80/SENSORIQ/actions/runs/51258395803).
- Windows et Ubuntu : **120 tests Python réussis / 4 ignorés** chacun ; couverture **97,91 %** ; npm audit : **0 vulnérabilité** ; build/smoke test de la roue et contrôles statiques réussis.
- PostgreSQL Compose : **38 tests réussis / 1 ignoré / 3 désélectionnés** ; démarrage/healthcheck, migrations downgrade/upgrade/current et nettoyage réussis.
- E2E Chromium : **14 tests réussis** ; E2E Firefox : **14 tests réussis**.
- **DOC-11 : corrigé et validé par CI 5/5** sur le SHA `b890de11ed4eec04880f4f920e05dff495d6fd46`.
- Le présent commit ajoute uniquement cette preuve et synchronise `HANDOFF.md` ; il n'introduit aucun changement applicatif, de dépendance ou de workflow CI.
- Commit propre au lot : un commit documentaire unique sur la branche PR #14 ; aucun cherry-pick et aucun commit de PR #12.
- Aucun conflit de fusion signalé. `main` et la branche T-008 / PR #12 restent inchangées ; PR #14 demeure ouverte, en brouillon et non fusionnée.
