# ADR-002 : Python 3.12, uv, typage strict et outillage de qualité

**Statut :** Acceptée (T-001)
**Date :** 2026-12-05
**Décideur :** architecte du projet (Claude, par délégation) ; validation : propriétaire du projet

## Contexte

Toutes les méthodes du cahier des charges (statistiques, ML, séries temporelles, signal, géospatial) ont une implémentation mûre en Python. Le projet doit être reproductible, développé sous Linux/WSL et exécuté sous Windows, avec un développeur unique et des assistants de code.

## Décision

Python 3.12 (`.python-version` ; `requires-python >= 3.12`) ; **uv** pour l'environnement et le verrouillage (`uv.lock` commité, CI en `uv sync --locked`) ; hatchling comme moteur de construction ; **ruff** (format et analyse, y compris les règles de sécurité `S`) ; **mypy en mode strict** ; **pytest** (avertissements traités comme erreurs) ; pre-commit ; `justfile` pour les commandes courantes.

## Options envisagées

| Option | Avantages | Inconvénients |
|---|---|---|
| A : pip + venv + pip-tools | omniprésent | plusieurs outils, verrouillage manuel |
| B : Poetry | verrouillage intégré | plus lent, écosystème distinct |
| C : conda | binaires scientifiques faciles | environnement lourd, hors du flux de paquetage choisi (ADR-012) |
| D : uv (retenue) | un seul outil, rapide, verrouillage avec empreintes | outil récent ; dépendance à son format de verrouillage |

## Analyse des compromis

uv réduit le nombre d'outils et rend la CI rapide ; le risque (outil jeune) est borné car `pyproject.toml` reste standard et peut être utilisé avec pip.

## Conséquences

- `uv.lock` doit être commité et régénéré (`uv lock`) à chaque changement de dépendance.
- Python 3.12 est maintenu jusqu'en octobre 2028 : réévaluer chaque année.
- Le paquetage des bibliothèques natives (DuckDB, scikit-learn, GDAL) reste à valider par le spike S4.

## Validation

- T-001 : format, analyse, types, contrats d'architecture et tests passent sous Linux (Python 3.12.3) ; pre-commit s'exécute sans modification.
- **En attente** : première CI verte sous Windows.

## Actions

1. [ ] Confirmer la CI verte sous Windows au premier push.
