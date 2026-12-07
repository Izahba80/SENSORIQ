# SensorIQ Next --- Architecture fonctionnelle

**Version :** 1.0 --- architecture logique, indépendante de la
technologie

## 1. Vue d'ensemble

SensorIQ Next est organisé autour d'un noyau commun de gestion des
données et d'exécution scientifique, entouré de modules fonctionnels.
Les modules consomment des jeux de données normalisés, déclarent leurs
exigences et produisent des artefacts traçables.

Le présent document décrit les responsabilités fonctionnelles. Il ne
fixe pas encore les frameworks, bases de données, protocoles internes ou
choix d'hébergement.

## 2. Couches fonctionnelles

### 2.1 Présentation et expérience utilisateur

-   Authentification et gestion de session.
-   Tableau de bord d'accueil.
-   Navigation latérale par modules.
-   Barre supérieure pour actions rapides, paramètres et notifications.
-   Onglets contextuels pour espaces, jeux de données et analyses
    ouvertes.
-   Internationalisation français/anglais.
-   Thèmes automatique, clair et sombre.
-   Accessibilité et préférences utilisateur.

### 2.2 Gestion des espaces de travail

-   Création, renommage, archivage et suppression contrôlée.
-   Isolation des ressources.
-   Membres et permissions dans le mode en ligne.
-   Métadonnées, activité et paramètres propres à l'espace.

### 2.3 Ingestion et registre des données

-   Import multi-fichiers.
-   Adaptateurs CSV, XLS/XLSX et JSON.
-   Inspection, prévisualisation, validation et import par blocs.
-   Détection des types et colonnes.
-   Registre des jeux de données, versions et provenance.
-   Gestion de la rétention et des fichiers originaux.

### 2.4 Modèle canonique des données

Le noyau expose une représentation logique commune sans imposer un
nombre fixe de colonnes. Elle comprend : - identité du jeu de données et
version ; - schéma dynamique des colonnes ; - type et rôle de chaque
colonne ; - unités et métadonnées éventuelles ; - dimensions et axes
pour les structures multidimensionnelles ; - références temporelles et
spatiales ; - provenance et historique ; - localisation physique ou
logique des données.

Les formats tabulaires, temporels, images, géospatiaux et
multidimensionnels peuvent nécessiter des adaptateurs spécialisés tout
en partageant le registre et la traçabilité.

### 2.5 Moteur de calcul et d'exécution

-   Planification des tâches.
-   Exécution synchrone ou en arrière-plan.
-   Traitement par blocs/flux.
-   Gestion des ressources et progression.
-   Annulation/reprise selon la sûreté de l'opération.
-   Capture des erreurs et journaux techniques.
-   Production d'artefacts versionnés.

### 2.6 Modules scientifiques

1.  Exploration, statistiques et visualisation.
2.  Qualité des données, anomalies et imputation.
3.  Pipelines de préparation et transformation.
4.  Machine learning et interprétabilité.
5.  Séries temporelles et prévision.
6.  Analyses multivariées.
7.  Traitement du signal.
8.  Calcul numérique, unités et métrologie.
9.  Gestion des expériences et protocoles.
10. Traitement d'images.
11. Géospatial et données multidimensionnelles.
12. Domaines spécialisés : agronomie, hydrologie, météorologie,
    environnement, télédétection et télémétrie.
13. Acquisition temps réel et connecteurs.

Chaque module expose ses exigences d'entrée, ses paramètres, ses
sorties, ses dépendances et ses tests de validation.

### 2.7 Rapports et exports

-   Génération de rapports PDF, Word et HTML.
-   Export de données et résultats CSV, XLSX, JSON et Parquet.
-   Export des graphiques.
-   Sélection de contenu.
-   Historique et régénération depuis une configuration conservée.

### 2.8 Traçabilité et métadonnées

-   Journal d'activité.
-   Registre de provenance.
-   Versions de données, pipelines, modèles et expériences.
-   Paramètres d'exécution.
-   Références bibliographiques.
-   Métadonnées scientifiques et métrologiques.
-   Reproductibilité.

