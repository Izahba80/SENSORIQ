# SensorIQ Next --- Cahier des charges

**Version :** 1.0 --- base de cadrage fonctionnel\
**Date :** 4 décembre 2026\
**Statut :** document de référence à valider avant conception détaillée

## 1. Présentation du projet

SensorIQ Next est une application scientifique destinée à importer,
organiser, explorer, traiter, analyser et valoriser des données
instrumentales et scientifiques générales. Elle doit convenir aussi bien
à des jeux de données modestes qu'à des fichiers pouvant atteindre un
objectif de **10 000 000 d'observations par fichier**, sous réserve de
validation par des benchmarks sur des configurations matérielles
définies.

Le périmètre ne se limite pas aux données issues de capteurs. Il couvre
notamment les données instrumentales, météorologiques, hydrologiques,
environnementales, agronomiques, expérimentales, géospatiales,
temporelles, numériques, multidimensionnelles et certaines données
d'observation de la Terre.

SensorIQ Next est un projet logiciel indépendant. Il ne doit pas laisser
entendre qu'il est développé, approuvé ou exploité par une institution
tierce sans autorisation formelle.

## 2. Objectifs

-   Fournir un environnement unifié d'analyse scientifique.
-   Accepter un nombre variable de colonnes et de paramètres, y compris
    des colonnes personnalisées ou inconnues à l'avance.
-   Assurer l'importation, la validation, la transformation et l'analyse
    reproductible des données.
-   Réunir les statistiques, la qualité des données, la détection
    d'anomalies, l'imputation, le machine learning, les séries
    temporelles et le traitement du signal.
-   Gérer les projets de recherche, expériences, métadonnées,
    incertitudes et résultats.
-   Fonctionner localement sans connexion Internet pour les fonctions
    essentielles et proposer un déploiement en ligne indépendant.
-   Préserver les données originales et assurer la traçabilité des
    opérations.

## 3. Utilisateurs et environnements

### 3.1 Utilisateurs

La première version est destinée à un utilisateur individuel, mais les
fondations doivent permettre l'ajout ultérieur de plusieurs comptes et
rôles, notamment dans le déploiement en ligne.

### 3.2 Déploiements

Deux modes autonomes sont prévus : - **Local :** traitement et stockage
sur l'ordinateur de l'utilisateur, sans Internet obligatoire pour les
fonctions essentielles. - **En ligne :** application accessible par
navigateur depuis un serveur hébergé.

Les deux modes partagent un socle logiciel, mais leurs données et
stockages restent indépendants. Aucune synchronisation automatique entre
local et en ligne n'est imposée.

### 3.3 Systèmes

La première version vise Windows 10/11 et les distributions Linux
courantes. En local, l'accès doit être possible par une application de
bureau et par un navigateur via une adresse locale. Ces deux accès
utilisent le même moteur et le même stockage. macOS n'est pas inclus
dans le périmètre initial.

## 4. Périmètre fonctionnel

### 4.1 Données, espaces de travail et importation

-   Créer et gérer des espaces de travail scientifiques séparés.
-   Importer un ou plusieurs fichiers depuis l'ordinateur.
-   Associer chaque import à un espace existant ou en créer un.
-   Prévisualiser les données avant confirmation.
-   Gérer feuilles Excel, séparateurs CSV, encodages, en-têtes et
    formats de dates.
-   Détecter automatiquement les colonnes, types et structures.
-   Permettre la correction manuelle des types et l'affectation de rôles
    aux colonnes.
-   Importer les formats CSV, XLS/XLSX et JSON.
-   Gérer les grands fichiers par blocs et afficher la progression ainsi
    que les erreurs.
-   Conserver un historique des imports et permettre la suppression ou
    le remplacement contrôlé.

Les colonnes ne sont jamais supposées fixes. Les rôles possibles
comprennent notamment : paramètre mesuré, date/heure, identifiant,
catégorie, cible ML, variable explicative et autre.

