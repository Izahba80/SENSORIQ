# Note de passation — SensorIQ Next

À lire au début de chaque séance et à réécrire après chaque tâche terminée.

## Référence distante vérifiée le 12 décembre 2026

- Dépôt : `Izahba80/SENSORIQ` ; branche principale : `main`.
- HEAD de `main` : `a704fce9daf252b48dc6b8d46466d10d05feb5d3` (renommage de `Architecture_V2.md` en `architecture_V2.md`).
- T-001 à T-007 sont annoncées terminées ; ADR-004, ADR-005, ADR-006 et ADR-009 sont acceptées.
- Dernière CI `main` observée : run `48788768924`, succès.
- PR #2 : configuration PostgreSQL locale, ouverte, non fusionnée ; branche `chore/postgresql-test-environment`. Elle contient maintenant le compose, `.env.example` et le guide `deploy/README.md` ; consulter la tête courante sur GitHub.
- PR #1 : brouillon T-008, ouvert ; branche `spike/t-008-s2-execution-queue`, commit `333b81acae4676f8d31d43255c5041307a77ccd3`. Elle contient une fiche T-008, pas le moteur d'exécution.
- PR #3 : passe corrective documentaire/qualité/API/sécurité/accessibilité, brouillon ouvert ; branche `chore/stabilization-pass` ; HEAD `98a5f5cc5d5568c51a34e323fc194fd9268a2884`, CI #97 Windows/Ubuntu/PostgreSQL verte (run `48964020298`).
- PR #2 a été complétée sur sa branche avec `deploy/.env.example`, `deploy/README.md` et retrait du nom de conteneur fixe ; CI de cette mise à jour encore en cours.
- Une branche documentaire `docs/t-008-s2-spike-spec` a aussi été créée séparément ; éviter de maintenir deux fiches T-008 divergentes. Consolider la version retenue dans la PR #1.

## État technique connu

- Validations locales précédemment rapportées : 43 tests réussis, 1 ignoré lorsque l'URL PostgreSQL n'est pas définie ; 4 tests PostgreSQL réussis lorsque le service local est actif.
- CI T-006/T-007 et CI récente de `main` observées vertes sur Windows, Ubuntu et PostgreSQL selon les runs enregistrés.
- T-007 : spike S1 terminé. Mesures Windows 11 / Python 3.12.16 / DuckDB 2.0.1 : 10 M × 10, CSV→Parquet 6,10 s, `SUMMARIZE` 4,20 s, RSS 0,56 Gio ; 10 M × 100, conversion 90,62 s, résumé 40,44 s, RSS 1,27 Gio. Une répétition sur un seul poste : ne pas généraliser.
- ADR-005/006 acceptées, mais la persistance réelle de la correspondance identifiant physique ↔ métadonnées reste à implémenter dans la phase d'import.
- PostgreSQL 16 local a été démarré et testé via Docker sur la machine du propriétaire.

## Priorité de travail actuelle : stabilisation corrective avant nouvelles fonctionnalités

Ne pas commencer T-008 ni un nouveau module scientifique avant la revue corrective globale et la résolution des écarts prioritaires.

1. Corriger les documents désynchronisés : README, HANDOFF, `docs/architecture/README.md`, PARKING et références de commits/runs.
2. Examiner PR #1 et PR #2 ; éviter doublons, ne fusionner aucune PR sans revue du diff, CI et décision explicite du propriétaire.
3. Réaliser un audit de sécurité et de robustesse du backend/API, de la persistance, des migrations et des sessions locales.
4. Vérifier le frontend, le client OpenAPI, l'accessibilité, les erreurs et les contrats API.
5. Vérifier les tests, leur couverture réelle, la parité Windows/Linux/SQLite/PostgreSQL et la reproductibilité des builds.
6. Vérifier packaging, configuration, journaux, dépendances/licences, Docker et CI.
7. Produire un registre priorisé des corrections avec preuve, fichiers concernés, tests et statut.
8. Appliquer les corrections sur branches isolées, une série cohérente à la fois ; exécuter les contrôles et obtenir CI verte avant PR.

## Écarts déjà identifiés à suivre

- README de `main` était resté en « phase 0 » et décrivait T-005/T-006 comme futures ; correction engagée dans la branche `docs/readme-status-sync`.
- Les pages Swagger/ReDoc FastAPI par défaut chargeaient des ressources CDN ; elles sont désactivées dans la passe corrective pour respecter le mode hors ligne. Le schéma reste accessible sur `/openapi.json`.
- Les erreurs inattendues sont désormais destinées à suivre un contrat RFC 9457 `http.internal_error`, avec réponse sans détail interne et en-têtes de sécurité ; test d'intégration ajouté, CI de la nouvelle série en attente.
- Le filtre des journaux couvre désormais les secrets intégrés dans les messages libres (`clé=valeur` et jetons Bearer) ; test unitaire ajouté, CI en attente. Ne jamais journaliser directement le texte d'une exception.
- `GET /api/v1/workspaces` accepte `limit` (1–100) et `offset` (>=0), avec tri stable ; sans paramètres, la liste complète et le format historique sont conservés. La création d'espace est limitée à 256 Kio de corps HTTP ; `settings` et `retention_policy` sont chacun limités à 64 Kio, profondeur 16 et 4 096 nœuds. Le middleware ASGI ne s'applique qu'à `POST /api/v1/workspaces`, sans plafond global pour les futurs imports. Les tests API de limites existent ; un test ASGI supplémentaire vérifie le corps fragmenté sans `Content-Length` et la non-régression sur une autre route (validation CI à venir).
- Le middleware ASGI de corrélation request-scoped est ajouté : UUID généré côté serveur par requête, contexte structlog lié puis réinitialisé par tokens, en-tête `X-Correlation-ID` propagé ; le gestionnaire 500 reprend l'identifiant depuis `request.state`. Tests d'intégration ajoutés pour deux requêtes successives et pour les réponses 500. CI à confirmer sur la nouvelle tête.
- Une politique CSP restrictive (scripts/styles/connexions same-origin, objets interdits, anti-framing) a été ajoutée aux réponses ; vérifier sa compatibilité avec le bundle compilé via la CI.
- Un lien d'évitement FR/EN vers le contenu principal a été ajouté, avec cible focusable ; l'audit d'accessibilité complet reste à faire.
- La CI de cette branche épingle uv à 0.13.13, construit la distribution Python et publie un rapport de couverture sans seuil ; vérifier le run final.
- `docs/architecture/README.md` pointe encore vers `architecture-v2.md` et demande un export qui existe déjà sous `architecture_V2.md`.
- `docs/PARKING.md` conserve une action de contrat d'import à ajouter avec T-002/T-003/T-004 alors que ces tâches sont terminées ; réévaluer et reclasser.
- Ce HANDOFF référençait à tort le commit `831f44e` comme publication finale T-007 ; le commit de clôture sur `main` est `1e7fb03730364a41b3e4af059fe0c611f8bb316d`.
- Le dépôt ne contient pas encore de pipeline d'import complet CSV/XLS/XLSX/JSON ni de modules scientifiques réels ; ces éléments sont des lacunes fonctionnelles connues, mais ne doivent pas être implémentés pendant la passe de stabilisation sans décision de jalon.
- La SPA actuelle est un squelette de liste des espaces ; ne pas la présenter comme une interface d'analyse terminée.
- Couverture de tests : `pytest-cov` est une dépendance de développement, mais aucun seuil/rapport de couverture n'est défini dans `just check` ou le workflow CI ; mesurer avant de fixer un seuil.
- Le workflow CI ne construit pas explicitement la roue Python ; vérifier packaging et installation de la roue lors de la passe corrective.
- PR #2 utilise `deploy/.env` obligatoire mais aucun guide/`.env.example` n'est visible dans `main` ; vérifier la procédure de démarrage et documenter sans versionner de secret.
- Les modifications locales antérieures de `docs/tasks/T-002.md` et `docs/tasks/T-007.md` doivent être préservées ; ne pas les écraser par les versions distantes.

## Règles de travail

- Préserver ADR acceptées et les contraintes de `AGENTS.md`.
- Ne pas modifier `docs/specs/` sans ADR.
- Ne pas inventer de résultats de tests : distinguer tests exécutés localement, CI, et tests encore à faire.
- Une correction doit avoir un test ou une justification documentée ; pas de refactor massif non vérifié.
- Garder la base de référence et les modifications utilisateur intactes ; ne jamais pousser directement sur `main`.

## Commandes de validation

Python : `uv sync --locked`, `uv run ruff format --check`, `uv run ruff check`, `uv run mypy`, `uv run lint-imports`, `uv run pytest`.

Web : depuis `web/`, `npm ci`, `npm run lint`, `npm run build`, `npm audit`.

PostgreSQL : définir `SENSORIQ_TEST_POSTGRES_URL` uniquement vers la base locale dédiée `sensoriq_test`, puis lancer `uv run pytest tests/integration -m integration`.

## Prochaine action

État vérifié le 12 décembre 2026 : PR #3 est toujours ouverte, en brouillon et non fusionnée. HEAD confirmé : `98a5f5cc5d5568c51a34e323fc194fd9268a2884`. CI #97 (run `48964020298`) est verte sur Ubuntu, Windows et PostgreSQL. La correction Ruff de l'expression `next(...)` dans `tests/integration/test_api.py` est validée.

La revue API confirme :
- Les réponses 401 incluent désormais un défi `WWW-Authenticate: SensorIQ realm="local"`, conformément au contrat HTTP ; tests d'intégration ajoutés, validation CI à venir.
- pagination facultative des espaces : `limit` 1–100, `offset` >= 0, tri stable ; liste complète conservée sans paramètres ;
- corps de `POST /api/v1/workspaces` limité à 256 Kio ;
- `settings` et `retention_policy` limités chacun à 64 Kio, profondeur 16 et 4 096 nœuds ;
- middleware de taille limité à cette route, pour ne pas bloquer les futurs imports scientifiques.

Le test ASGI de corps fragmenté sans en-tête `Content-Length` et de non-régression sur une route distincte est validé par CI #96 ; la CI #97 a ensuite revalidé l'ensemble du HEAD documentaire. La CI #97 (run `48964020298`) est verte sur Ubuntu, Windows et PostgreSQL pour le HEAD `98a5f5cc5d5568c51a34e323fc194fd9268a2884`. La correction de format Ruff a été appliquée à `tests/integration/test_api.py`. Prochaine étape : reprendre la revue des contrats d'erreur API et de la sécurité des sessions. AUD-01 reste partiel : seul `workspace.created` est actuellement produit atomiquement. DB-01 reste ouvert : SQLite remonte l'erreur DBAPI après le délai de 5 s, sans stratégie de retry. Ne pas fusionner PR #3 ni modifier `main` sans autorisation explicite.


## Mise à jour de validation — 12 décembre 2026

- HEAD de la branche `chore/stabilization-pass` : `58b3aee67ec87e009385b5f855095c7c598ca41e`.
- CI #99 (run `48964515841`) : **3/3 jobs réussis** — Ubuntu, Windows et intégration PostgreSQL. Cette CI couvre notamment le correctif API-04 ajoutant `WWW-Authenticate` aux réponses 401.
- CI #98 (run `48964415991`) a été annulée lors du remplacement du commit documentaire ; elle ne constitue pas un échec de test. La validation de référence est le run #99 sur le HEAD courant.
- PR #3 reste ouverte, en brouillon et non fusionnée. `main` n'a pas été modifiée.
- Les anciennes références de HEAD et de CI dans les sections historiques ci-dessus sont conservées comme historique ; pour l'état courant, cette section prévaut.

Prochaine action : poursuivre la revue des erreurs API et de la persistance, puis consolider les fiches T-008 dans une seule référence sans démarrer le moteur de production avant validation du protocole S2.


## Mise à jour de passation — 12 décembre 2026 (revue API)

- Revue statique du contrat d'erreur HTTP et de la journalisation terminée : 401/404/405/409/413/422 et 500 sont couverts par les handlers/tests disponibles ; l'en-tête `Allow` est conservé sur 405 ; les 500 ne divulguent pas le message interne ; corrélation et en-têtes de sécurité sont appliqués.
- Aucun défaut de code démontré dans ce périmètre : pas de changement applicatif effectué. Point d'amélioration non bloquant : ajouter ultérieurement une capture de sortie de journal pour verrouiller explicitement l'absence du texte d'exception.
- CI #99 (run `48964515841`) : 3/3 jobs réussis sur le code `58b3aee67ec87e009385b5f855095c7c598ca41e`. Cette validation n'est pas à présenter comme une exécution sur les commits documentaires plus récents.
- État de la PR #3 au moment de cette mise à jour : ouverte, brouillon, non fusionnée ; `main` inchangée.

**Prochaine action :** poursuivre l'audit de persistance (traduction des erreurs SQLAlchemy, rollback et intégrité des opérations métier), puis compléter le catalogue des événements d'audit. Ne pas introduire de retry SQLite sans caractérisation de la contention et de l'idempotence.


## Mise à jour de passation — 12 décembre 2026 (persistance)

- CI #100 (run `48967818615`) : **3/3 jobs réussis** sur le commit `48158cd191ac128a1eabd0c2adac1dec5df303a3` : Ubuntu, Windows et PostgreSQL. Le test ajoutant le rollback si le propriétaire de l'espace n'existe pas est validé.
- Revue statique migration/mapping/tests : contraintes, types portables, UTC, WAL/timeout SQLite, transactions PostgreSQL et append-only audit cohérents dans le périmètre inspecté. Création espace + `workspace.created` atomique ; rollback couvert en cas de conflit de nom, propriétaire absent et erreur sur l'événement.
- Pas de nouveau défaut de persistance démontré. DB-01 reste ouvert : SQLite remonte l'erreur après le délai de 5 s ; pas de retry tant que l'idempotence et la politique ne sont pas spécifiées.
- AUD-01 reste partiel : le seul producteur métier livré est `workspace.created`. Le catalogue des événements doit suivre les opérations métier réellement disponibles.
- PR #3 reste ouverte, brouillon et non fusionnée ; `main` inchangée.

**Prochaine action :** comparer la fiche T-008 courte de PR #1 et la fiche S2 étendue de la branche documentaire, puis consolider les critères de test et les paramètres expérimentaux dans une seule spécification canonique. Ne pas démarrer l'implémentation de production de la queue avant validation du protocole S2.

## Mise à jour de passation — T-008 consolidé (12 décembre 2026)

- La comparaison des deux versions T-008 est terminée. La fiche canonique est désormais dans PR #1, branche spike/t-008-s2-execution-queue, commit 7caee4588ce2a9b65c048cb3a392be9b8475be50.
- Consolidation : scénarios S2-01 à S2-10, état paused, au moins 100 tâches courtes par répétition, aucune relance implicite de tâche non idempotente, nettoyage des processus enfants.
- Protocole fixé pour préparer les mesures : 10 répétitions par configuration, 100 tâches courtes minimum par répétition, 1 producteur + 4 workers, deux tâches lourdes maximum ; fixture lourde définie par allocation/touch de 10 % de RAM disponible pendant 5 s ; budget global 60 % ; minimum 4 cœurs logiques, 8 Gio RAM, 2 Gio libres. Cibles de calibrage et mesures réelles doivent être distinguées.
- Limites mémoire : cgroups v2 dédiés par worker sous Linux ; Job Object dédié par worker sous Windows, limite par processus et fermeture tuant les enfants. RSS seul n'est pas une preuve de limite stricte.
- PR #1 demeure ouverte et en brouillon. Le run connu #48542371979 est vert sur l'ancien commit 333b81a, pas sur la nouvelle fiche 7caee45. La branche secondaire de spécification est conservée, non supprimée.
- Aucune implémentation de production de la queue n'est autorisée avant validation du protocole et réalisation du spike expérimental.

**Prochaine action :** faire valider le protocole S2 avant toute expérimentation. Ensuite, exécuter le spike en deux séances et décider ADR-007 sur preuves.
## Catalogue d'audit — décision de périmètre

- Revue croisée des règles métier et des cas d'usage livrés : seuls workspace.created et l'échange de session locale existent actuellement comme flux pertinents ; les imports, versions, pipelines, exécutions, suppressions et restaurations ne sont pas encore des opérations API implémentées.
- AUD-02 ajouté au registre : ne pas produire des événements fictifs pour des fonctionnalités absentes. Définir le catalogue progressivement avec chaque cas d'usage réel ; liste blanche de contexte et exclusion des secrets/jetons/contenus. Préserver l'atomicité métier + audit ou prévoir une outbox si l'opération devient asynchrone.

## Mise à jour de passation — AUD-03 corrigé et smoke test du paquet (12 décembre 2026)

- CI #101 (run `48970139990`) : **3/3 jobs réussis** — Ubuntu, Windows et PostgreSQL, sur le commit `9bc46f27abada481835a69b69083cb564ac29b94`.
- AUD-03 corrigé : la méthode `create_workspace` sans événement d'audit a été supprimée du port et de l'adaptateur. Les tests utilisent le chemin atomique `create_workspace_with_audit_event`; les tests de concurrence vérifient que les événements suivent les créations validées.
- Packaging : le workflow construisait la roue, sans vérifier son installation dans un environnement propre. Ajout de `scripts/package_smoke.py` et d'une étape CI qui installe la roue dans un venv temporaire, hors du dépôt, puis vérifie le CLI, la présence du bundle web, les ressources Alembic et l'exécution de la migration SQLite.
- Le smoke test a été renforcé pour s'exécuter depuis un répertoire temporaire : il ne peut donc pas importer par erreur les sources du dépôt. Le nouveau contrôle est en attente de CI sur le commit courant.
- Le contenu de ce fichier avait été accidentellement remplacé par `[object Object]` dans une mise à jour antérieure. Il a été restauré depuis la dernière révision intacte avant d'ajouter cette passation. Conserver cette fiche comme référence courante.
- PR #3 reste ouverte, en brouillon et non fusionnée. `main` n'a pas été modifiée.

**Prochaine action :** vérifier la CI du smoke test packaging sur Ubuntu, Windows et PostgreSQL, puis lancer l'audit reproductible des dépendances Python (SUP-02). Ne pas fusionner sans autorisation explicite.


