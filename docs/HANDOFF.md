# Note de passation

À lire au début de chaque séance, à réécrire (cinq lignes) à la fin.

## État au 2026-12-07

- **Fait** : T-001 et T-002 terminées ; dépôt initialisé et commit `9420797` poussé ; CI verte sous Ubuntu et Windows ; 25 tests locaux verts.
- **À faire par Blaise (hors code)** : vérifier la CI dans GitHub Actions et valider le jalon G0 selon les décisions restant à confirmer.
- **En cours** : rien.
- **Prochaine tâche** : préparer puis démarrer T-003 (port `MetadataStore`, SQLAlchemy et Alembic) selon l'architecture v2.0.
- **Décisions récentes** : `config.toml` est placé dans le dossier de configuration utilisateur fourni par platformdirs ; la commande `serve` reste différée à T-004 ; l'action 2 d'ADR-001 est appliquée.
- **Pièges** : `Architecture_V2.md` est dans `docs/architecture/`. `just` absent de l'environnement ; les commandes équivalentes `uv run` ont été utilisées. `uv.lock` doit être commité et régénéré après tout changement de dépendance ; pytest traite les avertissements comme des erreurs.
- **Commandes utiles** : `uv sync` · `just check` · `just test` · `just fmt`