### 4.2 Analyse descriptive et statistique

Effectifs, valeurs uniques, valeurs manquantes, moyenne, médiane, mode,
minimum, maximum, étendue, variance, écart-type, quartiles, percentiles,
distributions, fréquences, coefficient de variation, asymétrie,
aplatissement, corrélations et statistiques temporelles lorsque
pertinentes. Les méthodes doivent respecter le type des variables et
documenter les limites.

### 4.3 Visualisation

Les dix familles retenues sont : courbes temporelles, histogrammes,
boîtes à moustaches, densités, nuages de points, matrices de
corrélation, fréquences, comparaisons multi-paramètres, séries
temporelles avec navigation et visualisations des valeurs
manquantes/anomalies. Sélection dynamique des variables,
personnalisation des axes, unités, titres et légendes, interactions et
export des graphiques.

### 4.4 Qualité, anomalies et données manquantes

-   Diagnostics de qualité : valeurs manquantes, doublons, types
    incohérents, limites configurées, dates invalides, irrégularités
    temporelles, variables constantes, incohérences inter-variables et
    score de qualité configurable.
-   Anomalies statistiques : Z-score, Z-score robuste/MAD, IQR.
-   Anomalies ML : Isolation Forest, Local Outlier Factor et One-Class
    SVM.
-   Seuils personnalisés par paramètre.
-   Imputation : suppression contrôlée, moyenne, médiane, mode,
    interpolations linéaire et temporelle, KNN Imputer et Iterative
    Imputer.
-   Simulation de valeurs manquantes MCAR, MAR et MNAR, avec évaluation
    sur valeurs artificiellement masquées.
-   Comparaison avant/après et conservation de l'original.

Une observation atypique n'est pas automatiquement une erreur. Les
résultats doivent distinguer dépassement de seuil, valeur
statistiquement atypique et anomalie détectée par modèle.

### 4.5 Pipelines

Créer, configurer, ordonner, activer/désactiver et exécuter des chaînes
de traitement. Exécution complète ou étape par étape, suivi d'état,
interruption lorsque sûre, sauvegarde, versionnage, réutilisation sur
d'autres jeux de données, export/import et comparaison de pipelines.

### 4.6 Machine learning

Inclure les tâches de classification, régression et apprentissage non
supervisé. Le catalogue initial comprend notamment : - Classification :
régression logistique, Random Forest, arbre de décision, SVM, KNN,
Gradient Boosting. - Régression : régression linéaire, Random Forest
Regressor, Gradient Boosting Regressor. - Non supervisé : K-Means,
DBSCAN, Isolation Forest.

Préparation configurable, sélection de cible et variables, encodage,
imputation, normalisation, séparation apprentissage/test, validation
croisée si adaptée, comparaison équitable, optimisation manuelle/Grid
Search/Random Search, interprétabilité, gestion du cycle de vie des
modèles et prédiction sur nouvelles données. Les modèles et paramètres
sont soumis à des contrôles de compatibilité.

### 4.7 Temps, prévision et analyses multivariées

Détection et harmonisation des dates, fuseaux horaires, irrégularités,
périodes manquantes, agrégation, rééchantillonnage, tendances,
saisonnalité et préparation à la prévision. Prévisions : ARIMA, SARIMA,
lissage exponentiel/Holt-Winters, régression temporelle, Random Forest
et Gradient Boosting adaptés aux séries, horizons multiples, intervalles
et validation chronologique.

Analyses multivariées : ACP, analyse factorielle exploratoire, ICA,
corrélations multivariées, régression multiple, PLS, LDA, QDA, t-SNE et
UMAP, selon compatibilité et hypothèses.

### 4.8 Traitement du signal

