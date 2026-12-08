# ADR-005 : Stockage tabulaire Parquet et DuckDB

**Statut :** Acceptée (T-007)
**Date :** 2026-12-08
**Décideur :** architecte du projet (assistant, par délégation) ; validation : spike S1

## Contexte

Les jeux tabulaires doivent rester immuables, fonctionner hors ligne sur Windows/Linux et être
analysables jusqu'à 10 millions de lignes sans charger systématiquement l'ensemble en mémoire.
L'architecture v2.0 propose Parquet adressé par contenu et DuckDB éphémère, sous réserve d'un
prototype et d'un benchmark.

## Décision

Retenir Parquet avec compression Zstandard comme format initial des versions tabulaires, et une
connexion DuckDB en mémoire par exécution pour les requêtes. Les fichiers Parquet sont immuables,
identifiés par SHA-256 et produits dans un dossier temporaire avant promotion ; aucun fichier de
base DuckDB durable n'est requis.

## Options envisagées

| Option | Avantages | Inconvénients |
|---|---|---|
| Parquet + DuckDB (retenue) | Format colonne interopérable, requêtes locales, traitement au-delà de la RAM | Réglages de mémoire et tailles de groupes de lignes à surveiller |
| Tables SQLite | Déjà disponible pour les métadonnées, déploiement simple | Peu adaptées aux scans analytiques et aux grandes tables |
| HDF5 ou Zarr | Adaptés à certains formats scientifiques multidimensionnels | Ne remplacent pas le besoin tabulaire courant ; cas d'usage distincts |
| DuckDB persistant ou Polars en parallèle | Index et options de calcul supplémentaires | État à sauvegarder ou paradigmes redondants à maintenir |

## Analyse des compromis

Le prototype utilise des groupes de lignes de 100 000 lignes, `ZSTD`, une connexion en mémoire,
un plafond mémoire explicite et le répertoire de travail local pour les débordements. L'auto-
installation et l'auto-chargement d'extensions DuckDB sont désactivés. Ce réglage est un point de
départ : la taille des groupes, les limites de ressources et le découpage en plusieurs fichiers
seront revus avec les imports réels et les tests S2.

Le choix ne prétend pas garantir les mêmes performances pour tous les matériels, largeurs,
types ou algorithmes. Les images et données multidimensionnelles restent hors de cette décision.
DuckDB et psutil restent des dépendances de développement pour le spike ; leur intégration à
l'exécution applicative sera faite avec le port de stockage.

## Conséquences

- Les versions tabulaires peuvent être lues sans modifier leur source ; la provenance et
  l'empreinte sont conservées dans les métadonnées.
- Les requêtes doivent rester structurées et les identifiants de colonnes résolus par le schéma.
- Les tests de performance suivants doivent documenter largeur, types, taux de valeurs manquantes,
  matériel et limites de mémoire.
- La décision sera réévaluée si les imports réels, la concurrence ou les besoins de stockage
  multidimensionnel invalident ces mesures.

## Validation

T-007 a exécuté les 18 combinaisons prévues (1 M et 10 M de lignes ; 5, 20 et 100 colonnes ; 0 %,
5 % et 30 % de valeurs manquantes), plus le cas objectif 10 M × 10. Chaque combinaison a une
répétition, une graine fixe (20261208) et des contrôles de lignes, types et valeurs manquantes.
Rapport reproductible : [`s1-windows-2026-12-08.json`](../../benchmarks/results/s1-windows-2026-12-08.json).

Environnement : Windows 11, Python 3.12.16, DuckDB 2.0.1, Intel Core i5-1135G7 (4 cœurs physiques,
8 logiques), 16 Gio de RAM, 4 threads DuckDB et limite mémoire de 2 395 Mio. Mesure RSS du processus
principal échantillonnée toutes les 20 ms.

- Cas objectif 10 M × 10, 0 % manquant : CSV vers Parquet en 6,10 s, `SUMMARIZE` en 4,20 s,
  pic RSS de 0,56 Gio. Les seuils de travail du §17 (< 180 s, < 30 s, ≤ 1,5 Gio) sont atteints.
- Cas large 10 M × 100, 0 % manquant : conversion en 90,62 s, résumé en 40,44 s, pic RSS de
  1,27 Gio. Le résumé dépasse 30 s à cette largeur ; cette cible est définie pour 10 colonnes,
  pas 100.
- Cas 1 M × 100 : conversion en 12,91 s au maximum des trois taux de valeurs manquantes, sous
  l'objectif initial de 20 s.

Il s'agit d'une répétition sur un seul poste avec des données synthétiques ; ces mesures ne sont
pas une promesse de performance générale et ne qualifient pas encore les formats CSV malformés.

## Actions

1. [x] Créer le générateur et le banc reproductibles, avec sortie temporaire hors du dépôt.
2. [x] Mesurer la matrice S1 et consigner les ressources, temps et empreintes.
3. [ ] Intégrer le format au port de stockage applicatif lors de la tranche d'import.
