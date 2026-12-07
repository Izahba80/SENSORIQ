# ADR-001 : Monolithe modulaire et processus workers

**Statut :** Acceptée (T-001)
**Date :** 2026-12-05
**Décideur :** architecte du projet (Claude, par délégation) ; validation : propriétaire du projet

## Contexte

Un développeur unique, par séances courtes, doit livrer un produit qui tourne à l'identique en local (hors ligne, Windows et Linux) et en ligne. Le document 04 (§13) interdit de figer prématurément une architecture de microservices. Les calculs scientifiques doivent rester testables sans base de données ni réseau.

## Décision

Un seul paquet Python, `sensoriq`, découpé en sous-paquets aux responsabilités et aux règles d'import strictes. Les traitements lourds tournent dans des **processus séparés** (api, workers, plus tard scheduler et collecteurs) lancés depuis la même base de code. Les frontières sont **vérifiées automatiquement** par import-linter (contrats dans `pyproject.toml`, test pytest et étape de CI).

| Sous-paquet | Rôle | Peut importer |
|---|---|---|
| `sdk` | contrat de module : types et protocoles stables, vocabulaire partagé | aucun autre sous-paquet |
| `domain` | entités, règles métier, invariants (Python pur) | `sdk` |
| `application` | cas d'usage, permissions, orchestration ; définit les ports | `domain`, `sdk` |
| `adapters` | implémentent les ports (SQL, objets, DuckDB, file, secrets) | `application`, `domain`, `sdk` ; jamais `api` |
| `api` | HTTP, schémas, SSE, WebSocket | `application`, `domain`, `sdk` ; jamais `adapters` ni `modules` |
| `modules` | modules scientifiques | `sdk` et bibliothèques numériques seulement |
| `cli` | ligne de commande et **racine de composition** | tout, y compris `modules` |

Précision par rapport au document d'architecture v2.0 (§3) : le domaine peut importer le SDK, car le vocabulaire partagé (types de colonnes, rôles) vit dans le SDK pour que les extensions n'aient besoin de rien d'autre.

## Options envisagées

| Option | Avantages | Inconvénients |
|---|---|---|
| A : microservices | mise à l'échelle indépendante | exploitation lourde, déploiement local difficile, coût disproportionné pour un développeur seul |
| B : monolithe modulaire (retenue) | un seul déploiement, tests simples, frontières vérifiées | discipline nécessaire ; tout concept partagé doit être placé dans `sdk` |
| C : scripts et notebooks | démarrage immédiat | pas de contrats, pas de reproductibilité, ingérable à l'échelle du cahier des charges |

## Analyse des compromis

Le gain principal est que le même code sert le local et le en-ligne, et que les calculs se testent seuls. Le coût est la discipline de dépendance : elle est mécanisée pour ne pas reposer sur la mémoire du développeur ou de l'assistant.

## Conséquences

- Plus facile : tester un module sans infrastructure ; extraire un composant plus tard si un besoin d'échelle est démontré.
- Plus difficile : deux sous-paquets ne peuvent pas partager de code sans passer par un niveau inférieur ; le câblage se fait dans `cli`.
- À réexaminer : séparation en services seulement sur besoin d'échelle démontré par mesure.

## Validation

- `just arch` : 3 contrats respectés ; repris par `tests/architecture/test_import_contracts.py` et par la CI.
- Les contrats ont été vérifiés sur trois violations volontaires le 2026-12-05 (domaine vers application, module vers domaine, api vers adapters) : tous trois ont échoué, puis le dépôt a été remis à l'état propre.

## Actions

1. [x] Contrats de couches et d'isolation des modules.
2. [x] Ajouter un contrat interdisant les frameworks d'infrastructure dans le domaine et l'application ; la validation Pydantic des réglages reste permise (T-002).