## Mise à jour de passation — packaging et audit des dépendances validés (12 décembre 2026)

- PR #3 HEAD `f193c01a4dbfa1e22f6d9f50d7feff92dfeced75` ; CI #105 (run `48971776288`) : **3/3 jobs réussis** — Ubuntu, Windows, PostgreSQL.
- Le smoke test packaging a mis au jour puis corrigé l'absence du bundle web dans la roue : les ressources générées sont désormais incluses dans la source distribution et dans la roue. La CI installe la roue dans un venv temporaire hors dépôt et vérifie le CLI, le bundle, les ressources Alembic et la migration SQLite. CI #104 (run `48971546297`) : 3/3 jobs réussis sur Ubuntu, Windows et PostgreSQL.
- Audit Python : `uv audit --frozen`, exécuté sur Ubuntu avec uv 0.13.13, a analysé 62 paquets et trouvé zéro vulnérabilité connue / zéro statut défavorable. Le contrôle est expérimental ; aucun avis n'est ignoré. `npm audit` rapporte zéro vulnérabilité.
- Le workflow exécute l'audit Python une fois sur Ubuntu, et le smoke test de la roue sur Windows et Ubuntu. Le test PostgreSQL reste distinct.
- AUD-03 est corrigé : le seul chemin applicatif de création d'espace impose l'écriture atomique de `workspace.created`.
- `docs/HANDOFF.md` a été restauré depuis la dernière révision intacte et conserve maintenant la passation complète ; ne pas réécrire son contenu à partir d'un objet non sérialisé.
- PR #3 reste ouverte et en brouillon ; aucune fusion, aucune modification de `main`.

**Prochaine action :** examiner le pinning SHA des actions GitHub, la politique de mises à jour de l'outillage, puis les tests de démarrage concurrent du bootstrap local-owner si ce cas d'usage est retenu. Pas de fusion sans autorisation explicite.


## Mise à jour de passation — actions immuables et dépendances (12 décembre 2026)

- HEAD PR #3 au début de cette mise à jour : 3b78b0c985d865c2b99fe811bafee534eb065854. CI #106 (run 48972031222) : 3/3 jobs réussis sur le commit précédent 0bc43c3ffba6324a58ebbbd74ea2c4fe92c23b21. CI du pinning en cours.
- Les actions GitHub du workflow sont maintenant référencées par SHA complet vérifié : checkout v7, setup-python v7.1.0, setup-node v7.1.0. Les fichiers action.yml des SHA retenus utilisent Node 24.
- Ajout de .github/dependabot.yml : suivi hebdomadaire de GitHub Actions, uv, npm, pre-commit et Docker Compose. Les mises à jour seront proposées en PR, sans fusion automatique.
- Revue bootstrap local-owner : un conflit d'unicité est possible lors de deux démarrages simultanés sur le même data_root ; pas de corruption, mais un démarrage peut échouer. Le serveur sur port fixe ne documente pas le multi-instance. CLI-01 classé P2 et différé jusqu'à décision contraire.
- PR #2 : la validation docker compose config est ajoutée au workflow de la branche PR #2 ; son run CI est en cours.
- PR #3 reste ouverte, en brouillon et non fusionnée ; main inchangée.

**Prochaine action :** valider les runs CI des branches PR #3 et PR #2, puis terminer la revue des migrations et du contrat de configuration Compose. Ne pas fusionner sans autorisation explicite.


## Mise à jour de passation — CI actions, Dependabot et Compose (12 décembre 2026)

- PR #3 HEAD `820a0778925cd84ee0cc88d5bb1a3492f4cda14d` ; CI #107 (run `48972390540`) : **3/3 réussis** — Ubuntu, Windows, PostgreSQL.
- Les actions GitHub sont épinglées par SHA complet : checkout v7.0.1, setup-python v7.1.0, setup-node v7.1.0 ; Node 24. Les avertissements Node 20 ont disparu.
- Le commit utilisateur `820a077` ajoute `.github/dependabot.yml` avec mises à jour hebdomadaires groupées pour GitHub Actions, uv, npm, pre-commit et Docker Compose. Pas de fusion automatique.
- Attention à l'ordre de fusion : le manifeste `deploy/compose.yaml` est dans PR #2, tandis que la configuration Dependabot est dans PR #3. Garder PR #2 avant PR #3 si l'entrée `docker-compose` est conservée.
- PR #2 HEAD `ea63382d1db1b91c4a6b3b84a9c721bb3d5fd083` ; CI #108 (run `48972332963`) : **3/3 réussis**. Le workflow valide `docker compose --env-file deploy/.env.example -f deploy/compose.yaml config --quiet` sur Ubuntu.
- Le contrôle Compose ne lit pas le vrai `.env` local. La validation manuelle sur le Dell reste à faire : démarrage, healthcheck, persistance après redémarrage, arrêt. Ne pas demander/afficher le secret.
- PR #2 ouverte, prête pour revue ; PR #3 ouverte, en brouillon ; `main` inchangée. Aucune fusion effectuée.

**Prochaine action :** vérifier le démarrage PostgreSQL réel sur l'ordinateur local lorsque le travail GitHub est terminé, puis continuer l'audit bootstrap/migrations. Ne pas fusionner sans autorisation explicite.


## Mise à jour de passation — cycle de migration PostgreSQL (12 décembre 2026)

- PR #3 HEAD `50f4cdd5ba197e1f92f11efccbad545372bc932b`. CI #109 (run `48972851962`) : **3/3 réussis** — Ubuntu, Windows et PostgreSQL.
- Le job PostgreSQL exécute maintenant après les tests d'intégration : `alembic downgrade base`, `alembic upgrade head`, `alembic current`. Le journal confirme downgrade de `0001_metadata`, ré-upgrade, puis `0001_metadata (head)`.
- DB-04 est donc couvert : le chemin de downgrade PostgreSQL, y compris la suppression du trigger et de la fonction d'append-only, est maintenant exercé dans la base éphémère CI.
- PR #2 : CI #108 (run `48972332963`) : 3/3 réussis, validation Compose sur Ubuntu avec `.env.example`. Le vrai `.env` local, le démarrage et la persistance après redémarrage restent à tester sur l'ordinateur.
- PR #3 ouverte, brouillon ; PR #2 ouverte, prête pour revue ; `main` inchangée. Aucune fusion.
- Prochaine revue : front-end — accessibilité, couverture des composants et tests UI ; ne pas ajouter de fonctionnalité produit.

**Prochaine action :** audit front-end en lecture seule, identifier seulement les défauts démontrables et noter les tests manquants. La validation locale PostgreSQL viendra après la fin des corrections GitHub.


## Mise à jour de passation — front-end StrictMode et état d'erreur (12 décembre 2026)

- HEAD PR #3 : `ea6cb2d98659b3bb9af13dde345032952e3b4f96`. CI #110 (run `48973846290`) : **3/3 réussis** — Ubuntu, Windows, PostgreSQL.
- Correction StrictMode : l'échange du jeton local est maintenant idempotent ; plusieurs appels pendant le bootstrap partagent la même promesse et ne déclenchent pas de POST en double.
- Trois tests Node natifs passent : échange partagé, absence de jeton, échec sans nouvelle requête. Pas de nouvelle dépendance.
- Correction d'état UI : l'échec du bootstrap de session remet `loading` à faux, évitant l'affichage simultané du spinner et de l'alerte.
- Accessibilité : ratios WCAG AA calculés sur les paires de couleurs principales et styles de focus validés par build CI. L'audit clavier/lecteur d'écran/responsive reste à faire.
- La couverture App/browser reste partielle ; les tests actuels ciblent le cœur d'échange de jeton, pas les parcours complets de l'interface.
- PR #3 reste ouverte et en brouillon ; PR #2 reste ouverte et prête pour revue ; `main` inchangée.

**Prochaine action :** poursuivre l'audit accessibilité et des états UI sans introduire de gros framework de test ; préparer ensuite le passage aux validations locales PostgreSQL.


## Mise à jour de passation — tests de contraste (12 décembre 2026)

- Ajout de tests Node natifs pour calculer les ratios WCAG à partir des variables CSS réellement utilisées : texte ≥ 4,5:1, indicateurs de focus ≥ 3:1, thèmes clair et sombre.
- Le script `npm test` exécute les tests de bootstrap et les tests de contraste ; aucun package ajouté.
- Cette automatisation protège les tokens mais ne remplace pas l'audit manuel du clavier, du focus, des lecteurs d'écran et du responsive (WEB-02).
- Commit déclencheur : CI à vérifier avant de considérer WEB-04 entièrement clôturé.


## Mise à jour de passation — taille des cibles des commandes de langue (12 décembre 2026)

- La revue CSS a identifié les boutons FR/EN sous la cible minimale de 24 px de hauteur. Une hauteur minimale de 32 px est imposée.
- Un test Node vérifie la règle CSS afin d'éviter une régression.
- La revue globale WCAG 2.2 AA reste ouverte : parcours clavier, lecteur d'écran, responsive et vérification automatisée/visuelle à compléter.
- CI de la branche à recontrôler après ce changement.


- Le premier run après ajout du test de taille des cibles a échoué au lint (parenthèse fermante manquante dans le fichier de test), sans atteindre les tests applicatifs. Correction syntaxique commitée ; vérifier le nouveau run CI avant clôture.


- Le test automatisé de taille cible a d'abord échoué car il cherchait la règle `.language-switch button` dans `index.css` alors qu'elle est définie dans `App.css`. Les six contrôles de contraste passaient. Le test lit désormais `App.css` ; vérifier la CI du commit correctif.


## Mise à jour de passation — tests accessibilité et cible interactive validés (12 décembre 2026)

- PR #3 HEAD `78dcbcd776b8f2d95467b3f6aba34ef3867daa9d`. CI #112 (run `48974912602`) : **3/3 réussis** — Ubuntu, Windows, PostgreSQL.
- Sept tests Node réussis sur Ubuntu et Windows : trois tests d'échange du jeton, trois tests de contraste clair/sombre et un test de cible interactive.
- Le test CSS de contraste lit `index.css`; le test de cible interactive lit `App.css`. Les boutons de langue sont protégés par `min-width: 34px` et `min-height: 32px`.
- Les échecs des itérations précédentes sont corrigés : regex CSS doublement échappée et mauvaise feuille CSS lue par le test de cible.
- WEB-02 demeure ouvert pour l'audit complet clavier, ordre de focus, lecteur d'écran, zoom/réflow et responsive. WEB-03 demeure ouvert pour les tests de rendu App et parcours navigateur.
- PR #3 ouverte et en brouillon ; PR #2 ouverte et prête pour revue ; `main` inchangée. Aucune fusion.

**Prochaine action :** audit accessibilité global en lecture seule, puis audit des scénarios session/API et préparation de la validation PostgreSQL locale. Ne pas fusionner sans autorisation explicite.

## Mise à jour de passation — audit responsive (12 décembre 2026)

- Revue statique de la SPA : lien d'évitement, landmarks, annonces de chargement/erreur, focus visible, langue du document et réduction des animations sont présents.
- Un risque de débordement du header aux très petites largeurs (320 px) a été identifié : sidebar fixe + espacements du header. Correctif ciblé dans `web/src/App.css` : gap mobile 8 px et breadcrumb contractible (`min-width: 0`).
- Test Node de non-régression ajouté pour ces règles CSS, sans dépendance supplémentaire. Il ne remplace pas la mesure dans un navigateur réel.
- Commit `db6bfc523269edfe910e7dfbb88a73e3924050a3`. CI du commit à contrôler ; la validation immédiatement précédente sur `1924f1a` était verte (run `48975153898`, Windows/Ubuntu/PostgreSQL).
- WEB-02 demeure ouvert pour la validation clavier, lecteur d'écran, zoom/réflow et responsive navigateur ; WEB-03 demeure ouvert pour les tests de rendu et parcours App complets.
- PR #3 reste ouverte et en brouillon ; aucune fusion ni modification de `main`.

**Prochaine action :** vérifier la CI du correctif responsive, puis poursuivre l'audit des journaux et des scénarios de session/API.

## Passation — audit des journaux et des sessions (12 décembre 2026)

- PR #3, branche `chore/stabilization-pass`, HEAD applicatif validé : `e2a331be81d06e052509dc994d550682e1bc0994`.
- SEC-02 clôturé : le filtre des journaux couvre les paires clé=valeur, les jetons Bearer, les clés JSON citées et les champs secrets structurés en snake_case/camelCase/avec tirets. Tests unitaires ajoutés pour les valeurs entre guillemets contenant des espaces, JSON et variantes `api_key` / `apiKey` / `api-key`.
- CI #156 (run `48980641779`) : **3/3 réussis** — Ubuntu, Windows et PostgreSQL. Format, types, tests/couverture, packaging et cycle de migration PostgreSQL passent.
- CI #153 (run `48980326858`) : 3/3 réussis sur le commit précédent couvrant les clés JSON citées. Les runs intermédiaires remplacés par de nouveaux commits ne constituent pas la validation de référence.
- Revue statique session/API : jeton aléatoire du processus, comparaison constante, cookie HttpOnly/SameSite=Strict, vérifications Host/Origin et corrélation ASGI par requête. Aucun défaut supplémentaire démontré ; aucune modification dans ce périmètre.
- Persistance : création espace + événement `workspace.created` reste atomique ; migrations et triggers append-only sont couverts par tests SQLite/PostgreSQL. DB-01 reste ouvert : expiration du délai SQLite de 5 s sans stratégie de retry ; ne pas ajouter de retry avant caractérisation de l'idempotence.
- Documentation qualité actualisée dans `docs/QUALITY_REVIEW.md` (SEC-02 clôturé, DB-01 conservé ouvert).
- PR #3 demeure ouverte, en brouillon et non fusionnée. `main` demeure inchangée. Aucune fusion autorisée sans demande explicite.

**Prochaine étape :** le test de contention SQLite est maintenant ajouté et validé ; poursuivre l'examen du contrat API après expiration du délai et du chemin atomique création espace + audit sous verrou, puis terminer l'audit du bootstrap `local-owner`. Ne pas implémenter de retry avant décision documentée.


## Passation — caractérisation du timeout SQLite (12 décembre 2026)

- HEAD de référence : `f182446d186277492a15e34ff5a1c1204f12c728`.
- Ajout d'un test d'intégration qui maintient un verrou SQLite `BEGIN IMMEDIATE` pendant une écriture concurrente. Après le délai de 5 s, l'adaptateur remonte `sqlite3.OperationalError: database is locked` ; le test vérifie qu'aucun événement d'audit partiel n'est persisté.
- CI #160 (run `48981216458`) : **3/3 réussis** — Ubuntu, Windows, PostgreSQL. Le job d'intégration rapporte 22 tests réussis, 1 ignoré et 3 désélectionnés en 9,23 s.
- DB-01 reste ouvert, mais le délai et le comportement d'échec sont désormais caractérisés. Décision provisoire : aucun retry automatique ; examiner encore le statut HTTP approprié et le chemin création espace + audit avant clôture.
- PR #3 reste ouverte, en brouillon et non fusionnée ; `main` inchangée. Pas de fusion sans autorisation explicite.

**Suite :** auditer la traduction HTTP d'une contention prolongée, le rollback du chemin espace + audit sous verrou, puis le bootstrap concurrent `local-owner`. Actualiser les deux fiches après la validation suivante.

## Passation — bootstrap du propriétaire local (12 décembre 2026)

- Revue statique de `_ensure_local_owner` et des tests CLI terminée.
- Le démarrage séquentiel est couvert : deux exécutions avec le même `data_root` réutilisent le même `local-owner`, renouvellent le jeton de lancement et gardent le serveur sur `127.0.0.1:8000`.
- Le démarrage simultané reste le risque CLI-01 déjà documenté : conflit d'unicité possible entre lecture et insertion ; un processus peut échouer proprement. Pas de corruption démontrée.
- Décision : différer le get-or-create atomique jusqu'à ce que le multi-instance soit réellement supporté. Aucun changement de code dans ce périmètre.
- CI #162 (run `48981480261`) : **3/3 réussis** — Ubuntu, Windows, PostgreSQL — sur le HEAD documentaire `5b77df68745020d0d74f472e57976fa4ba808f96`.

**Suite :** auditer le statut HTTP d'une contention SQLite prolongée et le rollback de la création espace + audit sous verrou. CLI-01 reste différé ; ne pas introduire de fonctionnalité multi-instance.


## Passation — DB-01 clôturé après CI verte (12 décembre 2026)

- HEAD PR #3 : `59b89e58c3367669538c292af3563ccdea9d0490`.
- DB-01 clôturé sur le périmètre de la contention SQLite : l'erreur `database is locked` après le délai de 5 s devient `MetadataStoreUnavailableError` ; la création d'espace renvoie HTTP 503 `storage.temporarily_unavailable` au format RFC 9457.
- Le test de contention vérifie le rollback complet de la transaction création espace + audit : aucune ligne `workspace` ni `audit_event` partielle n'est conservée. Le test API vérifie le contrat 503 et l'absence de fuite du diagnostic SQLite.
- Aucun retry automatique n'est introduit. Les erreurs SQLite autres que le verrou ciblé ne sont pas reclassées comme indisponibilité temporaire.
- CI #168 (run `48983394259`) : **3/3 jobs réussis** — Ubuntu, Windows et PostgreSQL — sur le HEAD exact ci-dessus.
- PR #3 reste ouverte, en brouillon et non fusionnée ; `main` demeure inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.

**Prochaine étape :** reprendre l'audit session/API et persistance en lecture seule, identifier le prochain défaut démontrable, puis corriger uniquement celui-ci. La validation sur l'ordinateur local reste à effectuer par l'utilisateur ; aucune exécution locale n'est revendiquée ici.


## Passation — SEC-01, cycle de vie de la session locale (12 décembre 2026)

