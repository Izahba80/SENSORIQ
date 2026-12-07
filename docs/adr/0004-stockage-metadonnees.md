# ADR-004 : Stockage des métadonnées SQLite et PostgreSQL

**Statut :** Acceptée (T-003)
**Date :** 2026-12-07
**Décideur :** architecte du projet (assistant, par délégation) ; validation : propriétaire du projet

## Contexte

Les métadonnées doivent fonctionner hors ligne sur Windows et Linux, puis en mode en ligne
multi-utilisateur. Le schéma doit rester partagé entre les deux modes, versionné et couvert par
des tests d'intégration.

## Décision

Utiliser SQLAlchemy 2 et Alembic avec SQLite en local et PostgreSQL en ligne. Maintenir un même
modèle de persistance et des migrations communes, avec des types portables et les garde-fous
spécifiques requis par chaque moteur.

## Options envisagées

| Option | Avantages | Inconvénients |
|---|---|---|
| A : SQLite partout | simple, hors ligne | inadapté au service multi-utilisateur |
| B : PostgreSQL partout | moteur unique, concurrence élevée | installation locale disproportionnée |
| C : SQLite local et PostgreSQL en ligne (retenue) | usage local léger, service concurrent | impose de tester les deux moteurs |

## Analyse des compromis

SQLAlchemy et Alembic fournissent un port commun et des migrations explicites. Les différences
de types sont limitées aux implémentations de UUID et JSON ; les tests d'intégration sur les deux
moteurs détectent les divergences. SQLite active les clés étrangères, WAL et `busy_timeout`, et
les écritures prennent un verrou immédiat. Les événements d'audit sont rendus append-only par
déclencheurs propres à chaque moteur.

## Conséquences

- Le mode local ne requiert pas de serveur de base de données.
- Les tests de migration et de persistance doivent continuer à s'exécuter sur SQLite et
  PostgreSQL.
- Toute nouvelle différence de dialecte doit rester dans l'adaptateur ou les migrations.
- Réexaminer ce choix si les contraintes de concurrence ou d'exploitation changent.

## Validation

- T-003 : migration aller-retour et tests des contraintes, du WAL, des clés étrangères, de
  l'isolation des espaces et de l'audit append-only sur SQLite.
- Le job PostgreSQL de la CI a exécuté avec succès la migration et les tests du port, des types
  JSONB/UUID et des déclencheurs d'audit.
- CI du commit `dd4592215fe67d44b9d88918af92654e0df3adef` verte sur Ubuntu, Windows et
  PostgreSQL (run 3, 2026-12-07).
- Vérifications locales : Ruff, mypy strict, contrats d'architecture et suite pytest
  (29 réussis, test PostgreSQL ignoré localement faute d'URL dédiée).

## Actions

1. [x] Ajouter les tests SQLite et PostgreSQL à la CI.
2. [x] Vérifier la migration et les déclencheurs sur les deux moteurs.
