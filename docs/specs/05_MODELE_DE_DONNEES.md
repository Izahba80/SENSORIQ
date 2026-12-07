# SensorIQ Next --- Modèle de données conceptuel

**Version :** 1.0 --- modèle conceptuel logique\
**Important :** ce document ne constitue pas encore un schéma SQL
physique.

## 1. Principes

-   Le modèle est centré sur les espaces de travail.
-   Les colonnes sont dynamiques et décrites par métadonnées.
-   Les données originales, données dérivées et résultats sont
    distincts.
-   Les opérations sont versionnées et traçables.
-   Le modèle doit accueillir des données tabulaires, temporelles,
    géospatiales, images et multidimensionnelles.
-   Les identifiants internes sont stables et indépendants des noms de
    fichiers/colonnes.

## 2. Entités principales

### 2.1 Utilisateur (`User`)

Attributs conceptuels : identifiant, nom de compte, empreinte du mot de
passe, état, dates de création/modification, paramètres de sécurité et
langue. Aucun mot de passe en clair.

### 2.2 Session (`Session`)

Identifiant, utilisateur, création, expiration, révocation, informations
techniques minimisées et empreinte de jeton si applicable.

### 2.3 Espace de travail (`Workspace`)

Identifiant, nom, description, propriétaire, état, dates, paramètres,
politique de rétention et métadonnées scientifiques.

### 2.4 Membre et rôle (`WorkspaceMember`, `Role`, `Permission`)

Lien utilisateur-espace, rôle et permissions. Les rôles initiaux peuvent
être simples, mais le modèle permet une granularité ultérieure.

### 2.5 Fichier source (`SourceFile`)

Identifiant, nom original, format, taille, empreinte d'intégrité, date
d'import, origine, emplacement de stockage, état de conservation et
espace de travail.

### 2.6 Import (`ImportJob`)

Identifiant, source(s), options de parsing, feuille, séparateur,
encodage, en-tête, format de date, état, progression, compteurs, erreurs
et avertissements.

### 2.7 Jeu de données (`Dataset`)

Identifiant, espace, nom, description, type de contenu, version
courante, dimensions, provenance, dates, unités/références générales et
état.

### 2.8 Version de jeu de données (`DatasetVersion`)

Identifiant, jeu parent, numéro/version, stockage, empreinte, nombre de
lignes/colonnes, schéma associé, source parent, transformation
d'origine, date et auteur.

### 2.9 Définition de colonne (`ColumnDefinition`)

Identifiant stable, identifiant de version, nom source, nom affiché,
type détecté, type confirmé, rôle, unité, description, valeurs
possibles, règles et position d'origine.

Le nombre de définitions de colonnes n'est pas fixé. Les noms peuvent
être personnalisés.

### 2.10 Métadonnées scientifiques (`ScientificMetadata`)

Clé, valeur structurée, unité, source, auteur/producteur, période,
conditions, méthode, licence/restrictions et historique. Les métadonnées
peuvent être attachées à un espace, jeu, version, colonne, expérience ou
résultat.

### 2.11 Exécution (`Execution`)

Identifiant, type d'opération, espace, entrée(s), sortie(s), état,
dates, durée, ressources, version du logiciel/algorithme, paramètres,
journaux et erreur éventuelle.

### 2.12 Analyse (`Analysis`)

Type, jeu/version d'entrée, variables sélectionnées, méthode,
paramètres, résultats, visualisations, exécution associée et
interprétation.

### 2.13 Pipeline (`Pipeline`, `PipelineVersion`, `PipelineStep`, `PipelineRun`)

Définition, versions, étapes ordonnées, paramètres, dépendances,
compatibilités, exécutions et résultats.

### 2.14 Modèle ML (`MLModel`, `ModelVersion`, `TrainingRun`)

Famille, tâche, version, paramètres, cible, variables, transformations,
métriques, partition, validation, dépendances, artefact sérialisé, date
et provenance.

### 2.15 Prédiction (`PredictionRun`)

Modèle/version, données d'entrée, sorties, probabilités si disponibles,
dates, statut, historique et distinction entre prédiction et
observation.

### 2.16 Expérience (`Experiment`, `ExperimentTrial`)

Objectifs, hypothèses, protocole, variables, groupes, répétitions,
conditions, randomisation, essais, méthodes et résultats.

### 2.17 Rapport et export (`Report`, `ExportJob`)

Type, modèle de rapport, sections, formats, jeux et analyses sources,
date, paramètres, emplacement, état et empreinte.