FFT, spectre, densité spectrale de puissance, filtres numériques
(passe-bas, passe-haut, passe-bande, coupe-bande), filtres
Butterworth/Chebyshev, lissage, détection de pics/fréquences dominantes,
ondelettes, spectrogrammes, autocorrélation, corrélation croisée,
cohérence spectrale, phase, réponse impulsionnelle/fréquentielle,
transitoires et analyse multicanale. Les métadonnées de fréquence
d'échantillonnage, régularité et synchronisation sont nécessaires aux
opérations concernées.

### 4.9 Calcul scientifique, métrologie et expériences

Calcul numérique général, systèmes linéaires, matrices,
intégration/dérivation numériques, interpolation, optimisation
numérique, équations différentielles ordinaires, fonctions
personnalisées et indicateurs calculés. Gestion des expériences,
protocoles, hypothèses, variables, groupes, répétitions, randomisation
et rapports.

Métrologie : unités et conversions, cohérence dimensionnelle,
incertitudes, propagation, tolérances, précision/répétabilité,
sensibilité, étalonnages, courbes de calibration, corrections
explicites, certificats, références et historique. Toute correction
produit une nouvelle version et ne modifie jamais silencieusement
l'original.

### 4.10 Images, géospatial et données multidimensionnelles

Traitement d'images PNG/JPEG/TIFF/BMP, métadonnées, prétraitement,
filtrage, segmentation, régions d'intérêt et extraction de
caractéristiques. Fonctions géospatiales : coordonnées, altitude,
systèmes de référence, conversions, cartes, GeoJSON/Shapefile/GeoTIFF,
extraction de régions, distances, interpolation spatiale et export.
Données multidimensionnelles : tableaux, cubes, matrices/t tenseurs,
dimensions spatio-temporelles, sous-ensembles, statistiques et formats
tels que NetCDF, HDF5 et Zarr.

### 4.11 Domaines scientifiques spécialisés retenus

-   Agriculture/agronomie.
-   Hydrologie/hydraulique.
-   Météorologie/climatologie.
-   Environnement/écologie.
-   Télédétection/observation de la Terre.
-   Télémétrie et acquisition instrumentale.

Ces domaines réutilisent les capacités communes et ajoutent des
traitements, indicateurs, visualisations et rapports adaptés. Ils ne
doivent pas créer de silos de données incompatibles.

### 4.12 Temps réel et connectivité

Réception continue multi-sources, MQTT, HTTP et WebSocket, visualisation
actualisée, stockage continu, traitement par fenêtres, anomalies et
alertes en temps réel, état des sources et historique des interruptions.
Gestion des doublons, retards, désordre temporel et pertes de
transmission. L'absence de réception ne doit pas être interprétée
automatiquement comme une absence de mesure.

Connecteurs REST, SQL, NoSQL, services scientifiques, plateformes
météo/hydro et équipements compatibles. API REST interne versionnée,
documentation interactive, authentification, permissions et limites
d'accès.

### 4.13 Rapports, exports, automatisation et notifications

Rapports configurables avec synthèses, tableaux, graphiques, méthodes,
paramètres, interprétations, provenance et historique. Formats PDF, Word
et HTML. Exports de données et résultats en CSV, XLSX, JSON et Parquet.

Automatisations configurables : imports, pipelines, statistiques,
diagnostics, anomalies, entraînements, prévisions et planification.
Notifications : information, avertissement, critique et erreur, avec
historique et réglages.

### 4.14 Traçabilité, collaboration et extensions

Historique complet par espace : sources, versions, traitements,
paramètres, algorithmes, dates, durées, erreurs et reproductibilité.
Métadonnées scientifiques, bibliographie et références. Partage
explicite d'espaces, données, pipelines, modèles et rapports avec rôles,
commentaires et révocation. Extensions et algorithmes personnalisés via
interfaces normalisées, contrôle de compatibilité, permissions et
sandbox.

### 4.15 Documentation, ergonomie et administration