- Correctif livré sur la branche chore/stabilization-pass, commit applicatif initial ce0fcfc0ea7bc0105c521c93a72245d125813d55, puis ajustements de tests jusqu'au HEAD ce52afe3acaa16bb4a2ca57ddcd8959bed4cbea7.
- Jeton de lancement à usage unique, consommation atomique, session distincte aléatoire ; seuls les condensats SHA-256 sont conservés côté serveur. Expiration glissante 30 min et absolue 12 h, configurable par TOML et variables d'environnement. Déconnexion via DELETE /api/v1/local/session, révocation serveur et suppression du cookie.
- La SPA affiche une action de déconnexion FR/EN. Au redémarrage du processus, le registre de sessions en mémoire est recréé et les anciennes sessions deviennent invalides. Le serveur demeure en loopback HTTP ; le cookie Secure reste désactivé pour cette configuration locale.
- Tests déterministes avec horloge simulée pour les deux expirations, tests de concurrence sur l'échange unique, révocation, cookie et parcours API après déconnexion. Aucun sleep de longue durée.
- CI #174 (run 48986073190) : 3/3 jobs réussis sur le HEAD exact ce52afe3acaa16bb4a2ca57ddcd8959bed4cbea7 — Ubuntu 63 passés / 4 ignorés ; Windows 63 passés / 4 ignorés ; PostgreSQL 24 passés / 1 ignoré / 3 désélectionnés. Formatage, analyse statique, typage, contrats d'architecture, audit de dépendances, lint/build frontend et smoke test de roue réussis.
- SEC-01 est clôturé pour le cycle de session locale. Limites : stockage de sessions en mémoire, un seul processus local ; le redémarrage invalide les sessions ; aucun support multi-instance. La vérification manuelle du lancement, de l'expiration réelle et de la déconnexion sur le Dell reste à effectuer par l'utilisateur lors de la phase locale.
- PR #3 demeure ouverte, en brouillon et non fusionnée. main reste inchangée à a704fce9daf252b48dc6b8d46466d10d05feb5d3. Ne pas fusionner sans autorisation explicite.

Suite : poursuivre le reste de l'audit de stabilisation (contrôles sécurité restants, puis validation locale sur le poste Windows) sans démarrer de nouvelle fonctionnalité.


## Mise à jour de passation — décision navigation et risque résiduel session SPA (12 décembre 2026)

- Décision du propriétaire : retenir la navigation dans la même fenêtre par défaut. Chaque entrée conduit à son propre espace dans la SPA ; plusieurs onglets navigateur peuvent être ouverts manuellement et fonctionner indépendamment. Ne pas ouvrir automatiquement un nouvel onglet/fenêtre à chaque clic.
- Contrat UX à respecter : shell (sidebar, topbar, footer) ajusté au viewport et fixe ; pas de défilement global du document ; seul le panneau de contenu défile si nécessaire. Navigation compatible avec historique, actualisation, URL directe et ouverture explicite d'un lien dans un nouvel onglet.
- Revue statique de l'état courant : une seule entrée « Espaces de travail » existe ; aucun routeur ni vues indépendantes. Le shell CSS repose sur `min-height: 100vh`, sans contrainte de hauteur/overflow du viewport. Aucun code UI n'a été modifié pour cette décision.
- **Risque SEC-01 restant côté SPA :** le client OpenAPI n'intercepte pas centralement les 401 ; l'état React des espaces déjà chargés n'est pas explicitement vidé sur `auth.required`. La déconnexion vide uniquement l'onglet courant ; aucune synchronisation inter-onglets n'est présente. Le serveur rejette bien les requêtes après expiration/révocation, mais les données précédemment affichées peuvent rester visibles dans un autre onglet ou dans l'état courant.
- Avant de clôturer SEC-01 globalement : ajouter l'effacement immédiat des données protégées sur 401/expiration, synchroniser logout/expiration entre onglets avec protection contre les événements périmés, et tester idle + absolu + logout + onglets multiples. Ne pas ajouter de heartbeat/polling qui renouvelle artificiellement l'inactivité. Un signal d'activité inter-onglets ne doit découler que d'une requête API authentifiée réellement acceptée par le serveur.
- Run CI #175 (`48986436178`) sur le HEAD documentaire précédent `0e06f3395dbfd360defc4b724d750093ebf03801` : 3/3 jobs réussis — PostgreSQL, Ubuntu, Windows. Ce run ne valide pas les futures corrections SPA.
- Prochaine étape : concevoir le traitement 401 et la synchronisation inter-onglets, puis écrire les tests ciblés avant tout changement de code. La refonte de navigation et l'implémentation des vues restent hors de la passe corrective, hormis le contrat UX enregistré.

PR #3 doit rester ouverte, en brouillon et non fusionnée. `main` reste à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.

## Passation — exigences UX confirmées et audit session SPA (12 décembre 2026)

