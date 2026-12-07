# Note de passation

À lire au début de chaque séance, à réécrire (cinq lignes) à la fin.

## État au 2026-12-07

- **Fait** : T-001 ; implémentation T-002 (configuration, journaux structurés, `sensoriq info`) ; 25 tests et tous les contrôles locaux Windows verts ; quatre contrats d'architecture respectés.
- **À faire par Blaise (hors code)** : créer le dépôt distant GitHub et fournir son URL ; initialiser/versionner le dépôt local et pousser ; exécuter la CI Linux + Windows.
- **En cours** : T-002 est implémentée ; validation CI multiplateforme en attente.
- **Prochaine tâche** : préparer la fiche T-003 (port `MetadataStore`, SQLAlchemy et Alembic) depuis l'architecture v2.0, après validation CI.
- **Décisions récentes** : `config.toml` est placé dans le dossier de configuration utilisateur fourni par platformdirs ; la commande `serve` reste différée à T-004 ; l'action 2 d'ADR-001 est appliquée.
- **Pièges** : dépôt Git non initialisé ; `Architecture_V2.md` est dans `docs/architecture/`. `just` absent de l'environnement ; les commandes équivalentes `uv run` ont été utilisées. `uv.lock` doit être commité et régénéré après tout changement de dépendance ; pytest traite les avertissements comme des erreurs.
- **Commandes utiles** : `uv sync` · `just check` · `just test` · `just fmt`