### 2.18 Notification (`Notification`)

Catégorie, priorité, message, origine, destinataire, état de lecture,
date et action recommandée.

### 2.19 Automatisation (`Automation`, `AutomationRun`)

Déclencheur, planification, configuration, état activé,
dernière/prochaine exécution, historique, résultat et erreurs.

### 2.20 Connecteur (`Connector`, `ConnectorCredentialRef`, `TransferLog`)

Type, configuration non secrète, permissions, état, référence sécurisée
aux secrets, événements et journal des transferts.

### 2.21 Référence bibliographique (`Reference`)

Auteurs, titre, année, publication, DOI/URL, identifiants, format
importé et provenance. Lien plusieurs-à-plusieurs avec analyses,
expériences, rapports et méthodes.

### 2.22 Métrologie (`CalibrationRecord`, `UncertaintyRecord`)

Étalon/référence, instrument ou source de mesure, courbe/fonction,
coefficients, certificat, validité, corrections, incertitudes, méthode,
hypothèses et historique.

### 2.23 Artefact (`Artifact`)

Fichier ou objet produit : graphique, rapport, modèle, image
transformée, export, archive ou résultat scientifique. Métadonnées, type
MIME, taille, empreinte, emplacement et rétention.

### 2.24 Journal d'activité (`AuditEvent`)

Acteur, action, ressource, date, résultat, contexte minimal et
informations non sensibles. Ne jamais enregistrer mots de passe, jetons
ou secrets.

## 3. Relations conceptuelles

-   Un utilisateur peut posséder plusieurs espaces.
-   Un espace contient plusieurs fichiers sources, imports, jeux de
    données, versions, analyses, pipelines, modèles, expériences,
    rapports et artefacts.
-   Un jeu de données possède une ou plusieurs versions.
-   Une version possède un schéma dynamique composé de plusieurs
    définitions de colonnes.
-   Une exécution consomme zéro ou plusieurs entrées et produit zéro ou
    plusieurs sorties.
-   Une analyse référence une exécution.
-   Un pipeline possède plusieurs versions ; une version contient des
    étapes ordonnées.
-   Un modèle possède plusieurs versions ; chaque entraînement produit
    une version ou un candidat évalué.
-   Une expérience contient plusieurs essais.
-   Les références bibliographiques peuvent être liées à plusieurs
    objets scientifiques.
-   Les notifications sont adressées à un utilisateur ou à un contexte
    autorisé.
-   Les connecteurs produisent des événements et transferts traçables.

## 4. Gestion des versions et provenance

Chaque artefact dérivé doit permettre de remonter : - au jeu de données
et à sa version d'entrée ; - aux fichiers sources lorsque conservés ; -
aux colonnes utilisées ; - aux étapes de transformation ; - aux
paramètres ; - à la version de l'algorithme et du logiciel ; - à
l'utilisateur ou à l'automatisation déclencheuse ; - à la date, durée,
état et erreurs.

Une branche dérivée ne modifie pas sa source. Les opérations de
suppression suivent une politique de rétention et de dépendances.

## 5. Types de données et structures

Le modèle doit pouvoir référencer : - tables à schéma dynamique ; -
séries temporelles ; - signaux multicanaux ; - images et collections
d'images ; - géométries et rasters géospatiaux ; - tableaux/cubes
multidimensionnels.

Les données volumineuses peuvent être stockées dans des fichiers ou
objets externes à la base de métadonnées, référencés par URI interne,
empreinte et format. Le stockage physique est à choisir après benchmark.

## 6. Sécurité et isolation

Chaque ressource possède un contexte d'espace de travail et une
politique d'accès. Les chemins physiques ne sont pas exposés directement
aux utilisateurs en ligne. Les secrets de connecteurs sont référencés
par un mécanisme sécurisé et exclus des exports/journaux. Les
suppressions doivent traiter les dépendances et les sauvegardes
conformément à la politique définie.

## 7. Points à préciser au modèle physique

-   Choix du moteur transactionnel.
-   Stratégie de stockage des tables volumineuses.
-   Stockage d'images et d'objets binaires.
-   Gestion des versions et déduplication.
-   Sérialisation des paramètres et résultats.
-   Indexation des métadonnées temporelles/spatiales.
-   Stratégie de suppression et rétention.
-   Contrôle d'accès au niveau ligne/objet si nécessaire.
-   Migration et compatibilité ascendante.
