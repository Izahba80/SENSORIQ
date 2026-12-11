# Note de passation — SensorIQ Next

À lire au début de chaque séance et à réécrire après chaque tâche terminée.

## Référence distante vérifiée le 12 décembre 2026

- Dépôt : `Izahba80/SENSORIQ` ; branche principale : `main`.
- HEAD de `main` : `a704fce9daf252b48dc6b8d46466d10d05feb5d3` (renommage de `Architecture_V2.md` en `architecture_V2.md`).
- T-001 à T-007 sont annoncées terminées ; ADR-004, ADR-005, ADR-006 et ADR-009 sont acceptées.
- Dernière CI `main` observée : run `48788768924`, succès.
- PR #2 : configuration PostgreSQL locale, ouverte, non fusionnée ; branche `chore/postgresql-test-environment`. Elle contient maintenant le compose, `.env.example` et le guide `deploy/README.md` ; consulter la tête courante sur GitHub.
- PR #1 : brouillon T-008, ouvert ; branche `spike/t-008-s2-execution-queue`, commit `333b81acae4676f8d31d43255c5041307a77ccd3`. Elle contient une fiche T-008, pas le moteur d'exécution.
- PR #3 : passe corrective documentaire/qualité/API/sécurité/accessibilité, brouillon ouvert ; branche `chore/stabilization-pass` ; HEAD `6ef42e4d9addb1b32c627abd8b5deedfc9188a1d`, CI Windows/Ubuntu/PostgreSQL verte (run `48897144202`).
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
- `GET /api/v1/workspaces` accepte maintenant `limit` (1–100) et `offset` (>=0), avec tri stable ; sans paramètres, la liste complète et le format historique sont conservés. Tests API de pagination et validation des paramètres ajoutés et validés sur la CI du commit `6ef42e4` (run `48897144202`). Les dictionnaires JSON `settings`/`retention_policy` et le corps HTTP restent à borner ; définir des limites ciblées sur cette route sans affecter les futurs imports scientifiques.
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

La CI de PR #3 est verte sur HEAD `6ef42e4d9addb1b32c627abd8b5deedfc9188a1d` (run `48897144202`) : Ubuntu, Windows et PostgreSQL integration, tous en succès. Le workflow utilise Python 3.12.16 sur Ubuntu/PostgreSQL et 3.12.10 sur Windows, la version 3.12.16 n'étant pas disponible sur le runner Windows 2025. Le fichier `.python-version` conserve 3.12.16 pour l'environnement de développement local. Les tests concurrents ajoutés couvrent la création simultanée d'espaces de même propriétaire/nom (un seul gagnant) et huit insertions simultanées d'événements d'audit, sur SQLite et PostgreSQL. Les tests ne prouvent pas l'absence de toute contention : SQLite conserve un `busy_timeout` de 5 s et l'erreur DBAPI remonte après expiration ; aucune stratégie de retry n'est introduite sans test démontrant qu'elle est nécessaire.

Écart AUD-01 partiellement corrigé : le cas d'usage de création d'espace produit maintenant `workspace.created` dans la même transaction que l'espace. Les tests SQLite et PostgreSQL vérifient que les deux écritures réussissent ensemble et que l'espace est annulé si l'événement d'audit échoue ; le test API confirme la production réelle de l'événement. La CI est verte sur HEAD `b10b55ea6fb2581e0f1c10c2ff5745b511e50eea` (run `48895988717`). Il reste à définir le catalogue complet des événements, notamment suppressions/restaurations et opérations sensibles, et à vérifier l'absence de secrets dans le contexte d'audit. La pagination facultative a été ajoutée sans casser le contrat existant. Prochaine étape API : borner les métadonnées JSON et la taille du corps HTTP pour la seule route de création d'espace, sans imposer de plafond global incompatible avec les imports de données. PR #3 reste ouverte et non fusionnée ; aucune fusion sans autorisation explicite.
