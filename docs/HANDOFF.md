# Note de passation

À lire au début de chaque séance, à réécrire (cinq lignes) à la fin.

## État

- **Fait** : T-001 et T-002 terminées ; T-003 : port, adaptateur SQLAlchemy, migration réversible et service PostgreSQL CI configurés.
- **Validé localement** : format, Ruff, mypy, contrats d'architecture, verrou uv et tests Windows (29 réussis, test PostgreSQL ignoré faute d'URL dédiée).
- **En cours** : T-003 ; le test réel PostgreSQL en CI n'a pas encore été exécuté. ADR-004 reste proposée jusqu'à cette validation.
- **Prochaine tâche** : lancer la CI avec le service PostgreSQL, corriger tout échec, puis accepter ADR-004 et terminer T-003.
- **Décisions récentes** : `config.toml` est placé dans le dossier de configuration utilisateur fourni par platformdirs ; la commande `serve` reste différée à T-004 ; l'action 2 d'ADR-001 est appliquée.
- **Pièges** : `Architecture_V2.md` est dans `docs/architecture/`. Vérifier si `just` est disponible ; sinon exécuter les commandes équivalentes `uv run`. `uv.lock` doit rester cohérent après tout changement de dépendance ; pytest traite les avertissements comme des erreurs.
- **Commandes utiles** : `uv sync` · `just check` · `just test` · `just fmt`
