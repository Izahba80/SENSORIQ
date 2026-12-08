# Registre des décisions d'architecture

**Statuts.** *Acceptée* : appliquée, avec son fichier dans ce dossier. *Proposée* : raisonnable sans essai ; devient acceptée quand la tâche qui l'applique est terminée (au plus tard à la revue G0, T-010). *À valider* : spike obligatoire avant acceptation. *Différée* : décidée à l'échéance indiquée.

Un ADR n'a son propre fichier qu'une fois accepté ; avant cela, sa description est dans l'architecture v2.0 (§1 et §4). Modèle : [`0000-template.md`](0000-template.md).

| ADR | Décision | Statut |
|---|---|---|
| [001](0001-monolithe-modulaire.md) | Monolithe modulaire + processus workers | Acceptée (T-001) |
| [002](0002-python-uv-typage-strict.md) | Python 3.12, uv, typage strict (mypy), ruff | Acceptée (T-001) |
| 003 | API REST /api/v1 en FastAPI + Pydantic ; SSE et WebSocket | Proposée |
| [004](0004-stockage-metadonnees.md) | Métadonnées : SQLite (local) / PostgreSQL (en ligne) via SQLAlchemy 2 + Alembic | Acceptée (T-003) |
| [005](0005-stockage-tabulaire-parquet-duckdb.md) | Données tabulaires : Parquet immuable adressé par contenu, interrogé par un DuckDB éphémère | Acceptée (T-007) |
| [006](0006-schema-dynamique-identifiants-stables.md) | Schéma dynamique : colonnes physiques à identifiants stables (c001...) | Acceptée (T-007) |
| 007 | Exécutions : file en base + workers en processus, annulation coopérative | À valider (S2) |
| 008 | Contrat de module (SDK) + tests de contrat communs | Proposée |
| [009](0009-interface-spa-react-typescript.md) | Interface : SPA React + TypeScript servie par l'API | Acceptée (T-006) |
| 010 | Graphiques : spécifications Vega-Lite (JSON) + vl-convert, agrégation côté serveur | À valider (S3) |
| 011 | Authentification maison sur argon2id + sessions serveur ; jeton de lancement en local | Proposée |
| 012 | Distribution : lanceur + navigateur, puis PyInstaller + pywebview ; Docker en ligne | À valider (S4) |
| 013 | Extensions : trois niveaux de confiance, isolation par processus | Différée (phase 11, S5) |
| 014 | Temps réel : collecteurs séparés, micro-lots vers Parquet | Différée (phase 10) |
| 015 | Rapports : modèle intermédiaire commun vers HTML, PDF, DOCX | Différée (phase 11, S6) |
| 016 | Modèles ML : skops ou joblib signé, jamais de pickle non vérifié | Proposée |
| 017 | Temps : UTC en interne + fuseau d'origine conservé ; tzdata embarqué | Proposée |
| 018 | Licences : cœur 100 % permissif ; GPL/AGPL exclues ou isolées en processus externe | Proposée |