- PR #3 reste ouverte, en brouillon et non fusionnée. HEAD de départ de cette mise à jour documentaire : `be14bc404fad25488e27a8bbaf1ae44e534fc766`. `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.
- CI run `48988933205` sur le HEAD précédent : **3/3 jobs réussis** — PostgreSQL integration, check Ubuntu et check Windows. Le job Windows ignore l'étape d'audit des dépendances Python selon la condition du workflow ; les autres étapes ont réussi.
- Audit statique confirmé : le serveur expire/révoque correctement les sessions, mais le client OpenAPI n'intercepte pas centralement les réponses 401 ; `App.tsx` ne vide pas explicitement les espaces déjà chargés quand le serveur répond `auth.required`. La déconnexion vide uniquement l'onglet courant et aucun canal de synchronisation entre onglets n'existe. SEC-01 reste donc ouvert côté SPA.
- Le correctif doit effacer les données protégées sur 401, synchroniser révocation/déconnexion entre onglets, et traiter l'expiration côté client sans heartbeat réseau qui renouvelle l'inactivité. Les activités inter-onglets ne doivent être propagées qu'après une requête réellement acceptée par le serveur. Ajouter des tests déterministes et des tests navigateur/multi-onglets adaptés avant clôture.
- Exigences UX confirmées par le propriétaire : navigation dans la même fenêtre par défaut ; onglets multiples ouverts explicitement et indépendants ; shell fixe sans scroll global ; panneaux de données/graphes repliables ; pagination UI ; icônes graphiques réelles (pas d'emojis ni de glyphes Unicode décoratifs) ; filtres, tri, recherche et commandes de visualisation accessibles.
- Écart actuel vérifié : `App.css` utilise `min-height: 100vh` et ne fixe pas le shell au viewport ; seule la navigation Espaces de travail est réelle ; certains symboles sont des glyphes ; aucune bibliothèque d'icônes n'est déclarée dans `web/package.json`. L'API workspaces accepte déjà `limit` et `offset`, mais l'interface n'a pas de pagination.
- Ces exigences UX sont consignées comme backlog de phase interface. Elles ne doivent pas être implémentées dans la passe corrective avant clôture de la stabilisation.
- Prochaine action corrective : concevoir puis implémenter le traitement central des 401 et la synchronisation de session multi-onglets, avec échéance client dérivée de l'état serveur ou stratégie équivalente sans polling/heartbeat ; vérifier les cas d'expiration idle/absolue, logout, concurrence et onglets. Ne pas déclarer SEC-01 clos avant preuve CI et limites explicites.


## Mise à jour de passation — SEC-01 coordination SPA validée par CI (12 décembre 2026)

- HEAD de `chore/stabilization-pass` : `8b63537de1dffbc80132f6d7cc4aba9f3a5a5364`.
- CI #185 (run `48994467617`) : **3/3 jobs réussis** — Ubuntu, Windows et intégration PostgreSQL. Les 18 tests Node frontend passent ; lint, compilation/typecheck, tests Python, packaging et migrations passent également.
- Le client OpenAPI intercepte désormais `auth.required`, et la SPA vide les espaces mémorisés et ferme l'état de session. Les délais idle/absolu fournis par le serveur pilotent un timer local ; le retour d'un onglet au premier plan provoque une vérification d'échéance.
- `BroadcastChannel` synchronise révocation, déconnexion et échéances entre onglets. Les messages sont associés à un identifiant de session ; les messages d'une ancienne session et les 401 retardés d'une ancienne requête ne doivent pas invalider une session plus récente.
- Les réponses API authentifiées dans un autre onglet actualisent l'échéance idle des onglets associés. La limite absolue reste bornée ; aucun heartbeat ni polling réseau n'est ajouté.
- Les tests automatisés couvrent les règles du coordinateur, y compris les messages périmés et les réponses 401 obsolètes. **SEC-01 n'est pas entièrement clôturé** : il reste à ajouter un test de rendu React et un parcours navigateur multi-onglets réel ; le timer frontend est une protection d'affichage, jamais un substitut à l'autorisation backend.
- La PR #3 reste ouverte, en brouillon et non fusionnée. `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.
- Les exigences UX restent dans le backlog séparé : navigation SPA dans la même fenêtre, shell fixe sans scroll global, panneaux repliables, pagination UI et vraies icônes graphiques (pas d'emojis/glyphes décoratifs). Aucun de ces éléments n'a été introduit dans cette correction de sécurité.

**Prochaine étape :** préparer un test navigateur multi-onglets minimal et une vérification de rendu de l'état session fermée, sans ajouter de framework lourd ni démarrer la refonte fonctionnelle.

## Passation — SEC-01, tests de rendu et BroadcastChannel natif validés (12 décembre 2026)

- HEAD de `chore/stabilization-pass` validé : `a0e76e4a7e0e66604c499cad2089b6bef74fbec0`.
- CI #187 (run `48995336520`) : **3/3 jobs réussis** — `check (ubuntu-latest)`, `check (windows-latest)` et `PostgreSQL integration`. Le cycle de migration PostgreSQL a également réussi.
- Un test React de rendu statique vérifie le composant d'alerte de session (rôle `alert`, titre, message).
- Un test utilise deux instances natives Node `BroadcastChannel` et deux coordinateurs pour vérifier la propagation d'une invalidation et l'effacement de la session réceptrice.
- Ces tests sont complémentaires aux tests déterministes existants du coordinateur ; ils ne remplacent pas un parcours navigateur multi-onglets complet.
- **SEC-01 reste partiellement ouvert** jusqu'à un test navigateur réel couvrant au minimum : deux onglets avec la même session, déconnexion dans l'un, invalidation/expiration dans l'autre, réponse 401, effacement des données protégées et comportement au retour au premier plan. Ne pas ajouter de heartbeat/polling.
- PR #3 reste ouverte, en brouillon et non fusionnée ; `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.

**Prochaine action :** préparer un test navigateur minimal sur Chromium avec les dépendances déjà disponibles si possible. Si aucun navigateur/outil de test n'est présent, documenter précisément ce qui manque avant d'ajouter une dépendance. Ne pas commencer la refonte UX pendant cette passe corrective.

## Passation — protocole navigateur SEC-01 préparé (12 décembre 2026)

- HEAD applicatif de référence : `a955116fe403c1afe612a13be3bd29f32edb0971`.
- CI #189 (run `48995944199`) : **3/3 jobs réussis** — Windows, Ubuntu et PostgreSQL.
- Le dépôt ne déclare actuellement ni Playwright ni Puppeteer. Les tests Node/SSR/BroadcastChannel natif ne prouvent pas le comportement de l'application dans deux onglets Chromium/Firefox.
- Ajout du protocole `docs/SEC-01-browser-verification.md` : construction de l'interface, lancement avec une base SQLite temporaire, création d'un espace de test, ouverture de deux onglets, déconnexion dans le premier, vérification de l'effacement dans le second et contrôle d'un 401 côté API.
- **Le protocole n'a pas encore été exécuté.** Ne pas clôturer SEC-01 sur la seule base de la CI.
- Ne pas ajouter Playwright/Puppeteer ni modifier manuellement le lockfile. Si une automatisation est retenue, installer la dépendance avec npm, committer le lockfile généré et ajouter un job navigateur maîtrisé.
- PR #3 reste ouverte, en brouillon et non fusionnée ; `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.

**Prochaine étape :** exécuter le protocole sur le poste Windows dans un répertoire de données temporaire. Après preuve du parcours logout/401, compléter les scénarios idle/absolu et décider si l'automatisation navigateur doit être intégrée à la CI. La refonte UX reste hors de cette passe.


## Passation — conception E2E SEC-01 (12 décembre 2026)

- HEAD de départ : `9f7ddb5e3ebdf0963bdb857654ef08df83a5797f`. PR #3 reste ouverte, en brouillon et non fusionnée ; `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.
- Inspection vérifiée : la CLI démarre l'API sur `127.0.0.1:8000`, migre une base SQLite, initialise `local-owner`, génère le jeton de lancement et appelle `webbrowser.open`. Ce dernier comportement ne doit pas être utilisé comme mécanisme de démarrage dans un runner CI headless.
- Contrats vérifiés : `POST /api/v1/local/session` reçoit `{"token": ...}` et pose le cookie ; `DELETE /api/v1/local/session` révoque ; `GET /api/v1/workspaces` est protégé. Le POST workspace requiert les quatre champs `name`, `description`, `retention_policy`, `settings`.
- Décision proposée : Playwright Test + Chromium seul au départ ; serveur E2E dédié construit avec `create_app`, base SQLite temporaire, propriétaire local et jeton aléatoire fourni au seul processus de test. Servir le bundle Vite de production. Ne jamais afficher le jeton dans les logs ni modifier la CLI utilisateur pour les besoins du test.
- Premier parcours : bootstrap réel, espace affiché, second onglet dans le même contexte, logout du premier, effacement du contenu protégé dans le second et vérification API 401.
- Aucun code ni dépendance Playwright n'a été ajouté. Le `package-lock.json` doit provenir de npm réellement exécuté avec accès au registre ; aucune édition manuelle ou fabrication du lockfile. La CI #190 (run `48996546630`) reste verte 3/3 sur `9f7ddb5`, mais elle ne contient aucun test navigateur.
- SEC-01 reste partiellement ouvert. Les scénarios idle/absolu, retour au premier plan et réponses tardives restent à couvrir après le premier parcours Chromium.

**Prochaine action :** produire le lockfile avec npm, ajouter le serveur E2E isolé et le premier test Playwright, puis vérifier les quatre jobs CI sur le même commit. Ne pas fusionner PR #3 et ne pas modifier `main`.

## Passation — CI #191 verte, conception E2E inchangée (12 décembre 2026)

- HEAD de `chore/stabilization-pass` : `64564d6778bc2a747e80b159bb835716017b8d7c` (`64564d6`).
- CI #191, run `48998219220` : **3/3 jobs réussis** — Ubuntu, Windows et intégration PostgreSQL.
- PR #3 reste ouverte, en brouillon et non fusionnée ; `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.
- Aucun code, package npm ou lockfile Playwright n'a été ajouté. La revue de conception E2E est documentaire uniquement.
- SEC-01 reste partiellement ouvert : pas encore de preuve Chromium multi-onglets. Prochaine étape : rendre possible une installation npm réelle de Playwright, puis créer un serveur E2E isolé utilisant `create_app` et le build Vite de production. Le jeton de lancement doit rester limité au processus de test et ne jamais apparaître dans les logs.

Ne pas fusionner PR #3 ni modifier `main` sans autorisation explicite.


## Passation — dépendance Playwright verrouillée, sans test navigateur (12 décembre 2026)

- HEAD de départ : `5c714f2a54745cf602e33ee04b7beb697205d8c5`, après ajout de `@playwright/test` **1.66.0** dans `web/package.json` et génération npm du `web/package-lock.json`.
- Génération effectuée par npm sur runner GitHub Actions Node 22. Les vérifications de cette étape ont réussi dans le run #2 (`48999757599`) : `npm ci`, `npm audit` (0 vulnérabilité), `npm run lint`, `npm test` et `npm run typecheck`.
- Le lockfile est authentiquement produit par npm ; aucune édition manuelle. Les manifestes doivent encore être validés par la CI standard sur le HEAD final, incluant Windows, Ubuntu et PostgreSQL.
- Aucun test Playwright, navigateur Chromium, serveur E2E ou harness n'est encore livré. **SEC-01 reste partiellement ouvert** ; ne pas présenter cette dépendance comme une preuve de test navigateur.
- Le workflow de préparation temporaire est supprimé après la génération ; la CI permanente ne doit conserver que le job E2E final une fois son architecture validée.

**Prochaine étape :** inspecter le harness de test à ajouter (application FastAPI injectée, SQLite temporaire, build Vite de production, jeton de test non journalisé), puis implémenter un scénario Chromium minimal : deux onglets, logout, effacement des données protégées dans le second et réponse API 401.


## Mise à jour de passation — 12 décembre 2026 (Playwright / SEC-01)

- HEAD de référence avant ajout du harness : `1142eb76f5e12820f198e3266b0248f56c46c06e`; CI #197 (run `48999947697`) : 3/3 jobs standards réussis sur Ubuntu, Windows et PostgreSQL.
- PR #3 reste ouverte, en brouillon et non fusionnée. `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.
- Le premier harness Playwright est ajouté : `scripts/e2e_server.py`, `web/playwright.config.ts`, `web/e2e/session.spec.ts`, script `test:e2e` et job CI `Browser E2E (Chromium)`.
- Le serveur de test utilise une base SQLite temporaire et un propriétaire/jeton isolés ; il sert le bundle Vite de production et n'invoque pas la CLI interactive.
- Scénario attendu : échange du jeton, création d'un espace, deuxième onglet, déconnexion, disparition de l'espace dans le second onglet et réponse API 401.
- **Validation du nouveau harness en attente** : la prochaine CI doit réussir les quatre jobs sur le même commit. Si le job Chromium échoue, corriger à partir des logs avant d'étendre le périmètre.
- SEC-01 demeure partiel jusqu'à preuve Chromium réussie puis couverture des expirations idle/absolue et des réponses tardives. Aucun test manuel sur le poste Windows n'est déclaré effectué.


## Passation — correction locale Playwright (12 décembre 2026)

- Diagnostic CI #198 (`49000710971`) : trois jobs standards réussis ; Browser E2E échoue en attendant le titre « Vos espaces ».
- Cause démontrée par le code i18n : la langue de l'interface suit `navigator.language` ; le contexte Chromium n'imposait pas le français alors que le test utilise des libellés FR.
- Correctif ciblé : `locale: "fr-FR"` dans `web/playwright.config.ts`. Aucun changement de l'authentification/session n'est requis.
- La CI complète sur le nouveau SHA doit confirmer le résultat avant de déclarer le parcours navigateur valide. SEC-01 reste partiellement ouvert.
- PR #3 reste ouverte, en brouillon et non fusionnée ; `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.


## Passation — synchronisation du bootstrap dans le test Chromium (12 décembre 2026)

- HEAD de départ : `9b3c1a6b8ff141d50091210719250c5a72b2739e` ; CI #199 (`49001630116`) : Windows, Ubuntu et PostgreSQL réussis ; Chromium échoue sur `POST /api/v1/workspaces` avec `401` au lieu de `201`.
- Le test attendait seulement le titre « Vos espaces », qui est rendu avant la fin du bootstrap. Il pouvait envoyer sa requête protégée avant que l'échange du jeton soit terminé.
- Le test attend désormais le bouton « Déconnexion », preuve que l'état de session est prêt, puis vérifie la présence et les attributs non secrets du cookie de session (`HttpOnly`, `SameSite=Strict`, `Path=/api/v1`). Le POST précise `credentials: "same-origin"`.
- Aucun affaiblissement ni changement du mécanisme de sécurité de production. `locale: fr-FR` est conservé.
- Correctif en attente de validation CI sur le nouveau SHA ; SEC-01 reste ouvert jusqu'à preuve E2E multi-onglets réussie. PR #3 reste ouverte, en brouillon et non fusionnée ; `main` reste à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.

**Prochaine action :** contrôler les quatre jobs CI du nouveau commit ; si Chromium échoue encore, examiner la trace et les cookies sans affaiblir les contrôles d'accès.

## Passation — synchronisation sur la réponse d'échange (12 décembre 2026)

- HEAD de départ : `5e9a99cad1a7c09b2b5f45ff602020352b478f57` ; CI #200 (`49002876010`) : Windows, Ubuntu et PostgreSQL réussis ; Chromium échoue sur l'attente du bouton « Déconnexion » (élément absent après 5 s). Le log ne prouve pas à lui seul si l'échange du jeton a échoué ou si l'état/libellé UI est en cause.
- Correction du test : attendre la vraie réponse `POST /api/v1/local/session`, exiger HTTP 204, puis attendre le cookie `sensoriq_launch` et vérifier ses attributs non secrets. Le test ne dépend plus d'un libellé traduit pour synchroniser le bootstrap.
- Si le prochain run échoue, le statut HTTP de l'échange localisera immédiatement le problème. Aucun changement du code de sécurité de production.
- SEC-01 reste ouvert jusqu'à réussite du parcours navigateur multi-onglets. PR #3 reste ouverte, en brouillon et non fusionnée ; `main` inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.

**Prochaine action :** contrôler le statut HTTP de l'échange et les quatre jobs sur le nouveau SHA.

## Passation — diagnostic isolé du jeton E2E (12 décembre 2026)

- HEAD de départ : `66fc2e0f86f65f672196b511f76684c6998f913a` ; CI #201 (`49003469535`) : Windows, Ubuntu et PostgreSQL réussis ; Chromium échoue sur l'échange du jeton (`POST /api/v1/local/session`, HTTP 401 au lieu de 204).
- Le journal prouve le statut 401, mais ne départage pas un jeton différent d'un jeton déjà consommé. Le code de production n'a pas été modifié.
- Diagnostic ajouté uniquement au serveur éphémère `scripts/e2e_server.py` : le test demande trois booléens non secrets (jeton du test identique au jeton du serveur, gestionnaire configuré avec ce même jeton, jeton déjà consommé ou non) avant de lancer le navigateur. Aucun jeton ni condensat n'est retourné. La route n'est pas montée par l'application livrée.
- Résultat attendu : le prochain job Chromium permettra d'identifier précisément à quelle étape la valeur ou l'état diverge. Ne pas déclarer SEC-01 corrigé avant réussite du test multi-onglets.
- PR #3 reste ouverte, en brouillon et non fusionnée ; `main` reste à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.

**Prochaine action :** lire les trois booléens du diagnostic dans le nouveau run, puis corriger la cause démontrée.


## Passation — transmission du jeton Playwright corrigée (12 décembre 2026)

- HEAD de départ : `526b95e8d008cc6e9808963102fe3b1d13f333a4`. CI #202 (`49004829903`) : PostgreSQL réussi ; Windows et Ubuntu échouent sur l'ordre des imports Ruff ; Chromium prouve que le jeton lu par le test diffère de celui du serveur (`provided_token_matches_server=false`), alors que le gestionnaire est correctement configuré et que le jeton n'est pas consommé.
- Correction préparée : partage du jeton via un fichier temporaire privé commun au processus de configuration et au worker Playwright ; suppression après le test ; désactivation de la réutilisation d'un serveur existant afin d'éviter un décalage de jeton. Aucun changement du code d'authentification de production.
- Imports de `scripts/e2e_server.py` remis dans l'ordre Ruff.
- La CI doit encore valider ce correctif. Ne pas considérer SEC-01 clos avant succès du parcours Chromium multi-onglets et des quatre jobs sur le même SHA.
- PR #3 reste ouverte, en brouillon et non fusionnée ; `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.


## Passation — nouvelle correction de transmission du jeton E2E (12 décembre 2026)

- HEAD de départ : `7d7b82a3715c839d3f0a8878eaafb0684953bfc7`. CI #204 (`49006085336`) : Windows, Ubuntu et PostgreSQL réussis ; Chromium échoue sur le diagnostic préalable à la navigation. Le worker lit un jeton différent de celui du serveur, tandis que le gestionnaire serveur est correctement configuré et que le jeton n'est pas consommé.
- Le partage par fichier temporaire n'a pas résolu la divergence. Nouveau correctif limité au harness : définir le jeton aléatoire dans `process.env` du runner Playwright ; le worker hérite de cette variable et le serveur reçoit la même valeur via `webServer.env`. Retrait du fichier temporaire.
- Aucun changement de l'authentification, des cookies ou des contrôles de sécurité de production. La route de diagnostic reste uniquement dans le serveur E2E jusqu'à validation.
- CI complète à contrôler sur le nouveau commit. SEC-01 reste ouvert jusqu'au succès Chromium multi-onglets et des quatre jobs sur le même SHA. PR #3 reste ouverte, en brouillon et non fusionnée ; `main` reste à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.


## Passation — jeton E2E généré et fourni par le serveur (12 décembre 2026)

- CI #205 (`49022570435`) sur `e34a8e52124d0b18f7fb8c7243782162d673db01) : Windows, Ubuntu et PostgreSQL réussis ; Chromium échoue encore car le jeton reçu par le test ne correspond pas à celui du serveur. La méthode de transmission par environnement ne règle pas le problème.
- Nouveau choix d'architecture du harness : le serveur E2E génère le jeton aléatoire au démarrage, configure le gestionnaire de session avec cette valeur, puis la fournit au test via une route dédiée `/__e2e/launch-token`. Le test n'a plus de jeton indépendant à synchroniser avec le serveur.
- La route est uniquement enregistrée dans `scripts/e2e_server.py`, serveur de test lié à `127.0.0.1), jamais dans l'application de production. Le diagnostic précédent et le jeton d'environnement sont supprimés. Aucun changement du mécanisme de sécurité de production.
- Contrôler les quatre jobs sur le nouveau SHA ; SEC-01 reste ouvert jusqu'à réussite du test multi-onglets. PR #3 reste ouverte, en brouillon et non fusionnée ; `main` reste à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.


## Passation — actualisation de la liste dans le test Chromium (12 décembre 2026)

- HEAD de départ : `5aa68fe2a08a6bfa863e24d48203c36a3affbdd1`. CI #206 (run `49022882402`) : Windows, Ubuntu et PostgreSQL réussis ; Chromium échoue après le POST de création qui retourne pourtant HTTP 201.
- Cause identifiée dans `web/src/App.tsx` : la liste des espaces est chargée au montage de l'application et stockée dans l'état React. Le test créait l'espace directement par API puis attendait son apparition dans un état d'interface qui n'avait pas été rechargé.
- Correction du test uniquement : recharger la première page après la création API, afin qu'elle relise les espaces avec la session existante, puis ouvrir le deuxième onglet. Le scénario de révocation multi-onglets est conservé.
- Aucun changement de l'authentification ou du code métier de production. PR #3 reste ouverte, en brouillon et non fusionnée ; `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.
- SEC-01 reste ouvert jusqu'à réussite des quatre jobs CI sur un même SHA.


## Passation — verrouillage après invalidation et réponse tardive (12 décembre 2026)

- HEAD de départ : `3324dc3bd9d4e3607622e45587c27a49c22ac7ab`, PR #3 ouverte en brouillon ; `main` inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.
- Analyse du coordinateur : `observeResponse()` pouvait réactiver le coordinateur après une invalidation survenue avant la première réponse portant un identifiant de session. Le test existant ne couvrait que le cas où l'identifiant était déjà connu.
- Correctif ciblé dans `web/src/api/session-coordination.mjs` : après invalidation, les réponses observées dans ce document sont ignorées. La réouverture d'une session exige un nouveau document et son bootstrap explicite.
- Test de régression ajouté dans `web/src/api/session-coordination.test.mjs` : invalidation sans identifiant, puis réponse authentifiée tardive ; aucun identifiant, timer ou message BroadcastChannel ne doit réapparaître.
- `docs/QUALITY_REVIEW.md` actualisé (section 31). Aucun changement au serveur, à l'authentification, aux cookies ou au code métier.
- État CI de ce correctif : en attente de déclenchement et de vérification sur le nouveau SHA. SEC-01 reste partiellement ouvert jusqu'aux tests navigateur complémentaires.
- PR #3 doit rester ouverte, en brouillon et non fusionnée ; ne pas modifier `main`.

**Prochaine action :** vérifier les quatre jobs CI sur le nouveau SHA avant toute autre correction.


## Passation — SEC-01, invalidation avant la première réponse d'un onglet (12 décembre 2026)

- HEAD de départ : f67a31c13de59a0dcfa7e810979b866152df30f5; PR #3 ouverte en brouillon, non fusionnée ; main inchangée à a704fce9daf252b48dc6b8d46466d10d05feb5d3.
- La relecture a révélé une course non couverte : un onglet sans identifiant de session connu ignorait l'invalidation BroadcastChannel envoyée par un autre onglet. Une réponse authentifiée retardée pouvait donc encore établir son état local.
- Correctif limité au coordinateur : un onglet sans identité se ferme à la réception d'une invalidation inter-onglets valide ; une réponse en vol ne peut ensuite pas rétablir sa session. Les messages portant un ancien identifiant restent ignorés par un onglet qui connaît déjà un identifiant différent.
- Tests ajoutés : test unitaire du message reçu avant la première réponse ; scénario Chromium avec troisième onglet et réponse HTTP authentifiée retardée pendant la déconnexion du premier.
- Aucun changement serveur, cookie, route métier, délai de production ou politique d'autorisation.
- CI du nouveau commit à vérifier sur les quatre jobs (Windows, Ubuntu, PostgreSQL, Chromium). SEC-01 reste partiel jusqu'aux scénarios d'expiration idle/absolue et retour au premier plan.
- PR #3 reste ouverte, en brouillon et non fusionnée ; ne pas modifier main.


## Passation — SEC-01, expirations réelles Chromium (12 décembre 2026)

- HEAD de départ : 16bc14a875f01ca35b0aa3dcde9661a940aca924. PR #3 reste ouverte en brouillon et non fusionnée ; main reste inchangée.
- Le serveur E2E peut maintenant émettre une nouvelle session de test par scénario, en réinitialisant son gestionnaire uniquement dans le processus de test local lié à loopback.
- Scénario idle : délai court 8 s, absolu 60 s ; Chromium masque l'onglet, attend au-delà de l'inactivité, le remet au premier plan et vérifie l'invalidation UI + réponse API 401.
- Scénario absolu : délai idle 60 s, absolu 8 s ; vérifie l'invalidation UI + réponse API 401.
- Le scénario E2E par défaut conserve les délais 120 s / 600 s. Les défauts production restent inchangés (1800 s / 43200 s).
- Les tests Chromium nouvellement ajoutés doivent être exécutés et observés avant toute conclusion. SEC-01 reste ouvert jusqu'à CI 4/4.


## Passation — correction du test Chromium headless (12 décembre 2026)

- CI #211 sur 799352f : Ubuntu, PostgreSQL et Windows (au dernier relevé Windows encore en cours) ; Browser E2E en échec sur la seule hypothèse que l'ouverture d'une seconde Page rend la première hidden.
- Logs Chromium : test d'inactivité échoue en 5,4 s avec visibilityState "visible" au lieu de "hidden". Le test durée absolue passe en 8,7 s et le test multi-onglets passe en 0,7 s.
- Le test d'inactivité a été réécrit pour simuler explicitement le cycle de visibilité et le throttling du timer dans le contexte headless. Il vérifie que visibilitychange au retour visible appelle le contrôle d'échéance et provoque l'invalidation.
- Pas de changement du code produit. Vérifier CI 4/4 sur le nouveau SHA avant de continuer SEC-01.


## Passation — assertion de disparition des données protégées (12 décembre 2026)

- CI #212 sur 53ab039 : 4/4 réussis (Windows, Ubuntu, PostgreSQL, Chromium).
- Renforcement des scénarios d'expiration : création d'un espace protégé, rechargement pour vérifier son rendu réel, puis assertion que son titre disparaît après expiration idle/absolue ; l'API doit également répondre 401.
- Le but est de vérifier l'effacement UI des données réelles et non seulement l'affichage d'une alerte.
- Nouveau SHA à valider en CI 4/4. PR #3 reste ouverte en brouillon et non fusionnée ; main inchangée.


## Passation — clôture SEC-01 (12 décembre 2026)

- HEAD de référence : bac62cc9b687916d40c003d1d0aed370240c2203.
- CI #214 : 4/4 réussis sur le même SHA — Windows, Ubuntu, PostgreSQL, Browser E2E Chromium.
- Tests navigateur : idle (cycle hidden/visible et throttling simulés en headless), expiration absolue, révocation multi-onglets avec réponse HTTP retardée. Les scénarios d'expiration vérifient l'affichage d'un espace protégé avant expiration, sa disparition après expiration et le statut API 401.
- SEC-01 est clôturé pour les scénarios d'acceptation testés. Limite explicitement conservée : Chromium headless simule la visibilité et le throttling ; ce n'est pas une validation exhaustive de tous les navigateurs.
- Délais de production inchangés (1800 s idle / 43200 s absolu par défaut). Pas de changement des autorisations serveur.
- PR #3 reste ouverte en brouillon, non fusionnée. main reste à a704fce9daf252b48dc6b8d46466d10d05feb5d3.
- Prochaine priorité d'audit : revue accessibilité clavier/focus/lecteur d'écran et responsive, puis contrôle packaging wheel en environnement propre et matrice performance Parquet/DuckDB (ces sujets restent ouverts séparément).


## Passation — première correction WEB-A11Y (12 décembre 2026)

- Défaut identifié : en viewport mobile, le texte des boutons .theme-button est masqué. Le bouton Déconnexion devenait vide visuellement, car il ne possédait pas d'icône.
- Correction sur App.tsx / App.css : icônes SVG pour déconnexion, thème, navigation et espaces ; noms accessibles aria-label et title pour les boutons icon-only.
- Test E2E ajouté à 320 px : boutons et icônes visibles, pas de scroll horizontal, lien skip-to-content premier focus clavier, focus main-content après activation.
- Validation CI requise sur le nouveau SHA. L'audit lecteur d'écran, navigation complète et responsive aux autres breakpoints reste ouvert.


## Passation — parcours clavier et seuils responsive

- La correction mobile initiale a passé CI #216 (4/4).
- Le test E2E accessibilité est étendu pour vérifier la séquence clavier inverse (main → thème → déconnexion → EN → FR → navigation → marque) et le focus visible.
- Le débordement horizontal est contrôlé à 9 largeurs de 320 à 1280 px, avec les seuils CSS de 520/800 px inclus.
- CI requise sur le nouveau commit. Lecteur d'écran et audit manuel restent ouverts.


## Passation — correction du breakpoint 521 px

- CI #217 : échec ciblé du test responsive à 521 px ; les tests session et le parcours clavier restent réussis.
- Cause : les boutons revenaient en libellés complets juste après 520 px alors que la sidebar restait compacte jusqu'à 800 px.
- Correction : boutons icon-only à toute largeur <= 800 px, avec SVG, aria-label et title accessibles. La matrice de test continue de couvrir les seuils 520/521 et 800/801.
- CI 4/4 requise sur le nouveau commit.


## Validation — correction responsive 521 px

- Commit dc510bf5b4a26c3a389d4ec08852c9ea457186e6, CI #218 : 4/4 réussis.
- Les quatre tests Chromium réussissent ; le test accessibilité couvre neuf largeurs et le parcours clavier. Le correctif compact des boutons jusqu'à 800 px supprime le débordement mesuré à 521 px.
- Restent à faire : test manuel lecteur d'écran, navigation clavier complète de toutes les vues futures et vérification sur appareils physiques.


## Passation — PKG-01, contrôle des ressources frontend de la roue

- CI #219 sur 0a7615a : 4/4 réussis (Windows, Ubuntu, PostgreSQL, Chromium).
- Lacune identifiée dans scripts/package_smoke.py : le test installait la roue et vérifiait index.html, mais ne contrôlait pas la composition create_app ni les assets JS/CSS montés.
- Smoke test renforcé : créer le MetadataStore depuis le package installé, instancier create_app, vérifier web_available, les routes / et /assets, puis les fichiers .js et .css.
- Validation CI requise. Aucun changement de code applicatif de production.


## Validation — PKG-01, roue installée et ressources frontend

- Commit f35eee512ae3e37087491dc27ab674a54e2371ce, CI #220 : 4/4 réussis.
- Le smoke test isolé fonctionne sur Windows et Ubuntu et vérifie désormais l'instanciation de create_app, le montage des routes racine/assets et les fichiers frontend JS/CSS depuis la roue installée.
- PKG-01 est clôturé pour ce périmètre ; démarrage serveur réel et packaging de déploiement restent des tâches distinctes.


## Passation — noms accessibles des boutons de langue

- Les boutons FR/EN gardent leur apparence, mais exposent désormais les noms localisés Français/Anglais (French/English en anglais) via aria-label.
- Le test vérifie les noms, aria-pressed et la navigation clavier.
- CI à vérifier sur le nouveau commit. Aucun changement métier.


## Validation — noms accessibles des langues

- CI #222 sur 14f87d5aad8e81650d238b1ef632dc0d9c08aef5 : 4/4 réussis.
- Les noms accessibles Français/Anglais et les états aria-pressed passent dans Chromium ; navigation clavier toujours verte.


## Passation — test de bascule de langue accessible

- Le test Chromium accessibilité vérifie maintenant la bascule Français → English → Français, les noms accessibles, aria-pressed, le titre traduit et l'attribut html lang.
- Le test couvre ainsi le changement de langue, pas seulement l'état initial.
- Vérifier CI sur le nouveau SHA.


## Passation — correction assertion titre anglais

- CI #224 : seul le test d'accessibilité de langue a échoué sur un sélecteur de titre ambigu (plusieurs headings contenaient "Workspaces").
- Le sélecteur vise désormais le h1 exact. Pas de changement applicatif.
- Nouvelle CI à vérifier avant de poursuivre.


## Validation — test de bascule de langue

- CI #225 sur 5b66fcefdbcbef5eebd598e550ab5ce4b4db5eda : 4/4 réussis.
- Le test Chromium confirme la bascule Français → English → Français et la mise à jour des noms accessibles et de l'attribut lang.


## Passation — tests contrastes et tailles des cibles

- CI #226 sur 8e7e246 : 4/4 réussis.
- Les tests WCAG vérifient maintenant le texte principal, les focus rings sur les surfaces accentuées et l'icône d'erreur ; le test mobile mesure les cibles interactives réelles (>= 24 × 24 CSS px).
- Ratios de référence calculés : icône d'erreur 4,75:1 ; focus clair/accent-soft 5,28:1 ; focus sombre/accent-soft 5,60:1.
- CI à vérifier sur le prochain SHA. Audit lecteur d'écran manuel reste à faire.


## Validation — extension des contrôles WCAG

- CI #227 sur ce6cb8d76bc4babab1bfebccbe866fdfda15d6ce : 4/4 réussis.
- Tests de contraste étendus au texte principal, focus ring sur accent-soft et icône d'erreur ; contrôles E2E des cibles interactives >= 24 × 24 px.
- Les quatre tests Chromium passent.


## Passation — revue complémentaire DB-01

- Revue du store SQLAlchemy et de ses tests : atomicité espace/audit, conflits concurrents SQLite/PostgreSQL, huit ajouts audit concurrents, timeout SQLite 5 s et rollback sans données partielles sont couverts.
- Pas de correction supplémentaire justifiée par les éléments inspectés.
- Restent à prévoir avant déploiement : stress multi-processus prolongé, crash/reprise, sauvegarde/restauration et indisponibilité PostgreSQL longue.
- CI #228 sur 2d7b701 : 4/4 réussis.


## Passation — revue benchmark S1 / ADR-005 / ADR-006

- Le spike S1 est reproductible : seed fixe, 19 cas, validation schéma/données, rapport JSON atomique, fichiers temporaires hors dépôt et garde-fous espace disque/mémoire.
- ADR-005/006 acceptées pour faisabilité S1. Le rapport reste une seule répétition sur un poste Windows avec données synthétiques ; pas de garantie de performance générale.
- À faire avant les objectifs de production : 3–5 répétitions, médiane/dispersion, Linux, données réelles, mesures froides/chaudes. Le cas 10 M × 100 dépasse 30 s pour SUMMARIZE (40,44 s), hors cible définie 10 M × 10.
- Aucun correctif immédiat. CI #229 sur b14ed027 : 4/4 réussis.


## Passation — WEB-A11Y, libellé local accessible et titre de navigation (12 décembre 2026)

- HEAD de départ : `fce16f64003c9a57fb52ccdf07b60d23581e5ec2`. CI #230 : 4/4 réussis (Windows, Ubuntu, PostgreSQL, Chromium).
- Défauts confirmés dans la revue responsive : « Mode local » était masqué par `display:none` à 800 px et moins ; le lien actif « Espaces » ne fournissait pas de `title`.
- Correctif limité à `web/src/App.tsx`, `web/src/App.css` et `web/e2e/accessibility.spec.ts` : texte local conservé dans l'arbre d'accessibilité avec masquage visuel accessible ; titre du lien synchronisé avec la langue active ; assertions aux six largeurs compactes et après bascule FR/EN.
- `docs/QUALITY_REVIEW.md` et `docs/HANDOFF.md` actualisés. Aucun changement du backend, des sessions ou des règles de sécurité.
- La CI du commit correctif reste à vérifier sur le SHA exact. PR #3 doit rester ouverte, en brouillon et non fusionnée ; `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.

**Prochaine action :** vérifier les quatre jobs CI sur le nouveau SHA avant de poursuivre l'audit.


## Passation — assertion CSS du libellé local (12 décembre 2026)

- CI #231 sur `22cdd5d33f012a121470639192bf44f9737b490a` : Windows, Ubuntu et PostgreSQL réussis ; seul Browser E2E échoue.
- Cause exacte : le test exigeait `display: inline` pour le `span.local-mode-label`, mais Chromium calcule `display: block`. Le journal confirme que le libellé est présent dans le DOM ; le test n'atteint pas encore les assertions suivantes.
- Correction limitée au test : attente de `display: block`, conservation du contrôle `position: absolute` et des vérifications du titre FR/EN. Aucun changement du style, de l'application, des sessions ou de la sécurité.
- CI du correctif à vérifier sur les quatre jobs du nouveau SHA. PR #3 reste ouverte en brouillon, non fusionnée ; `main` reste à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.

**Prochaine action :** contrôler les quatre jobs CI sur le nouveau SHA.


## Passation — source unique de version Python CI (12 décembre 2026)

- CI #232 sur `7cf45f4e76d2599b539ae446947f2df94fa8d631` : 4/4 réussis (Windows, Ubuntu, PostgreSQL, Browser E2E Chromium).
- La revue a détecté une divergence : Windows utilisait Python 3.12.10, alors que `.python-version` et les autres jobs indiquaient 3.12.16.
- Le workflow est ajusté pour lire `.python-version` dans les quatre jobs via `python-version-file`. Aucun changement de code applicatif, de dépendances ou de contrainte de compatibilité Python.
- La nouvelle CI doit confirmer la correction sur son propre SHA. PR #3 reste ouverte, en brouillon et non fusionnée ; `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.
- Prochaine revue après CI : rapport de couverture TEST-01 et inspection des risques non couverts ; l'audit lecteur d'écran réel et appareils physiques reste à programmer.


## Passation — correction de disponibilité Python sur Windows (13 décembre 2026)

- HEAD de départ : `0546d0787c23d3bf16010c6a448f540fb1c0686c`. CI #233 : Ubuntu, PostgreSQL et Chromium réussis ; Windows échoue dès `actions/setup-python`, avant toute installation ou exécution des tests.
- Cause vérifiée dans les logs : Python 3.12.16 x64 n'est pas disponible dans le runner GitHub `windows-2025`. Le job Windows avait déjà utilisé Python 3.12.10 avec succès dans la CI #232.
- Correction ciblée : `.python-version` est ramené à `3.12.10`. Les quatre jobs continuent d'utiliser `python-version-file: .python-version` ; la version est donc commune aux quatre environnements.
- Aucun changement du code métier, de la sécurité, des tests, des dépendances ni de la contrainte Python du projet. `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3` ; PR #3 reste ouverte, en brouillon et non fusionnée.
- La CI du nouveau SHA doit être vérifiée avant de considérer ce correctif comme validé.


## Passation — sélection Python compatible avec les runners (13 décembre 2026)

- CI #234 sur `05ca33040ddc81db9d9a58d892a09133c6a0cf15` : Windows passe ; Ubuntu, PostgreSQL et Chromium échouent avant les tests car Python 3.12.10 x64 n'est pas disponible sur Ubuntu 26.04.
- Diagnostic combiné des CI #233 et #234 : 3.12.16 n'était pas disponible sur Windows 2025 ; 3.12.10 n'est pas disponible sur Ubuntu 26.04. Le problème vient du patch exact imposé, pas des tests.
- Correctif ciblé : `.python-version` devient `3.12`. Les quatre jobs conservent `python-version-file`, donc utilisent tous la série Python 3.12 et laissent `actions/setup-python` sélectionner un patch disponible sur chaque image runner.
- Les patch versions peuvent différer entre OS ; c'est volontaire pour assurer la disponibilité sur les images gérées par GitHub. Aucun changement du code applicatif, des tests, des dépendances ou de la contrainte Python du projet.
- Vérifier les quatre jobs sur le nouveau SHA. PR #3 reste ouverte, en brouillon et non fusionnée ; `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.


## Passation — TEST-01, couverture des conversions SQL portables (13 décembre 2026)

- CI #235 valide le HEAD `767d205f7cd10e6f3a94093cda170e64da1a784b` : Windows, Ubuntu, PostgreSQL et Chromium réussissent (4/4).
- Le job Ubuntu affiche 90 % de couverture Python (branches incluses), 64 tests réussis et 4 ignorés car l'URL PostgreSQL n'est pas configurée dans ce job ; le job PostgreSQL dédié passe séparément.
- Aucun artefact de couverture n'est attaché au run #235 ; le rapport est uniquement visible dans les logs.
- La revue identifie `src/sensoriq/adapters/db_types.py` comme priorité de test (74 %) en raison des conversions UUID, datetime UTC et JSON entre SQLite/PostgreSQL.
- Ajout ciblé : tests unitaires des branches de conversion et des entrées invalides de ces trois types dans `tests/unit/test_db_types.py`, sans toucher au code de production. Le commit et la CI doivent être vérifiés avant clôture.
- PR #3 reste ouverte, en brouillon et non fusionnée ; `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.


## Passation — correction Ruff PT011 dans le test JSON (13 décembre 2026)

- HEAD de départ : `111ae52861400e7498adb079cfb10de8926fb6a0`, PR #3 ouverte en brouillon et non fusionnée ; `main` reste à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.
- CI #236 (run `49040094763`) : PostgreSQL et Chromium réussissent ; Windows et Ubuntu échouent au lint Ruff, tous deux sur PT011 dans `tests/unit/test_db_types.py`, ligne de l'assertion `pytest.raises(ValueError)` trop large.
- Vérification de la source : `JSONDocument.process_bind_param` utilise `json.dumps(..., allow_nan=False)`. Le test cible maintenant le message précis `Out of range float values are not JSON compliant`.
- Modification limitée à l'assertion de test ; mise à jour de `QUALITY_REVIEW.md` et de cette passation. Aucun code de production, règle de sécurité, migration ou dépendance modifié.
- Vérifier les quatre jobs CI sur le nouveau SHA. Ne pas fusionner la PR et ne pas modifier `main`.


## Passation — correction Mypy strict des tests SQL (13 décembre 2026)

- HEAD de départ vérifié : `4311a33e5409d3246a46affbfe3584c30cb0674a`. PR #3 ouverte en brouillon, non fusionnée ; `main` inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.
- CI #237 (run `49041879608`) : PostgreSQL et Browser E2E Chromium réussissent ; Ubuntu et Windows échouent à Mypy après réussite de Ruff. Les cinq diagnostics sont identiques sur les deux plateformes et tous localisés dans `tests/unit/test_db_types.py`.
- Cause 1 : les stubs SQLAlchemy exposent `sqlite.dialect()` comme un appel non typé. Remplacement par un helper utilisant `create_engine("sqlite://").dialect`, API typée sans ouvrir de connexion ; le moteur est explicitement libéré.
- Cause 2 : Mypy infère un type trop étroit/incompatible pour le dictionnaire JSON hétérogène. Annotation explicite `dict[str, object]` ajoutée au document de test.
- Aucun changement de `src/`, aucune modification de `mypy strict`, aucun `type: ignore`, aucune dépendance ni migration touchée. Le correctif reste à valider par la CI du nouveau SHA.
- PR #3 doit rester ouverte, en brouillon et non fusionnée ; ne pas modifier `main`.


## Passation — correction Ruff RUF002 après CI #238 (13 décembre 2026)

- HEAD examiné : `d388975f75b78556ee3925099a8058e456faa95d`. PR #3 toujours ouverte, en brouillon, non fusionnée ; `main` inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.
- Run CI #238 : `49042444042`, conclusion `failure`. Windows et Ubuntu échouent à l'étape Ruff sur RUF002 dans la docstring de `_sqlite_dialect` ; les deux jobs s'arrêtent avant Mypy. L'étape `Types` est marquée `skipped`, pas `failure`.
- Cause : caractère apostrophe typographique U+2019 dans `l’API`. Remplacé par l'apostrophe ASCII dans la docstring uniquement.
- Le code de production, la configuration Mypy/Ruff, les dépendances et les migrations ne sont pas modifiés. Le correctif de typage précédent n'est pas encore validé par Mypy sur ce SHA puisque Mypy n'a pas été exécuté.
- PostgreSQL et Chromium ont réussi sur CI #238 ; les étapes précédant Ruff sur Windows et Ubuntu, y compris build de roue et smoke test, ont réussi.
- Revalider les quatre jobs et vérifier que Mypy et pytest s'exécutent réellement. Garder la PR #3 en brouillon et ne pas modifier `main`.


## Passation — correction Mypy de la fabrique PostgreSQL (13 décembre 2026)

- HEAD de départ vérifié : `5f37ef99441e006861342644ceebd7f800dd1e4d`. CI #239 (run `49042708681`) terminée en échec : PostgreSQL et Chromium réussissent ; Windows et Ubuntu échouent à l'étape Mypy.
- Cause exacte dans les deux logs : trois appels `postgresql.dialect()` dans `tests/unit/test_db_types.py`, diagnostics `no-untyped-call` aux lignes 27, 44 et 68. Ruff passe ; Mypy a bien été exécuté.
- Le correctif est limité au test : ajout d'un helper `_postgresql_dialect() -> Dialect` et typage de la fabrique avec `cast(Callable[[], Dialect], postgresql.dialect)`. Les trois appels utilisent désormais le helper.
- Les corrections SQLite/JSON précédentes restent en place. Aucun code de production, configuration Mypy/Ruff, dépendance, migration ou règle de sécurité n'est modifié.
- PR #3 doit rester ouverte, en brouillon et non fusionnée ; `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.
- Résultat Mypy et tests de cette correction non encore confirmé : vérifier les quatre jobs CI sur le nouveau SHA avant toute clôture de TEST-01 ou poursuite.


## Mise à jour — helper PostgreSQL poussé sur la branche (13 décembre 2026)

- Commit de correction : `236d3d4d7bf2a5a3378326512d74c47532979bfa`. Les trois appels non typés sont remplacés par `_postgresql_dialect()`, qui caste la fabrique en `Callable[[], Dialect]`.
- Import `cast` ajouté depuis `typing` et imports standards ordonnés selon Ruff.
- À la dernière vérification, aucun run CI associé à ce SHA n'était encore retourné par l'API ; ne pas annoncer de validation avant d'obtenir le run et ses quatre conclusions.

## Passation — CI #242 verte et revue ciblée du gestionnaire de sessions (13 décembre 2026)

- HEAD validé : `d4f3cd40c83cb41bf570ff402249715b93b77d8e`. CI #242, run `49043831746`, réussit sur les quatre jobs : Windows, Ubuntu, intégration PostgreSQL et Browser E2E Chromium. Ruff, Mypy strict, tests Python/couverture, build frontend, build de roue et smoke test de package passent.
- Couverture Ubuntu : 93 % (branches incluses), 1 009 instructions, 56 manquantes, 188 branches et 28 partielles. `adapters/db_types.py` atteint 100 %. Le rapport est dans les logs ; aucun artefact n'est attaché.
- Revue suivante : `api/session_manager.py` (87 %). Les chemins à tester sont les jetons de lancement absent/incorrect/non ASCII, les jetons de session inconnus/non ASCII, l'expiration observée par `status()` et la révocation d'une valeur non ASCII.
- Un ajout limité à `tests/unit/test_local_sessions.py` est préparé pour couvrir ces chemins. Il ne modifie pas le code de production, les délais, l'authentification ou les dépendances ; CI du nouveau SHA requise avant validation.
- `adapters/logging.py` (85 %) et `cli/main.py` (87 %) restent à examiner ensuite selon les risques. TEST-01 reste ouvert ; ne pas adopter de seuil de couverture arbitraire.
- PR #3 reste ouverte, en brouillon et non fusionnée ; `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.

## Suivi CI #243 — échec Ruff Format et correction (13 décembre 2026)

- Run `49044410553`, HEAD `c5711940b8db3184495d6327f057e7caf1f2045a` : Windows et Ubuntu échouent à l'étape Format sur `tests/unit/test_local_sessions.py` (espacement de lignes autour de la ligne 148). PostgreSQL et Chromium réussissent.
- Les tests Python et Mypy n'ont pas été exécutés sur les jobs Windows/Ubuntu après l'arrêt précoce à Format ; les nouveaux tests restent donc non validés.
- Correction préparée : une ligne vide supplémentaire entre deux fonctions. Aucun changement fonctionnel.
- Vérifier le nouveau run sur le HEAD correctif ; PR #3 reste ouverte/draft/non fusionnée et `main` inchangée.


## Passation — CI #244 verte et revue du filtrage des journaux (13 décembre 2026)

- HEAD validé : `d64001c8ed9039d9c33fd6285be06c99eb08b0b0`. CI #244, run `49044709069`, réussit sur les quatre jobs : Windows, Ubuntu, PostgreSQL et Browser E2E Chromium.
- Windows et Ubuntu exécutent effectivement Ruff Format, Ruff, Mypy strict, contrats d'architecture et pytest/couverture. Résultat pytest : 72 passed, 4 skipped sur chaque plateforme ; les quatre cas nécessitant PostgreSQL sont exercés dans le job PostgreSQL dédié, qui réussit.
- Couverture Ubuntu : 94 % (branches incluses), 1 009 instructions, 49 manquantes, 188 branches et 22 partielles. `api/session_manager.py` atteint 100 %.
- Revue statique de `src/sensoriq/adapters/logging.py` (85 %) : le masquage récursif traite déjà les mappings, listes et tuples ; aucune anomalie de production démontrée. Les branches tuple et rendu console n'étaient pas directement testées.
- Ajout ciblé dans `tests/unit/test_logging.py` : vérification du masquage d'un secret dans un mapping contenu dans un tuple, de la non-mutation des données d'origine et du masquage des secrets inline avec le rendu console.
- Les nouveaux tests et la mise à jour documentaire sont postérieurs à CI #244 et doivent être validés sur le prochain SHA. Aucun changement de code de production, de configuration, de dépendance ou de règle de sécurité.
- PR #3 reste ouverte, en brouillon et non fusionnée ; `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.

## Passation — revue CLI et tests des chemins d'échec (13 décembre 2026)

- HEAD de départ : `31c21ab8bf2c94312fd80e477d06672de9b58b8e`. PR #3 ouverte en brouillon, non fusionnée ; `main` inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.
- Revue de `src/sensoriq/cli/main.py` : flux `info`/ `serve`, migrations Alembic, SQLite local, propriétaire local, écoute loopback et ouverture du navigateur examinés. Aucun défaut de production confirmé ; aucun code applicatif modifié.
- Ajout dans `tests/unit/test_cli.py` de deux tests : arrêt du serveur avant son état `started` (retour attendu `server.startup_failed`) et échec de `webbrowser.open` (retour attendu `server.browser_open_failed`, serveur arrêté).
- Les tests et les deux fiches d'audit doivent être validés par la CI sur le nouveau SHA ; ne pas considérer la revue CLI clôturée avant cette validation.

## Passation — tests des erreurs du chargeur de configuration (13 décembre 2026)

- HEAD de départ : `2a5eff0d9658b0a4ee30afbd912bf6e0a13e28cb`, validé par CI #247 (4/4 jobs). PR #3 ouverte en brouillon, non fusionnée ; `main` inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.
- Revue de `src/sensoriq/adapters/settings_loader.py` et de ses tests : couverture 91 % ; la priorité des sources et plusieurs rejets de configuration sont déjà protégés.
- Trois tests ajoutés : PermissionError à la lecture TOML avec code stable `settings.config_unreadable`, valeur `SENSORIQ_LOG_LEVEL=TRACE` rejetée avec source environnement, et surcharge CLI inconnue rejetée avec source ligne de commande.
- Aucun changement du code de production, des priorités, des dépendances ni de la sécurité. Vérifier les quatre jobs CI sur le nouveau SHA avant clôture.


## Passation — correction Ruff Format du chargeur de configuration (13 décembre 2026)

- CI #248, run `49047352157`, sur le HEAD `578177b76141aa3514b6371ea336cb79a5aacdca` : Windows et Ubuntu échouent à Ruff Format. Cause identique sur les deux runners : une ligne vide manquante avant `test_unreadable_config_file_has_stable_error` dans `tests/unit/test_settings_loader.py`.
- PostgreSQL et Browser E2E Chromium réussissent. Les étapes Ruff, Mypy et pytest/couverture n'ont pas été atteintes sur Windows/Ubuntu ; les trois nouveaux tests du chargeur ne sont donc pas encore validés.
- Correction limitée au formatage du fichier de tests. Aucun changement du code de production, des assertions, des règles de configuration, des dépendances ou de la sécurité.
- Correctif poussé sur la branche de stabilisation ; vérifier la CI sur le nouveau SHA exact. PR #3 reste ouverte, en brouillon et non fusionnée ; `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.


## Passation — revue des erreurs API et des expirations à la frontière d'authentification (13 décembre 2026)

- HEAD de départ validé : `7f230e6289aa1212787aa6406d9769373d3191e2`, CI #249 verte 4/4 (Windows, Ubuntu, PostgreSQL, Chromium). Windows et Ubuntu exécutent Ruff Format, Ruff, Mypy strict et pytest : 79 réussis, 4 ignorés ; couverture globale 96 %, `settings_loader.py` 100 %.
- Revue de `api/app.py`, `api/problems.py`, `api/dependencies.py`, `api/workspaces.py` et `api/local_session.py` ainsi que des tests d'intégration/sécurité. Les principaux contrats d'erreur sont déjà protégés ; aucun défaut de production confirmé.
- Deux tests ajoutés dans `tests/integration/test_api.py` : HTTPException 418 vérifiant le code générique RFC 9457 et la conservation des en-têtes ; statut de session devenu indisponible entre `authenticate()` et `status()`, qui doit rester refusé en 401.
- Aucun changement du code de production, de l'authentification, des délais, des en-têtes, des dépendances ou des migrations. Ces tests sont en attente de validation CI sur le nouveau SHA.
- PR #3 reste ouverte, en brouillon et non fusionnée ; `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.


## Passation — correction Ruff Format des tests API (13 décembre 2026)

- CI #250 sur `381b5dd7824536e86cc8bddec3818a9da83ce9ff` : Ubuntu échoue à Ruff Format à cause d'une ligne vide excédentaire avant le test HTTP 418 dans `tests/integration/test_api.py`. Le job PostgreSQL réussit ; Windows et Chromium étaient encore en cours lors de l'inspection.
- Correctif strictement cosmétique : réduction à deux lignes vides entre fonctions. Aucun changement fonctionnel ou production.
- Vérifier les quatre jobs sur le nouveau SHA avant de poursuivre les tests API.


## Passation — revue des gardes Host/Origin (13 décembre 2026)

- Point de départ : HEAD `214ebb3efe3db56c4268ba721680401cb9df80db`, CI #251 verte 4/4 (Windows, Ubuntu, PostgreSQL, Chromium). PR #3 reste ouverte, en brouillon et non fusionnée ; `main` reste à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.
- Revue de `_local_authority`, `_origin_authority` et du middleware local : aucun défaut de production confirmé. Les règles actuelles restreignent l'autorité à localhost/127.0.0.1 et au port 8000, et rejettent les origines non concordantes.
- Tests ajoutés dans `tests/security/test_api_identity.py` pour ports non autorisés, userinfo, chemin/query dans Host, schéma/port/userinfo/chemin/query et origine `null`. Vérification des security headers et correlation ID sur les refus.
- Changement limité aux tests et aux documents de revue. Le nouveau SHA doit passer les quatre jobs avant validation.
- Prochaine étape : tester les bornes de validation des métadonnées JSON et le chemin de précontrôle Content-Length du middleware, sans modifier la production sans défaut reproduit.


## Passation — limites des métadonnées JSON et Content-Length (13 décembre 2026)

- CI #252, run `49049279806`, valide le HEAD `7b83f3a62fdf2864669d53c06bea45fc7ddc52e9` sur les quatre jobs : Windows, Ubuntu, PostgreSQL Integration et Browser E2E Chromium.
- Revue de `WorkspaceCreate.validate_metadata_bounds` : comportement de rejet des valeurs non finies et limite de 4 096 nœuds déjà présents dans le code ; les tests ne prouvaient pas explicitement ces frontières.
- Tests ajoutés dans `tests/integration/test_api.py` pour NaN, +Infinity, -Infinity, l'acceptation de 4 096 nœuds et le rejet de 4 097.
- Test ASGI direct ajouté pour confirmer qu'un `Content-Length` supérieur à la limite entraîne 413 sans lire le corps ni appeler la route. Le contrôle du flux streaming existant reste inchangé.
- Aucun changement de production ou de configuration. Ces tests et la présente passation doivent être validés par Ruff, Mypy, pytest et les quatre jobs CI sur le nouveau SHA.
- PR #3 reste ouverte, en brouillon et non fusionnée ; `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.


### Ajustement après CI #253 (13 décembre 2026)

- CI #253 / run `49049594409` : 3 cas non finis échouaient avant l'appel HTTP, car `TestClient.post(json=...)` ne peut pas encoder NaN/Infinity. Le test a été corrigé pour transmettre les tokens JSON bruts avec `content=` et `Content-Type: application/json`.
- Reformatage Ruff d'une expression `next(...)` dans le test ASGI.
- Aucun code de production modifié. Vérifier les quatre jobs CI sur le nouveau HEAD avant de continuer.


## Passation — test de récupération après échec transactionnel (13 décembre 2026)

- Dernier HEAD validé avant ce test : `c4e59f1ec32b56eb4a53ed78f564fb3369c9537d`, CI #256 (run `49051914458`) verte 4/4 : Windows, Ubuntu, PostgreSQL Integration et Browser E2E Chromium.
- La revue de `SQLAlchemyMetadataStore._write_session` et des tests d'atomicité montre que le rollback des écritures espace + audit est déjà testé sur SQLite et PostgreSQL. Les cas couverts incluent l'événement d'audit en conflit, le propriétaire absent et le nom d'espace dupliqué.
- Ajout d'une assertion de récupération dans le helper partagé : après les échecs transactionnels, une nouvelle création valide doit persister à la fois l'espace et son événement d'audit. Cela teste le réemploi du même store après rollback sur les deux moteurs.
- Changement limité à `tests/integration/test_metadata_store.py` et aux deux fiches d'audit. Aucun code de production, migration, dépendance ou réglage de transaction modifié.
- La CI du nouveau SHA doit être vérifiée sur les quatre jobs avant de clôturer ce point. PR #3 reste ouverte, en brouillon et non fusionnée ; `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.


### Correction CI #257 — formatage Ruff (13 décembre 2026)

- CI #257 / run `49052412658` : Windows et Ubuntu échouent sur la seule étape `Format`, dans la même assertion de `tests/integration/test_metadata_store.py`. Ruff demande une disposition différente de l'assertion de comparaison des identifiants.
- PostgreSQL Integration et Browser E2E Chromium réussissent. Les étapes Ruff check, Mypy, architecture et pytest sont ignorées après l'échec Format ; elles ne sont donc pas encore validées sur ce commit.
- Correctif limité au formatage de l'assertion, sans changement de test attendu ni de code de production.
- Nouveau run CI requis sur le commit correctif. PR #3 reste ouverte, en brouillon et non fusionnée ; `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.


## Passation — CI #258 verte et prochaine revue SEC-01 (13 décembre 2026)

- HEAD validé : `4fa9381471d84062c8649119ff2db6abf8810cac`, CI #258 / run `49052769733` : 4/4 jobs réussis (Windows, Ubuntu, PostgreSQL Integration, Browser E2E Chromium).
- Windows et Ubuntu passent Format, Ruff, Mypy strict, contrats d'architecture, pytest/couverture, build web, build de roue et smoke test de la distribution. PostgreSQL exécute les tests d'intégration et le cycle de migration. Chromium exécute 4 tests E2E réussis : accessibilité clavier/mobile, expiration idle au retour d'un onglet, expiration absolue et révocation multi-onglets.
- Ubuntu : 97 passed, 4 skipped (tests PostgreSQL absents de ce job), couverture globale 96 % ; aucun seuil arbitraire ajouté.
- Le scénario de récupération du store après rollback est validé sur SQLite et PostgreSQL ; point clôturé dans le périmètre testé.
- Revue suivante : SEC-01. Le code frontend possède un intercepteur qui invalide la session sur un 401 RFC 9457 `auth.required`, puis l'événement React vide la liste des espaces. Les tests de coordination et d'expiration sont présents ; toutefois, le test E2E qui observe un 401 utilise `fetch` natif, pas le client `openapi-fetch`. Ajouter un test ciblé de l'intercepteur avant de clôturer SEC-01 globalement. Ne modifier la production que si un défaut est reproduit.
- PR #3 reste ouverte, en brouillon et non fusionnée ; `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.



## Passation — test E2E de l'intercepteur HTTP 401 (13 décembre 2026)

- HEAD de départ : `b288573cc5b446211ca9f8cfd6388fa0f1760200`, CI #259 validée 4/4.
- Ajout dans `web/e2e/session.spec.ts` d'un parcours qui crée et affiche un espace, révoque la session locale côté serveur, puis recharge l'application. Le GET des espaces est alors exécuté par l'application via `openapi-fetch` et doit recevoir HTTP 401 `auth.required`.
- Assertions : l'application affiche l'état déconnecté, retire l'espace protégé et masque le bouton de déconnexion. Ce test couvre directement `web/src/api/client.ts` et l'invalidation d'état React, contrairement au contrôle 401 précédent réalisé avec `fetch` natif.
- Seul un test E2E et les deux fiches documentaires sont modifiés ; aucun code de production, dépendance, configuration ou schéma API touché.
- Test en attente : vérifier les quatre jobs CI sur le nouveau HEAD, notamment Browser E2E Chromium. Ne pas clôturer SEC-01 avant réussite.
- PR #3 reste ouverte, en brouillon et non fusionnée ; `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.


## Passation — SEC-01 clôturé après CI #261 (13 décembre 2026)

- HEAD validé : `5e54401f11165d6a0ddeb93c2801d846559bb30d`, CI #261 / run `49089159118` verte 4/4 : Windows, Ubuntu, PostgreSQL Integration et Browser E2E Chromium.
- Le test E2E ajouté dans `web/e2e/session.spec.ts` prouve qu'un HTTP 401 `auth.required` reçu par `openapi-fetch` invalide la session React, retire l'espace protégé et masque le bouton de déconnexion.
- Les tests existants couvrent l'expiration idle/absolue, la révocation multi-onglets et les réponses authentifiées tardives. La revue statique de `App.tsx`, `client.ts` et `session-coordination.mjs` ne montre aucun heartbeat/polling périodique ; les échéances idle ne sont rafraîchies que par une réponse authentifiée effective, avec plafond absolu.
- SEC-01 est clôturé sur le périmètre livré. Risque résiduel : pas de fallback explicite à `BroadcastChannel` ; à réévaluer selon la matrice de navigateurs supportés.
- Mise à jour de `docs/QUALITY_REVIEW.md` effectuée dans le commit `69f52b33932dfd499e5f50c208d6702403a4cf29`. La présente mise à jour de passation est le commit suivant ; vérifier sa CI avant de reprendre la revue.
- PR #3 doit rester ouverte, en brouillon et non fusionnée ; `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.


## Passation — API-02 et SEC-04 validés par la CI #263 (13 décembre 2026)

- HEAD de référence avant cette mise à jour : `46b56c2479e1c4c61bf5ed7b91a5aca187c76bb0`, CI #263 / run `49089672466` verte 4/4 (Windows, Ubuntu, PostgreSQL Integration, Browser E2E Chromium).
- Revue ciblée de `src/sensoriq/api/app.py`, `src/sensoriq/api/problems.py` et `tests/integration/test_api.py` : le gestionnaire des exceptions inattendues renvoie une réponse RFC 9457 générique, n'expose pas le message interne, réapplique les en-têtes de sécurité et conserve le correlation ID. Le test `test_unexpected_exception_returns_safe_problem_and_security_headers` protège ces invariants.
- Le middleware de corrélation crée un UUID par requête, lie/délie le contexte structlog et propage l'identifiant à la réponse. `test_correlation_id_is_unique_and_bound_for_each_request` vérifie deux requêtes successives ; le test 500 vérifie aussi le header.
- Les points API-02 et SEC-04 sont marqués validés dans `docs/QUALITY_REVIEW.md`. Aucun code de production ou test n'a été modifié pendant cette revue ; seule la traçabilité documentaire a été actualisée.
- Le commit documentaire qui suit doit passer la CI complète avant de reprendre l'audit. PR #3 reste ouverte, en brouillon et non fusionnée ; `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.


## Passation — correction WEB-02 des annonces dynamiques (13 décembre 2026)

- HEAD de départ : `2e05743a5420fc83e6a0a13ae3de4f92a05172db`, CI #265 / run `49090426819` verte 4/4 (Windows, Ubuntu, PostgreSQL Integration et Browser E2E Chromium).
- Revue de `web/src/App.tsx`, `web/src/api/session-notice.mjs`, `web/src/i18n.ts`, des feuilles CSS et du test E2E d'accessibilité : les noms des commandes, états de langue, focus visible, lien d'évitement, statut de chargement et alerte d'erreur sont déjà présents. Une lacune subsistait pour l'annonce du résultat asynchrone après la fin du chargement.
- Correction de `web/src/App.tsx` : région nommée « Vos espaces », `aria-live="polite"` et `aria-busy={loading}` autour du chargement et des résultats. Les erreurs restent dans leur `role="alert"` indépendant.
- Test ajouté à `web/e2e/accessibility.spec.ts` pour vérifier la région accessible, les attributs live/busy et le rendu final d'une liste ou de l'état vide.
- Mise à jour du registre `docs/QUALITY_REVIEW.md`. Aucun changement de logique métier, backend, API, dépendance ou schéma.
- Commits successifs : App `166befb72d78433786edf8f45bf14bd363b696f0`, test E2E `10cf242372b35f56debbc6ced809fce61b170334`, registre `d049e3b4a27aa8f0dd5dd748b441b2d58033a1a2`. Cette passation est le commit suivant ; vérifier la CI sur le HEAD final avant de clôturer WEB-02.
- Limite restante : aucun essai manuel avec lecteur d'écran réel n'a été effectué. PR #3 doit rester ouverte, en brouillon et non fusionnée ; `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.


### Ajustement WEB-02 après CI #269 (13 décembre 2026)

- CI #269 / run `49091146016`, HEAD `993ac935d2c3e35b0180459b989e4f39b7b00915` : Ubuntu et PostgreSQL réussissent ; Browser E2E échoue sur le nouveau test d'accessibilité ; Windows était encore en cours au moment de l'analyse.
- Le log Chromium montre un strict mode violation : le sélecteur de région « Vos espaces » ciblait à la fois le landmark implicite de la section et la région live ajoutée. Le comportement applicatif n'est pas en cause.
- Correction du seul test : le locator est désormais scoped à `#workspaces`. Aucun changement de production supplémentaire.
- Le registre qualité documente le diagnostic. CI du nouveau HEAD (incluant la mise à jour présente) à vérifier avant de poursuivre.


### WEB-02 — correction live-region validée par CI #272 (13 décembre 2026)

- HEAD validé : `db859de58df2696f86172e717922c0a12aebef1e`, CI #272 / run `49091294082` verte 4/4 : Windows, Ubuntu, PostgreSQL Integration et Browser E2E Chromium.
- Le test E2E d'accessibilité passe après avoir limité son locator à la région live interne de `#workspaces`. Build web, tests UI, Format, Ruff, Mypy, tests Python/couverture, package et migrations PostgreSQL réussissent également.
- Le constat de non-annonce des résultats asynchrones est corrigé dans l'interface par la région nommée `aria-live="polite"` / `aria-busy`; le test Chromium vérifie les attributs et l'état final liste/vide.
- Le registre qualité a été actualisé. WEB-02 reste partiellement ouvert uniquement pour un essai manuel avec un lecteur d'écran réel ; aucune prétention d'audit WCAG complet.
- Cette passation documentaire constitue un nouveau commit ; vérifier la CI sur le HEAD qui la contient. PR #3 reste ouverte, en brouillon et non fusionnée ; `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.


## Passation — WEB-03 cohérence des erreurs de déconnexion (13 décembre 2026)

- HEAD de départ : `6d01bd7dd2d69401b832179333b9f98c229e8ae6`, CI #274 / run `49091545070` verte 4/4.
- Revue de `web/src/App.tsx`, client OpenAPI, bootstrap/session, traductions et tests navigateur : le traitement des erreurs de bootstrap et de chargement existe ; le changement de langue est déjà exercé dans le test d'accessibilité. Un défaut de libellé a été trouvé pour l'échec de déconnexion : le message était juste, mais son titre indiquait à tort une erreur de chargement des espaces.
- Correction dans `web/src/App.tsx` : titre de l'alerte sélectionné selon le code d'erreur ; ajout des traductions FR/EN dans `web/src/i18n.ts`. Pas de changement de protocole, de logique de session, de backend ou de dépendance.
- Test ajouté dans `web/e2e/session.spec.ts` : simule un HTTP 503 au DELETE de session et vérifie le titre/message corrects, la conservation de l'état connecté et l'absence du titre erroné.
- Le registre `docs/QUALITY_REVIEW.md` décrit la découverte, le correctif et les scénarios WEB-03 encore à couvrir (bootstrap/GET 5xx et thème). Vérifier la CI sur le HEAD qui contient cette passation avant toute autre correction.
- Commits successifs : App `03cef53594b6ec4e324a16ac4dcfb04667c01b7c`, traductions `485c92af23159d6951f68a35748ea10a7a02e11c`, test `2ba5196c76c84c630cd03f02d6be076626b6b91d`, registre qualité `e0dca0063842431ce57c94557f0273e751d28339`. Ce document crée le commit suivant.
- PR #3 doit rester ouverte, en brouillon et non fusionnée ; `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.


### WEB-03 — extension des scénarios d'erreur et du thème (13 décembre 2026)

- À la suite du correctif de déconnexion, la revue a constaté que le POST bootstrap en échec affichait lui aussi un titre incorrect (« Impossible de charger les espaces »), bien que le message et la fin du chargement soient corrects.
- Titre spécifique d'ouverture de session ajouté en français et anglais ; le titre de déconnexion reste indépendant. Aucun changement au protocole d'authentification.
- Tests navigateur ajoutés : bootstrap POST 503 (titre/message, fin du spinner, absence du bouton logout) ; GET espaces 503 (alerte de chargement, `aria-busy=false`, fin du spinner, session toujours prête) ; thème clair → sombre → clair avec vérification du `data-theme` et du nom accessible du bouton.
- Le changement de langue FR/EN était déjà vérifié par `web/e2e/accessibility.spec.ts`.
- Commits successifs : titre bootstrap App `9a327b79367b4530afde7c47352054ceef29b366`, traductions `e9b1f4cdf222f0cc738003d794fbf4b2e9d55b6d`, tests erreurs `7f07b4d25fae71092a67640bb016c4b3226f320b`, test thème `4fc7ec759d29d483783f3349be56ffd8866ae60f`, registre qualité `2510e8983bb8ba3f3aec5fdc0d4914a91ee7730e`. Ce document constitue le commit suivant.
- La CI complète doit être vérifiée sur le HEAD incluant cette passation. PR #3 reste ouverte, en brouillon et non fusionnée ; `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.


### WEB-03 — validation CI #285 (13 décembre 2026)

- HEAD testé : `1ca3f62d0871211a19903caed539154bdaf95e92`, CI #285 / run `49099001394` verte 4/4 : Windows, Ubuntu, PostgreSQL Integration et Browser E2E Chromium.
- Les nouveaux tests E2E couvrant bootstrap POST 503, lecture des espaces GET 503 et bascule du thème clair/sombre sont passés avec le test de déconnexion DELETE 503. Les tests unitaires UI, build, analyse statique, types, contrôles Python et migrations PostgreSQL sont également verts.
- Le registre qualité consigne le résultat CI et une limite UX non bloquante : après un échec GET des espaces, il faut recharger la page pour relancer la lecture ; aucun contrôle « Réessayer » n'est actuellement fourni. À décider dans la suite de l'audit, sans ajouter de fonctionnalité métier.
- La présente passation documentaire crée un nouveau commit ; vérifier à nouveau la CI sur le HEAD qui la contient. PR #3 reste ouverte, en brouillon et non fusionnée ; `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.


## Passation — reprise du chargement des espaces après erreur (13 décembre 2026)

- Point de départ : PR #3, branche `chore/stabilization-pass`, HEAD `71171ba7f7466d5b4bd666f1d157ba364c720bc0`, CI #287 / run `49099214275` verte 4/4 : Windows, Ubuntu, PostgreSQL Integration et Browser E2E Chromium. PR #3 reste ouverte/en brouillon ; `main` reste à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.
- Défaut UX confirmé : après un GET `/api/v1/workspaces` en erreur, l'utilisateur devait recharger la page pour retenter.
- Correction frontend : contrôle « Réessayer » FR/EN qui relance uniquement la lecture des espaces avec le client OpenAPI. Il n'est pas affiché pour les erreurs de bootstrap, de session fermée ou de déconnexion ; aucune modification du backend, du contrat API, de l'authentification ou du stockage.
- Test E2E : premier GET simulé en HTTP 503, deuxième GET autorisé ; vérifie l'effacement de l'alerte, le retour de l'état vide et le maintien de la session. Style mobile dédié ajouté pour conserver un bouton textuel visible.
- Fichiers modifiés : `web/src/App.tsx`, `web/src/i18n.ts`, `web/src/App.css`, `web/e2e/session.spec.ts`, `docs/QUALITY_REVIEW.md`, `docs/HANDOFF.md`.
- Commits de code successifs : App `72fba809da3f85f9dfb2c2ef09b4f914ac215eef`, traductions `929e751d0be9dd98c51e4d2f69197bef0f62ce56`, test E2E `af8c4fcfad39e18ae54119348f46de1e34f312fd`, CSS `c34c3f04359cf4b8f29dbbbc2019cdcade1d2e43`, registre qualité `1fe99afcaa5c2f355ddd1ce9fbcc1b325153e96a`. Cette note de passation constitue le commit suivant.
- **CI du HEAD final à vérifier** sur les quatre jobs avant de considérer WEB-03 clôturé. En cas d'échec, examiner les logs et corriger le point précis sans élargir le périmètre. Ne pas fusionner la PR et ne pas modifier `main` sans accord explicite.


### Correction du test E2E de reprise après CI #293 (13 décembre 2026)

- CI #293 / run `49101144607` : Ubuntu et PostgreSQL Integration ont réussi ; Browser E2E Chromium a échoué sur une hypothèse de test trop stricte, qui attendait toujours l'état vide après une nouvelle lecture. Windows a été annulé lors du déclenchement du run suivant et n'a pas de verdict sur ce SHA.
- La base E2E peut déjà contenir des espaces créés par d'autres scénarios. Après la reprise, le résultat valide peut être une liste ou l'état vide. Le test exige désormais exactement l'un de ces deux états, en plus de la disparition de l'alerte, de `aria-busy=false`, du maintien de la session et de deux lectures GET.
- Aucun code de production modifié. La correction est dans `web/e2e/session.spec.ts`; le diagnostic est inscrit dans `docs/QUALITY_REVIEW.md`.
- HEAD courant après les mises à jour : `196bf6165acd61d6d662fa0a7df4ff748e43954f`. Vérifier la CI complète sur ce HEAD et n'annoncer WEB-03 validé qu'après succès des quatre jobs. PR #3 reste ouverte/en brouillon ; `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`. Ne pas fusionner sans accord explicite.


### WEB-03 — reprise des espaces validée par CI #297 (13 décembre 2026)

- HEAD validé : `71746119a757aae87b9937bc8522d2fe1d881146`, CI #297 / run `49101358322` verte 4/4 : Windows, Ubuntu, PostgreSQL Integration et Browser E2E Chromium.
- L'échec initial de CI #293 provenait de l'hypothèse erronée du test selon laquelle la base serait vide. Après correction, Chromium valide la reprise GET 503 → nouvelle requête réussie, que le résultat soit une liste d'espaces ou l'état vide. L'alerte disparaît, la région sort de l'état busy et la session reste ouverte.
- WEB-03 est clôturé pour les scénarios automatisés : erreurs de déconnexion/bootstrap/chargement, bascule du thème et reprise du chargement. Aucun changement backend, contrat API, authentification, stockage ou dépendance n'a été introduit pour la reprise.
- La mise à jour de `docs/QUALITY_REVIEW.md` suit dans le commit `9a332bc97a179b257d0a7590b82f0dc30c19e5f2`. Vérifier la CI du HEAD final qui contiendra les deux fiches à jour avant de reprendre l'audit.
- WEB-02 conserve une limite indépendante : essai manuel avec un lecteur d'écran réel (NVDA/VoiceOver/TalkBack) non effectué. PR #3 reste ouverte/en brouillon et non fusionnée ; `main` reste à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.


### Revue CLI — exceptions de démarrage (13 décembre 2026)

- Point de départ : HEAD `e3943e135822c429fec59d41ae4cc6bc77905351`, CI #299 / run `49101590309` verte 4/4.
- Contrôle de `_serve_until_stopped()` : les tests couvraient déjà un serveur qui termine avant son état `started` et un navigateur qui retourne `False`, mais pas les exceptions de ces deux frontières externes.
- Correctif dans `src/sensoriq/cli/main.py` : une exception levée par le serveur avant démarrage est ramenée à `server.startup_failed` ; une exception levée par `webbrowser.open()` est ramenée à `server.browser_open_failed` après demande d'arrêt du serveur.
- Tests ajoutés dans `tests/unit/test_cli.py` : OSError au démarrage serveur et `webbrowser.Error` à l'ouverture navigateur. Les scénarios précédents sont conservés.
- Commits : code `91ee224a6624afc7f7831a061484f29415804350`, tests `255f1a1ab31d82e8cfb4cff2196b10104f9421d3`, registre qualité `80c843f00844cb33a1b2d6db093bf6e8f5f95a6f`. Cette passation constitue le commit suivant.
- CI #301 a été déclenchée sur le code ; vérifier les quatre jobs sur le HEAD documentaire final avant clôture. PR #3 reste ouverte/en brouillon et non fusionnée ; `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`. Ne pas fusionner sans autorisation explicite.


### Revue CLI — validation CI #303 (13 décembre 2026)

- HEAD validé avant cette mise à jour : `8713d68a34fe6b79b0d294565dbc65ee70950187`, CI #303 / run `49104298732` verte 4/4 (Windows, Ubuntu, PostgreSQL Integration, Browser E2E Chromium).
- Les exceptions au démarrage serveur et à l'ouverture navigateur sont normalisées en codes CLI stables ; les deux tests dédiés et l'ensemble des contrôles CI passent.
- Le registre qualité marque ce point validé sur le périmètre automatisé couvert. La présente mise à jour crée un nouveau commit : vérifier les quatre jobs CI sur le HEAD documentaire final avant de poursuivre.
- PR #3 reste ouverte/en brouillon et non fusionnée ; `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`. Ne pas fusionner sans accord explicite.


### SEC-02 — extension du filtrage des secrets dans les messages libres (13 décembre 2026)

- Audit de src/sensoriq/adapters/logging.py : le filtrage des champs structurés couvrait les variantes de clés, mais le motif des messages libres pouvait manquer client_secret, access_token, refresh_token, x-api-key et X-Auth-Token.
- Motif étendu aux variantes préfixées/suffixées ; test unitaire ajouté pour vérifier que les cinq valeurs sont absentes des journaux. Aucun changement de format, de niveau, de corrélation ou de configuration.
- Commits : correctif 04d4a15c30ef91dbe863b07e766fb8052e8b22b6, test 5f2884111159268896703128c7f47c6a4b9666be, registre qualité 2d78196f967c0e3b058cb332bdbb98e4aa86a0f5 ; présente mise à jour à suivre.
- CI complète en attente sur le HEAD documentaire final. Le run #304 / 49106879374 concerne le HEAD précédent b0a5ec7da31ce9d3ff748584f8e200224b8a8c8a et ne valide pas ces nouveaux changements.
- PR #3 reste ouverte/en brouillon et non fusionnée ; main reste inchangée à a704fce9daf252b48dc6b8d46466d10d05feb5d3.


### SEC-02 — revue complémentaire des champs d'identification (13 décembre 2026)

- Ajout de la couverture private_key, access_key, credential, passwd et passphrase au filtrage des messages libres et des champs structurés.
- Tests couvrant les cinq identifiants, plus vérification qu'un champ non sensible demeure lisible. Commits : 10e6d574fda1900fed923f2fd64a23f367921e83 et d2d13abce211ad447c19fe7ee9262f83a0fd2285.
- Mise à jour du registre qualité : 5729d6bf4ec7fbf311d40190ad9efd7509e58a6d. CI sur le HEAD final après cette fiche en attente.
- PR #3 reste ouverte/en brouillon et non fusionnée ; main inchangée à a704fce9daf252b48dc6b8d46466d10d05feb5d3.


### Reprise après échec de CI #311 — formatage SEC-02 (13 décembre 2026)

- HEAD en échec : `51dea12fe255adaff5028439813869656fc7d3d1`. CI #311 / run `49108078955` : Windows et Ubuntu échouaient à l’étape Ruff `Format`; PostgreSQL Integration et Browser E2E Chromium réussissaient.
- Cause commune : liste de cinq chaînes dans `tests/unit/test_logging.py` non conforme au format Ruff. Correction de style uniquement, commit `efcedc4ee83db9aba29a413612204039a580e2cd`.
- `docs/QUALITY_REVIEW.md` mis à jour pour conserver le diagnostic et la correction. La présente passation est le commit suivant.
- Vérifier la CI sur le HEAD documentaire final avant de déclarer SEC-02 validé ou de reprendre l’audit. PR #3 reste ouverte/en brouillon et non fusionnée ; `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.


### SEC-02 — reprise de la revue des en-têtes Authorization (13 décembre 2026)

- Validation de référence avant ce complément : CI #314 / run \`49109061395\`, HEAD \`fd002c85fc50c4e32b94400ca88f65bd211b4eb2\`, 4/4 jobs réussis.
- La revue du filtre a révélé que le schéma HTTP Basic pouvait laisser la valeur Base64 dans un message libre. Motif ciblé ajouté dans \`logging.py\`, puis test unitaire ajouté dans \`test_logging.py\`.
- Commits : \`665d19d\` (première insertion du motif), \`46a8d56\` (motif corrigé), \`b2f64f7\` (test), \`2fa6015\` (registre qualité). Le présent commit complète la passation.
- Vérifier les quatre jobs CI sur le HEAD documentaire final. SEC-02 reste ouvert jusqu'à cette validation et à la poursuite de l'examen des autres formes d'authentification. PR #3 reste ouverte/en brouillon et non fusionnée ; \`main\` reste inchangée à \`a704fce9daf252b48dc6b8d46466d10d05feb5d3\`.


### SEC-02 — reprise après CI #319 (13 décembre 2026)

- CI #319 / run `49109939508`, HEAD `70f849b881869316d439e98d8d6da49516d44e69` : échec Windows et Ubuntu sur Ruff `Format`; PostgreSQL Integration et Browser E2E Chromium réussis.
- Cause identifiée dans `tests/unit/test_logging.py` : un appel au logger du test Authorization Basic devait tenir sur une seule ligne selon Ruff.
- Correction de formatage seule, commit `44fa46c1c20dedca064e67e23bb6ee22011384d3`. Aucun changement fonctionnel. La présente passation et le registre qualité sont mis à jour ; vérifier les quatre jobs sur le HEAD final.
- PR #3 reste ouverte/en brouillon et non fusionnée ; `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.


### SEC-02 — en-têtes Authorization Digest et Proxy-Authorization (13 décembre 2026)

- Après CI #321 verte 4/4 sur le HEAD précédent `5946299eca8f71a4dd7b62400d6d01c13074f6ed`, revue complémentaire : le filtre Basic ne couvrait pas tous les schémas HTTP. Les paramètres Digest et les valeurs NTLM de Proxy-Authorization pouvaient rester dans le message libre.
- Filtre élargi aux en-têtes complets `Authorization` et `Proxy-Authorization`, jusqu'à la fin de la ligne ; ajout de tests Digest et NTLM. Le filtre Bearer hors en-tête reste actif.
- Commits : code `578acfa`, ajustement regex `4ebf7c4`, tests `2cff52c`. Vérifier les quatre jobs CI sur le HEAD documentaire final avant clôture.
- PR #3 reste ouverte/en brouillon et non fusionnée ; `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`.


## Passation — extension SEC-02 aux clés privées PEM (13 décembre 2026)

- CI #325 / run `49112359645` est confirmée verte 4/4 sur le HEAD précédent `16fd346c76541720d25e9346ec278516dda11a27` : Windows, Ubuntu, PostgreSQL Integration et Browser E2E Chromium.
- La revue complémentaire de `src/sensoriq/adapters/logging.py` a révélé que les blocs PEM multilignes pouvaient rester visibles dans les messages libres, même si les champs structurés `private_key` et les formes `private_key=...` étaient filtrés.
- Le filtre masque désormais les blocs `PRIVATE KEY` et `ENCRYPTED PRIVATE KEY` complets, en plus des en-têtes `Authorization`/`Proxy-Authorization`, Bearer et clés `clé=valeur`. Le test dédié vérifie l’absence des charges utiles et la conservation du contexte non sensible.
- Commits : `883690d9b1d08d6df09aded022d40130e410982b` (filtre initial), `f410e6ce1697ef8a96703d1a8c1da907c7c9cbca` (backreference de fin de bloc), `83037d91059ab07fad6f9bbfced80779527e7392` (test), `226abcf4f2d60bae03a5b3c5ce563e291a59f19f` (chaînes de test multilignes), `e581d8883ecc94c8218f029ff1e6d77dcfa0fedc` (registre qualité). La présente passation est le commit suivant.
- **CI du HEAD final à vérifier avant de clôturer SEC-02**. En cas d’échec, consulter les logs et corriger uniquement la cause prouvée. PR #3 reste ouverte/en brouillon et non fusionnée ; `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`. Aucun merge ni changement de `main` sans autorisation explicite.


## Suite à l’échec CI #331 — formatage du test PEM

- CI #331 / run `49113014090` : échec identique sur Windows et Ubuntu à l’étape `ruff format --check`, signalant `tests/unit/test_logging.py:244`. Il s’agissait d’une ligne blanche excédentaire avant le test `test_pem_private_key_blocks_are_redacted_from_multiline_messages`, et non d’un échec fonctionnel du filtre PEM.
- Correction minimale appliquée dans `tests/unit/test_logging.py`, commit `9584ff0ac9b1479f6a0306d1311d0db357b69908`. Le code de sécurité et les assertions restent inchangés.
- `docs/QUALITY_REVIEW.md` mis à jour au commit `8e08fd63f148e3fe5fa12508ecdbef65a2b0047a`. Ce document de passation est maintenant à mettre à jour dans ce commit.
- CI du HEAD documentaire final à vérifier. Ne pas clôturer SEC-02 avant le succès des quatre jobs (Windows, Ubuntu, PostgreSQL, Chromium). PR #3 reste ouverte/en brouillon et non fusionnée ; `main` reste inchangée.

## Passation — SEC-02 validé, contrôle navigateur CSP ajouté (13 décembre 2026)

- CI #334 / run `49119355614` a terminé avec succès 4/4 sur le HEAD `ae60436a2e84f91a50e69c24455aed90181015a3` : Windows, Ubuntu, PostgreSQL Integration et Browser E2E Chromium. Le contrôle PostgreSQL comprend aussi le cycle downgrade/upgrade.
- SEC-02 est validé sur le périmètre couvert : filtrage des secrets structurés et libres, clés sensibles, Bearer, Authorization/Proxy-Authorization et blocs de clés privées PEM. Le dernier défaut CI précédent était uniquement une ligne blanche Ruff dans le test PEM ; la correction de style est incluse dans le HEAD validé.
- Revue statique CSP : politique same-origin et anti-framing dans `src/sensoriq/api/app.py`; `web/index.html` et le frontend examinés chargent les scripts, styles et ressources depuis l'origine locale. Aucun script/style inline ni CDN/font distante repéré dans les fichiers revus.
- Ajout d'un test Chromium dans `web/e2e/session.spec.ts` qui capture `securitypolicyviolation`, vérifie l'en-tête CSP, le rendu SPA et les interactions de thème/langue. Commits : `e54f8e9a287031c8e8dfdc23f1d1cfd740a431b5`, puis correction du nom accessible français `3a6d51b1a135f6ad5c23e7d76228d321ed2b80c8`.
- `docs/QUALITY_REVIEW.md` consigne cette revue et la validation SEC-02 au commit `6011ca59dfdd5fab2873122fb839d43b7cf4da20`. La présente passation doit être incluse dans le HEAD final avant de conclure sur la CI du test CSP.
- **État de CI du HEAD après test CSP et documentation : en attente de vérification.** Vérifier les quatre jobs sur le HEAD exact. En cas d'échec, examiner le log précis et corriger uniquement la cause démontrée.
- PR #3 reste ouverte, en brouillon et non fusionnée ; PR #1 et PR #2 restent également ouvertes. `main` n'est pas modifiée et reste à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`. Aucun merge sans autorisation explicite.

## Passation — TEST-01 couverture Python et tests de démarrage CLI (13 décembre 2026)

- CI #338 / run `49120069416` confirmée verte 4/4 sur le HEAD de branche `cf6dba7ba6be2863ada3cc8dc5c34bac8ca9f006` : Windows, Ubuntu, PostgreSQL, Chromium. Le test navigateur CSP est donc validé.
- Lecture du rapport `pytest-cov` Ubuntu : commande `uv run pytest --cov=sensoriq --cov-branch --cov-report=term-missing`, 104 réussis, 4 ignorés (tests PostgreSQL exécutés séparément), 1 023 instructions, 190 branches, 27 instructions non couvertes, 16 branches partielles, couverture globale affichée 96 %.
- Principales zones : API problems/session/dependencies et settings loader à 100 % ; app 95 %, workspaces 94 %, logging 94 %, CLI 91 %. `__main__.py` à 0 % mais deux instructions de délégation uniquement, non prioritaire. Aucun seuil de couverture n'est défini ou imposé.
- Écarts CLI jugés les plus pertinents : propagation sûre des erreurs de configuration/démarrage et fermeture garantie du store si l'initialisation du propriétaire local ou le serveur échoue.
- Ajout de trois tests dans `tests/unit/test_cli.py` pour ces scénarios. Commit de tests : `00393d27510d4a403a647537ce16d67d69aca653`.
- `docs/QUALITY_REVIEW.md` mis à jour avec le relevé, l'interprétation et les limites au commit `dc1a51545b37b147942de9838cfde32778f7ed26`.
- **CI après tests et documentation : à vérifier sur le HEAD final.** Le rapport 96 % est la référence avant ces trois tests, pas le résultat après correction.
- La CI ne publie actuellement que le tableau texte dans les logs ; XML/HTML téléchargeable pourrait être ajouté plus tard si l'équipe en a besoin. Aucun seuil arbitraire ne doit être défini à ce stade.
- PR #3 reste ouverte, brouillon et non fusionnée. Ne pas modifier `main` ni fusionner sans autorisation explicite.

### Résultat final TEST-01 — 13 décembre 2026

- CI #343 / run `49121406274` : **4/4 réussis** sur le HEAD code `af4fdd01607020309a564b3add8f0ff5712662b9` (Windows, Ubuntu, PostgreSQL, Chromium).
- Le rapport Ubuntu après les trois tests CLI : **107 passés, 4 ignorés**, couverture globale 97 % (contre 96 % avant les tests), CLI 97 % (contre 91 %). Les quatre tests ignorés dans ce job utilisent PostgreSQL et sont exécutés dans le job dédié.
- TEST-01 est clôturé pour la mesure initiale. Aucun seuil de couverture n'est imposé.
- Écarts prioritaires à considérer pour la suite : chemin d'échec de migration au démarrage CLI (`cli/main.py:214-221`) ; quelques chemins de rejet ASGI dans `api/app.py). Le 0 % de `__main__.py` reste non prioritaire car il ne contient que le relais vers la CLI.
- Mise à jour documentaire finale de TEST-01 effectuée dans `docs/QUALITY_REVIEW.md` au commit `8e6305ea1d2793dd8b4313d31524b869da8c158d`. **La CI du HEAD documentaire courant doit encore être vérifiée** avant de considérer ce dernier commit validé.

### Suite de l'audit CLI — échec de migration (13 décembre 2026)

- CI #345 / run `49121695763` : **4/4 réussis** sur le HEAD documentaire `2b70d19e731200e848f3a147ebe9dc5b086e4ad5`.
- La revue du rapport 97 % a identifié le chemin de préparation DB `cli/main.py:214-221` comme la principale branche CLI encore non testée.
- Test ajouté dans `tests/unit/test_cli.py` : simule un `CommandError` Alembic et vérifie la sortie stable, la non-divulgation du diagnostic interne et l'absence d'ouverture du store après l'échec de migration.
- Commit du test : `f31573475fceb8b0f150d332c7b0ae40e7863f6a`. La fiche qualité a été mise à jour au commit `cc2804df353c4cce00f28e8869e3225b5d44b475`.
- CI #349 / run `49122131469` est **verte 4/4** sur le HEAD `6d5136c9f8f9113cd5faf9b0d20810c6c5808dfe` : Windows, Ubuntu, PostgreSQL et Chromium. Le rapport Ubuntu indique 108 passés, 4 ignorés, 98 % de couverture globale et 98 % sur `cli/main.py`. Le nouveau test migration est donc validé sur les deux plateformes et la suite complète.
- PR #3 reste ouverte, brouillon et non fusionnée ; `main` reste intacte.

### Passation — revue API ASGI (13 décembre 2026)

- HEAD de départ : `9399573cc56b28d1be24fe7c45f69441829379d8`, CI #351 verte 4/4.
- Nouveau point identifié : le middleware de corrélation pouvait laisser un `X-Correlation-ID` aval différent de celui placé dans le contexte structlog, ce qui rompait la corrélation réponse/journaux.
- Correction dans `src/sensoriq/api/app.py` : suppression des valeurs préexistantes et dupliquées de l'en-tête avant insertion de l'identifiant généré pour la requête. Les autres en-têtes restent inchangés.
- Trois tests unitaires ajoutés dans `tests/unit/test_api_middleware.py` : unicité/cohérence de l'en-tête de corrélation et passage transparent des scopes WebSocket par les deux middlewares.
- Commits : correctif `d560eb8`, tests `26a0f24`. La CI du HEAD documentaire final doit être vérifiée sur Windows, Ubuntu, PostgreSQL et Chromium avant de considérer ce point validé.
- Suite d'audit : vérifier les cas Content-Length malformé/dupliqué et le chemin où le bundle web compilé est indisponible. PR #3 reste ouverte/en brouillon et non fusionnée ; `main` reste inchangée. Aucun merge sans accord explicite.

### CI #355 — correction du formatage (13 décembre 2026)

- Diagnostic confirmé par les journaux Windows et Ubuntu : seule l'étape Ruff `Format` échouait, sur une expression `next(...)` trop longue dans `tests/unit/test_api_middleware.py`.
- Les jobs Browser E2E Chromium et PostgreSQL integration étaient verts sur ce run.
- Correction de style sans changement fonctionnel, commit `50ff666`; compte-rendu ajouté à `docs/QUALITY_REVIEW.md`.
- HEAD documentaire suivant à revalider : attendre la CI déclenchée par ce commit. Ne pas considérer Windows/Ubuntu validés tant que les quatre jobs ne sont pas verts.


### Passation — audit API-04 Content-Length (13 décembre 2026)

- CI #359 / run `49134250801` validée 4/4 sur HEAD `42d74447ccf554814b7d641f3b53df5b13a5c610` après correction Ruff : Windows, Ubuntu, PostgreSQL Integration et Browser E2E Chromium.
- Audit de `RequestBodyLimitMiddleware` : l'ancienne implémentation utilisait uniquement la première occurrence de `Content-Length` et ramenait une valeur malformée à zéro.
- Correctif appliqué : les valeurs malformées ou contradictoires donnent 400 RFC 9457 ; les doublons identiques sont acceptés ; les longueurs supérieures à la limite donnent 413 sans lire le corps. Le comptage des octets réellement reçus reste actif.
- Tests unitaires couvrent les cinq cas ci-dessus. Commits : `b074257` (code), `e4d2e7c` (tests).
- La mise à jour documentaire est en cours. Vérifier la CI complète sur le HEAD final avant de considérer API-04 validé. Prochaine étape après validation : examiner le comportement de l'application lorsque le bundle web compilé est absent/incomplet.
- PR #3 reste ouverte, en brouillon et non fusionnée ; `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`. Ne pas fusionner sans autorisation explicite.


### Reprise CI #362 — formatage API-04

- CI #362 / run `49134783600` sur le HEAD documentaire `c5cad05343e0ce7c5b317d89e92c6fe51fb5f7f0` : échec Ruff `Format` sur Ubuntu dans `app.py` et `test_api_middleware.py`; PostgreSQL Integration est réussie. Diagnostic par logs, sans échec fonctionnel établi.
- Formatage corrigé uniquement, commits `a41ec26` et `9ef8c74`. Le registre qualité consigne la reprise.
- Vérifier la CI complète sur le HEAD documentaire final avant de clôturer API-04. PR #3 reste ouverte/en brouillon/non fusionnée ; ne pas modifier `main` ni fusionner sans accord.


### Passation — API-05 bundle web absent ou incomplet (13 décembre 2026)

- API-04 est validé : CI #364 / run `49134939531`, HEAD `51dcd3602b1ad5696a40cbd9ed2497d3968400d2`, quatre jobs réussis (Windows, Ubuntu, PostgreSQL Integration, Browser E2E Chromium).
- Audit de `create_app()` : l'absence du bundle web ne bloque pas le démarrage. La route `/` et le montage `/assets` ne sont installés que lorsque `index.html` et `assets/` existent tous les deux ; les routes API et `/health` restent indépendantes.
- Test d'intégration paramétré ajouté pour le répertoire absent, l'index absent et les assets absents. Il vérifie le démarrage, `/health`, `/openapi.json`, ainsi que les réponses 404 de `/` et `/assets/favicon.svg`.
- Aucun changement fonctionnel n'est requis ; seule la couverture de test est étendue. Vérifier les quatre jobs CI sur le HEAD documentaire final avant de clôturer API-05.
- PR #3 reste ouverte, en brouillon et non fusionnée ; `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`. Ne pas fusionner sans autorisation explicite.


### Passation — PKG-01 distribution source (13 décembre 2026)

- CI #367 / run `49135470511` validée 4/4 sur HEAD `cade71180efdde6fc11cef0ce68d98c35585a687` : elle clôture API-05.
- Nouveau point d'audit : `uv build` produit wheel et sdist, mais `scripts/package_smoke.py` ne validait jusque-là que la wheel installée dans un environnement isolé.
- Smoke test étendu pour vérifier l'unique archive source `.tar.gz` et la présence de la configuration de build, de la migration initiale, de `_web/index.html` et des bundles JavaScript/CSS. Le test wheel existant est conservé.
- Commit du script : `697b2a1853e02946c880e5a4a0a7429b3da3a0ac`. Vérifier la CI complète sur le HEAD documentaire final avant clôture PKG-01.
- PR #3 reste ouverte, en brouillon et non fusionnée ; `main` reste inchangée à `a704fce9daf252b48dc6b8d46466d10d05feb5d3`. Aucun merge sans autorisation explicite.


### Reprise — CI #369 et correction Ruff PKG-01 (13 décembre 2026)

- CI #369 / run `49136333607` sur `e1b60ae8d68ab9853272926169724462d8651eb8` : Windows et Ubuntu échouent à l'étape `Format` de Ruff dans `scripts/package_smoke.py`. Les logs montrent uniquement des divergences de style (guillemets et compréhensions), pas une erreur du smoke test.
- PostgreSQL Integration et Browser E2E Chromium réussissent ; le contrôle de l'archive source et le test de la wheel ont déjà réussi avant l'étape de formatage sur Windows et Ubuntu.
- Formatage seul corrigé dans le commit `e4f972af16b4627bd3258fddfc947fc329bc423a`. Attendre et vérifier le run CI déclenché par ce nouveau HEAD avant de valider PKG-01.
- PR #3 reste ouverte, en brouillon et non fusionnée ; `main` reste inchangée. Aucun merge sans autorisation explicite.


### Passation — CI #372 et second correctif Ruff PKG-01 (13 décembre 2026)

- CI #372 / run `49136756684` sur HEAD `4d3f9faa9e4af5fe64d7b539cd557d55dfd73a6c` : Windows et Ubuntu échouent à `ruff check` avec deux erreurs E501 dans `scripts/package_smoke.py` (lignes 36 et 135 : 101 et 109 caractères, limite 100).
- `ruff format --check` passe sur les deux plateformes ; le smoke test wheel/sdist réussit ; PostgreSQL Integration et Browser E2E Chromium sont verts.
- Correction ciblée : découpage de deux chaînes sur plusieurs lignes, sans modification du comportement. Commit `5a6f039d75fd0ed0d3d71a19d6efaa07319e8a59`.
- Vérifier la CI déclenchée sur ce nouveau HEAD avant clôture PKG-01. PR #3 reste ouverte, en brouillon et non fusionnée ; `main` inchangée.

## Reprise audit — PKG-01 et cadrage T-008 (13 décembre 2026)

- PR #3 HEAD vérifié avant cette passation : `ca09fc276d6dbff0fcd3d109f806c625d740a7c5`; CI #376 / run `49137905894` verte **4/4** (Windows, Ubuntu, PostgreSQL Integration, Browser E2E Chromium).
- PKG-01 clôturé : le smoke test contrôle le contenu sdist, installe et teste la wheel, puis désinstalle celle-ci et installe/teste la sdist dans le même venv temporaire avec les dépendances d'exécution déjà présentes. Les contrôles CLI, bundle web et migration sont rejoués.
- DOC-05 : comparaison des deux fiches T-008 terminée. La version de 231 lignes portée par la PR #1 est retenue comme référence canonique ; la version de préparation de 200 lignes est plus ancienne et incomplète.
- DOC-07 : correction du libellé du tableau §2 sur la branche `spike/t-008-s2-execution-queue`, commit `b3de79d44c003d3a294366f9db6edd2d69a487b7` : budget mémoire global applicatif à 60 %, distinct de la limite OS par worker. Aucun run CI associé à ce commit n'a été trouvé ; la CI #376 ne valide pas la PR #1.
- Suite de l'audit : vérifier les autres critères du protocole T-008 contre l'architecture et l'ADR registry ; notamment confirmer que les seuils, scénarios et contraintes sont cohérents avant de démarrer le spike. Ne pas implémenter le moteur de production avant validation explicite du protocole.
- PR #3 reste ouverte/en brouillon/non fusionnée ; `main` reste inchangée. PR #1 reste également ouverte/en brouillon/non fusionnée.