Documentation intégrée bilingue, tutoriels, exemples, glossaire et aide
contextuelle. Profils scientifiques et préférences réutilisables.
Accessibilité clavier, contraste, densité et taille du texte. Gestion
des erreurs, journaux, diagnostics, intégrité, maintenance,
sauvegarde/restauration, mises à jour sécurisées, licences et
confidentialité.

## 5. Exclusions explicites

Ne pas développer comme modules spécialisés distincts dans le périmètre
initial : - gestion de flotte d'appareils et maintenance de parc ; -
équations, modèles physiques et simulation dédiés ; - spectroscopie
spécialisée ; - géophysique/géologie spécialisée ; - biomédical
spécialisé ; - astronomie spécialisée ; - finance/économie spécialisée
; - gestion spécialisée des résultats de laboratoire ; -
acoustique/vibration spécialisée ; - réseaux électriques/énergie
spécialisés ; - transport/mobilité spécialisés ; - caractérisation des
matériaux ; - GPS/GNSS/navigation spécialisés ; - extraction
quantitative de publications scientifiques ; - module IoT spécialisé
autonome ; - module dédié à l'import/comparaison de résultats de
simulation.

Les fonctions générales de traitement du signal, géospatial,
connectivité, acquisition et calcul restent dans le périmètre.

## 6. Exigences non fonctionnelles

-   **Performance :** viser jusqu'à 10 millions d'observations par
    fichier, avec traitement par blocs, stockage efficace,
    agrégation/échantillonnage pour les graphiques et mesures de
    ressources. La capacité réelle doit être mesurée.
-   **Extensibilité :** colonnes, paramètres, algorithmes, connecteurs
    et modules ajoutables sans modifier un schéma fixe.
-   **Fiabilité :** validation des entrées, gestion des erreurs, reprise
    contrôlée et intégrité.
-   **Reproductibilité :** configuration, versions et provenance
    enregistrées.
-   **Sécurité :** mots de passe hachés, sessions protégées, limitation
    des tentatives, chiffrement adapté, TLS en ligne, contrôle d'accès
    et protection des secrets.
-   **Confidentialité :** aucune donnée scientifique envoyée
    automatiquement à un service externe ; consentement explicite pour
    la télémétrie.
-   **Portabilité :** Windows et Linux, local et en ligne.
-   **Internationalisation :** français initial et anglais, changement
    de langue persistant.
-   **Maintenabilité :** architecture modulaire, tests automatisés,
    documentation et migrations contrôlées.

## 7. Principes impératifs de gestion des données

1.  L'original est immuable par défaut.
2.  Toute transformation crée un résultat ou une version distincte.
3.  Aucune transmission externe sans autorisation explicite.
4.  Les données et résultats sont isolés par espace de travail.
5.  Les opérations, paramètres et versions sont traçables.
6.  Les suppressions, remplacements, corrections et restaurations sont
    contrôlés.
7.  Les limites scientifiques et incertitudes sont visibles dans les
    résultats.

## 8. Critères généraux de réception

-   Les formats et scénarios d'import documentés sont testés.
-   Les colonnes dynamiques sont détectées sans schéma fixe.
-   Les opérations refusent proprement les types incompatibles.
-   Les calculs sont comparés à des références connues.
-   Les traitements préservent les originaux.
-   Les modèles ML et prévisions utilisent des validations adaptées et
    sans fuite de données.
-   Les grands fichiers font l'objet de benchmarks reproductibles.
-   Les déploiements local et en ligne sont isolés et testés.
-   Les contrôles de sécurité, sauvegarde/restauration et mises à jour
    sont vérifiés.
-   La documentation et l'interface sont disponibles en français et en
    anglais.

## 9. Points à spécifier avant développement

Les valeurs précises de capacité matérielle, nombre maximal de colonnes,
limites de mémoire, structure JSON acceptée, politique de rétention par
défaut, stratégie de récupération de compte, hébergement en ligne,
licence, identité éditoriale et critères chiffrés de performance restent
à définir dans les spécifications détaillées et les tests.
