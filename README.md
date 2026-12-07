# SensorIQ Next

Plateforme d'analyse de données scientifiques et instrumentales : import, exploration, qualité, modélisation, rapports. Elle fonctionne **hors ligne** en local (Windows et Linux) et, plus tard, en ligne.

> **État : phase 0 (cadrage et squelette).** Rien d'utilisable pour l'analyse n'existe encore. L'avancement est dans [`docs/HANDOFF.md`](docs/HANDOFF.md).

## Démarrage rapide (moins de 5 minutes)

Prérequis : [uv](https://docs.astral.sh/uv/) et Git. Facultatif : [just](https://github.com/casey/just).

```bash
uv sync                      # crée l'environnement et installe les dépendances verrouillées
uv run sensoriq --version    # première réussite : affiche la version
uv run pytest                # lance les tests
uv run sensoriq serve        # démarre l'API sur 127.0.0.1:8000
```

## Commandes

| Commande | Rôle |
|---|---|
| `just check` | format, analyse statique, types, contrats d'architecture et tests : à lancer avant et après chaque tâche |
| `just fmt` | formate le code |
| `just test` | lance les tests seuls |
| `uv run sensoriq info` | affiche la version, l'environnement et les réglages actifs |
| `uv run sensoriq info --json` | affiche les mêmes informations en JSON |
| `uv run sensoriq serve [--data-root CHEMIN]` | migre la base locale et démarre l'API sur `127.0.0.1:8000` |

Sans `just`, les équivalents sont dans le fichier `justfile` (chaque recette est une commande `uv run ...`).

La documentation interactive est disponible sur `http://127.0.0.1:8000/docs` et le contrôle de
santé sur `http://127.0.0.1:8000/health`. Les routes `/api/v1/workspaces` exigent une identité ;
elles répondent `401` jusqu'à l'ajout du jeton local prévu en T-005.

## Structure

```
src/sensoriq/   sdk · domain · application · adapters · modules · api · cli
tests/          unit · architecture · integration · scientific · performance · security · e2e
docs/           HANDOFF.md · adr/ · tasks/ · specs/ · architecture/
web/            interface (à partir de T-006)
```

Les règles de dépendance entre sous-paquets sont vérifiées automatiquement (`just arch`) : voir [`docs/adr/0001-monolithe-modulaire.md`](docs/adr/0001-monolithe-modulaire.md).

## Documentation

- [`docs/HANDOFF.md`](docs/HANDOFF.md) : état courant et prochaine tâche.
- [`docs/adr/README.md`](docs/adr/README.md) : registre des décisions d'architecture et leur statut.
- [`docs/tasks/`](docs/tasks/) : fiches de tâches (comportement attendu, tests, critères d'acceptation).
- [`docs/specs/`](docs/specs/) : cadrage v1.0 (cahier des charges, règles métier, architectures, modèle de données, plan, stratégie de test).

## Contribuer

Une séance = une tâche terminée, testée et documentée. Le rituel et les règles (y compris pour les assistants de code) sont dans [`AGENTS.md`](AGENTS.md).

## Licence

À décider avant la première distribution publique. Le paquet est marqué « Private :: Do Not Upload » pour éviter toute publication accidentelle.
