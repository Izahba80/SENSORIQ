# ADR-006 : Schéma dynamique à identifiants physiques stables

**Statut :** Acceptée (T-007)
**Date :** 2026-12-08
**Décideur :** architecte du projet (assistant, par délégation) ; validation : spike S1

## Contexte

Les colonnes d'un jeu scientifique sont dynamiques et leurs noms peuvent être inconnus, dupliqués,
renommés ou incompatibles avec les règles d'identifiants SQL. L'architecture v2.0 propose des
identifiants physiques stables (`c001`, `c002`, ...) et conserve les noms, types confirmés, rôles
et unités en métadonnées.

## Décision

Utiliser des identifiants physiques stables dans les fichiers Parquet. Conserver séparément le nom
d'origine, le nom affiché et les attributs métier dans les métadonnées du schéma de version ; un
renommage d'affichage ne réécrit pas le fichier tabulaire.

## Options envisagées

| Option | Avantages | Inconvénients |
|---|---|---|
| Identifiants physiques stables (retenue) | Indépendants des noms utilisateur, stables pour les requêtes structurées | Nécessite une jointure explicite avec les métadonnées |
| Noms source comme colonnes physiques | Lecture directe et simple à inspecter | Collisions, caractères spéciaux, renommage et évolution plus complexes |
| Ligne JSON ou colonnes semi-structurées | Schéma libre | Requêtes et validation des colonnes moins directes |

## Analyse des compromis

Le prototype a généré des colonnes physiques `c001` à `c100` avec types numériques, temporels,
booléens et texte. Les noms physiques et types relus depuis Parquet correspondent aux identifiants
attendus. Pour tester la séparation, le nom affiché de `c003` est modifié dans la métadonnée
prototype, puis l'empreinte SHA-256 du fichier est comparée : elle reste identique.

Le prototype valide le contrat de représentation, pas encore son implémentation persistante dans
`column_definition`. Les changements de rôle, d'unité ou de nom doivent être historisés dans les
métadonnées et la provenance ; ils ne changent pas les octets Parquet. Un changement nécessitant
une conversion de valeurs crée une nouvelle version de données.

## Conséquences

- Toute requête reçoit des identifiants validés par le schéma ; les noms fournis par l'utilisateur
  ne sont jamais interpolés comme identifiants SQL.
- Le registre de métadonnées porte la correspondance entre identifiant physique et noms source et
  affiché, type détecté/confirmé, rôle et unité.
- Les identifiants physiques ne sont pas réutilisés pour désigner une autre colonne d'une même
  version.
- L'import et la persistance de cette correspondance restent à implémenter dans la phase 2.

## Validation

La matrice T-007 couvre 18 combinaisons de tailles, largeurs et taux de valeurs manquantes, plus le
cas objectif 10 M × 10. Chaque cas valide le nombre de lignes, le taux exact de valeurs manquantes
des colonnes de mesure, les types physiques et la conservation de l'empreinte après un renommage
de métadonnée. Le test d'intégration sur petit jeu vérifie aussi la génération déterministe et
l'absence de fichiers temporaires résiduels.

Rapport : [`s1-windows-2026-12-08.json`](../../benchmarks/results/s1-windows-2026-12-08.json).
Les valeurs manquantes ne s'appliquent pas aux colonnes d'identifiant et d'horodatage, afin de
préserver la clé de ligne et l'axe de l'agrégation temporelle.

## Actions

1. [x] Valider la représentation physique par identifiants stables dans le spike S1.
2. [ ] Implémenter la correspondance persistante dans le modèle de métadonnées à l'import.
3. [ ] Ajouter tests de migration et de versionnage des renommages dans la phase 2.
