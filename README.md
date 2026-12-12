# SensorIQ Next

Plateforme modulaire d'analyse de données scientifiques et instrumentales : import, exploration, contrôle qualité, modélisation et rapports. Cible Windows et Linux ; fonctionnement local et hors ligne par défaut.

> **État du projet :** le socle initial T-001 à T-007 est terminé. Il comprend l'architecture modulaire, la persistance des métadonnées, l'API locale sécurisée, le squelette de l'interface React/TypeScript et les spikes S1 de stockage tabulaire (Parquet/DuckDB) et de schéma dynamique. Les modules scientifiques et le pipeline complet d'import ne sont pas encore implémentés. Voir [docs/HANDOFF.md](docs/HANDOFF.md) pour l'état exact.

## Prérequis

- Python 3.12 et [uv](https://docs.astral.sh/uv/)
- Git
- Node.js 22 et npm pour travailler sur l'interface
- [just](https://github.com/casey/just), facultatif

## Installation et démarrage

    uv sync --locked
    uv run sensoriq --version
    uv run pytest
    uv run sensoriq serve

Le serveur reste lié à `127.0.0.1:8000`. L'interface compilée est servie par FastAPI ; le schéma OpenAPI est disponible localement sur `/openapi.json` et le contrôle de vie sur `/health`. Les pages Swagger/ReDoc par défaut sont désactivées car elles chargent des ressources depuis un CDN, incompatible avec le fonctionnement hors ligne. Utiliser le démarrage `sensoriq serve` pour le bootstrap de session locale. Ne pas exposer directement le serveur sur une interface réseau.

## Contrôles Python

    just check

Sans `just` :

    uv run ruff format --check
    uv run ruff check
    uv run mypy
    uv run lint-imports
    uv run pytest

`just check` couvre le code Python (format, lint, typage, architecture et tests). La CI exécute aussi les contrôles front-end et les tests d'intégration PostgreSQL.

## Audit des dépendances Python

Audit du verrou de dépendances, y compris les groupes du projet :

    uv audit --frozen

Cette commande nécessite un accès réseau et utilise l'audit natif de uv. Dans la version 0.13.13, la fonctionnalité est encore expérimentale ; consulter les résultats et surveiller les changements de commande avant de l'intégrer à d'autres scripts.

## Interface web

Depuis `web/` :

    npm ci
    npm run lint
    npm run build
    npm audit

Le build génère le client TypeScript depuis le schéma OpenAPI et produit le bundle intégré au paquet Python sous `src/sensoriq/_web/`. Aucun CDN n'est requis à l'exécution.

## Structure

    src/sensoriq/   sdk · domain · application · adapters · modules · api · cli
    tests/          unit · architecture · integration · scientific · performance · security · e2e
    docs/           HANDOFF.md · adr/ · architecture/ · specs/ · tasks/
    migrations/     migrations Alembic
    benchmarks/     spikes et résultats reproductibles
    web/            React + TypeScript + Vite

SensorIQ suit un monolithe modulaire. Les contrats d'import sont vérifiés par `lint-imports` ; voir [ADR-001](docs/adr/0001-monolithe-modulaire.md).

## Décisions d'architecture

- Métadonnées : SQLite local / PostgreSQL en ligne, SQLAlchemy 2 et Alembic ([ADR-004](docs/adr/0004-stockage-metadonnees.md)).
- Données tabulaires : Parquet immuable et DuckDB éphémère ([ADR-005](docs/adr/0005-stockage-tabulaire-parquet-duckdb.md)).
- Colonnes : identifiants physiques stables et métadonnées séparées ([ADR-006](docs/adr/0006-schema-dynamique-identifiants-stables.md)).
- Interface : SPA React + TypeScript servie par l'API ([ADR-009](docs/adr/0009-interface-spa-react-typescript.md)).
- File d'exécutions/workers : ADR-007 reste à valider par le spike S2 (T-008). Ne pas considérer cette architecture comme acceptée avant la conclusion du spike.

## Documentation de référence

- [État courant et prochaine tâche](docs/HANDOFF.md)
- [Registre de revue corrective et stabilisation](docs/QUALITY_REVIEW.md)
- [Registre des ADR](docs/adr/README.md)
- [Architecture technique v2.0](docs/architecture/architecture_V2.md)
- [Fiches de tâches](docs/tasks/)
- [Spécifications fonctionnelles v1.0](docs/specs/)
- [Consignes contributeurs et assistants](AGENTS.md)

En cas de contradiction : ADR acceptée > architecture technique v2.0 > spécifications v1.0. Une tâche est terminée uniquement lorsque code, tests, contrôles et documentation sont cohérents.

## Licence

Licence à décider avant toute distribution publique. Le paquet est marqué `Private :: Do Not Upload` pour éviter une publication accidentelle.