### 2.9 Services transversaux

-   Identité, authentification et autorisations.
-   Confidentialité et consentement.
-   Notifications.
-   Automatisation et planification.
-   Sauvegarde/restauration.
-   Mises à jour.
-   Documentation et aide.
-   Gestion des extensions.
-   Diagnostics et maintenance.
-   Benchmarks.

## 3. Parcours fonctionnel principal

1.  L'utilisateur s'authentifie.
2.  Il ouvre ou crée un espace de travail.
3.  Il importe un ou plusieurs fichiers.
4.  Le système inspecte les structures et présente une prévisualisation.
5.  L'utilisateur confirme les options et l'import.
6.  Le registre crée un jeu de données avec schéma, provenance et
    version.
7.  L'utilisateur sélectionne une analyse ou construit un pipeline.
8.  Le moteur vérifie les types, rôles, unités, dimensions et prérequis.
9.  Le moteur exécute l'opération et produit un résultat distinct.
10. Les paramètres, versions, journaux et résultats sont enregistrés.
11. L'utilisateur explore, compare, rapporte ou exporte les résultats.

## 4. Parcours ML

1.  Sélection d'un jeu de données.
2.  Choix explicite de la cible et des variables.
3.  Vérification des types et de la compatibilité de la tâche.
4.  Configuration du prétraitement.
5.  Création d'une partition ou d'une validation adaptée.
6.  Ajustement du pipeline sur les données d'entraînement uniquement.
7.  Entraînement et évaluation.
8.  Comparaison des modèles et configurations.
9.  Sauvegarde du modèle avec schéma attendu, transformations et
    métriques.
10. Validation de compatibilité avant toute prédiction future.

## 5. Parcours de traitement du signal

1.  Sélection du signal et des canaux.
2.  Lecture des horodatages, fréquence d'échantillonnage et unités.
3.  Diagnostic de régularité et synchronisation.
4.  Choix de l'opération et des paramètres.
5.  Vérification des prérequis.
6.  Calcul sur une copie/branche dérivée.
7.  Comparaison avant/après et enregistrement de la méthode.
8.  Export et rapport éventuels.

## 6. Parcours temps réel

1.  Configuration explicite d'une source et de ses autorisations.
2.  Validation de la connexion.
3.  Réception des messages et horodatages disponibles.
4.  Contrôle des doublons, retards et ordre temporel.
5.  Traitement par fenêtres ou stockage continu.
6.  Visualisation, détection et notification.
7.  Historique des interruptions et état de la source.
8.  Export ou analyse ultérieure des données conservées.

## 7. Contrats entre modules

Tout module scientifique doit déclarer : - types de données acceptés ; -
rôles de colonnes requis ; - métadonnées nécessaires ; - paramètres
configurables et valeurs par défaut ; - algorithmes et versions utilisés
; - format des sorties ; - erreurs et avertissements possibles ; -
consommation estimée ou mesurée des ressources ; - règles de
conservation et de provenance ; - tests scientifiques et techniques.

## 8. Séparation local / en ligne

Le noyau fonctionnel est commun. Le mode local utilise un stockage local
et une identité locale simple. Le mode en ligne ajoute les services
d'accès distant, comptes, permissions, TLS et exploitation serveur. Les
deux environnements ne partagent pas automatiquement leurs données. Une
fonction de transfert/synchronisation future devra être explicite,
authentifiée et traçable.

## 9. Éléments à préciser dans l'architecture technique

-   Technologies de présentation et d'exécution.
-   Moteur de stockage tabulaire et multidimensionnel.
-   Formats internes et stratégie de versions.
-   File de tâches et concurrence.
-   Isolation des processus et extensions.
-   Déploiement desktop/local/serveur.
-   Gestion des identités et secrets.
-   Observabilité, sauvegarde et mises à jour.
-   Contrats API et compatibilité des plugins.
