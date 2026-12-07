# SensorIQ Next --- Règles métier

**Version :** 1.0 --- règles de référence\
**Date :** 4 décembre 2026

## 1. Principes fondamentaux

-   Un espace de travail est l'unité principale d'organisation et
    d'isolation des données.
-   Un jeu de données importé conserve une identité, une provenance, une
    structure et un historique.
-   Les données originales ne sont jamais écrasées silencieusement.
-   Toute transformation significative produit une nouvelle version ou
    un nouvel artefact.
-   Une opération doit vérifier la compatibilité des colonnes, types,
    unités, dimensions et métadonnées nécessaires.
-   Les résultats scientifiques doivent exposer méthodes, paramètres,
    limites et incertitudes pertinentes.

## 2. Espaces de travail et isolation

1.  Chaque import, analyse, pipeline, modèle, expérience, rapport et
    export appartient à un espace de travail.
2.  Un espace ne peut consulter les ressources d'un autre sans action
    explicite de l'utilisateur et contrôle d'autorisation.
3.  La comparaison inter-espaces est une action explicite ; elle ne
    fusionne pas les données.
4.  La suppression d'un espace doit présenter les dépendances et
    conséquences avant confirmation.
5.  Les permissions de partage sont attribuées par ressource ou espace
    et peuvent être révoquées.

## 3. Importation et structure des données

-   L'import est une opération en plusieurs étapes : sélection,
    lecture/inspection, prévisualisation, configuration, validation,
    confirmation et enregistrement.
-   Un import non confirmé ne doit pas être présenté comme un jeu de
    données disponible.
-   Le système détecte les colonnes et types sans imposer de noms
    prédéfinis.
-   La détection automatique est une proposition ; l'utilisateur peut
    corriger le type et le rôle.
-   Une correction de type doit déclencher une validation et signaler
    les valeurs non convertibles.
-   Les colonnes inconnues sont conservées et rendues accessibles.
-   Les identifiants ne sont pas automatiquement considérés comme des
    mesures.
-   Une date/heure n'est pas automatiquement utilisée comme variable
    explicative ML.
-   Les fichiers sources sont conservés selon la politique de rétention
    choisie.
-   Un remplacement doit créer une nouvelle version ou demander une
    confirmation explicite ; il ne détruit pas l'historique sans
    avertissement.
-   Les imports partiels, erreurs de parsing et lignes rejetées sont
    rapportés.

## 4. Types, rôles et compatibilité

Les types de base comprennent au minimum numérique, texte/catégoriel,
date/heure, booléen et identifiant, avec possibilité de types
spécialisés ou composites.

Les rôles de colonne comprennent paramètre mesuré, date/heure,
identifiant, catégorie, cible ML, variable explicative et autre. Le type
et le rôle sont deux notions distinctes.

Une opération ne peut utiliser une colonne que si son type et son rôle
sont compatibles. Une conversion doit être explicite ou clairement
signalée. Les unités et systèmes de référence doivent être connus
lorsque nécessaires.

## 5. Qualité et anomalies

-   Une valeur hors seuil est une violation de règle, pas nécessairement
    une erreur de mesure.
-   Une valeur atypique statistiquement n'est pas automatiquement
    erronée.
-   Une anomalie ML est un signal dépendant des données et du modèle,
    non une vérité absolue.
-   Les résultats doivent identifier la méthode, les paramètres, les
    colonnes concernées et les observations signalées.
-   Les seuils sont configurables par paramètre et ne doivent pas être
    présentés comme universels.
-   Les doublons doivent être caractérisés avant suppression : doublon
    exact, clé répétée ou répétition temporelle potentiellement
    légitime.
-   Un score global de qualité doit exposer ses composantes et sa règle
    de calcul.

## 6. Valeurs manquantes et imputation

-   Distinguer valeur manquante d'origine, valeur invalide, valeur
    masquée artificiellement pour évaluation et valeur imputée.
-   Une imputation ne doit jamais remplacer silencieusement la valeur
    source.
-   La méthode doit être compatible avec le type de variable et la
    structure des données.
-   L'interpolation temporelle nécessite une dimension temporelle valide
    et une politique pour les doublons/irrégularités.
-   Les imputations par moyenne/médiane sont réservées aux cas
    numériques appropriés ; le mode peut s'appliquer aux catégories.
-   KNN et Iterative Imputer nécessitent une sélection cohérente des
    variables et une préparation appropriée.
-   Pour évaluer une imputation, masquer des valeurs initialement
    connues dans un jeu de test contrôlé et ne pas utiliser ces valeurs
    dans l'ajustement.
-   MAE et RMSE peuvent être calculées sur les valeurs masquées ; MAPE
    n'est utilisée que si le dénominateur la rend pertinente.
-   Présenter le nombre de valeurs évaluées et les limites de
    l'évaluation.

## 7. Pipelines et transformations

-   Un pipeline est une séquence ordonnée d'étapes paramétrées.
-   Chaque étape doit déclarer ses entrées, sorties, dépendances et
    effets.
-   Une étape incompatible doit être bloquée ou nécessiter une
    correction explicite ; elle ne doit pas être ignorée
    silencieusement.
-   L'exécution peut être complète ou étape par étape.
-   Les interruptions ne sont autorisées que lorsque l'état des données
    reste cohérent.
-   Chaque exécution enregistre la version du pipeline, les paramètres,
    le jeu d'entrée, les résultats et les erreurs.
-   La réutilisation sur un autre jeu de données déclenche une
    vérification de compatibilité.
-   Une nouvelle version de pipeline ne remplace pas l'ancienne.

## 8. Machine learning

-   Les cibles et variables explicatives sont sélectionnées
    explicitement.
-   Les identifiants et variables temporelles ne deviennent pas des
    caractéristiques par défaut.
-   Les transformations apprises (imputation, encodage, mise à
    l'échelle, sélection) sont ajustées sur les données d'entraînement
    uniquement.
-   Les comparaisons de modèles utilisent les mêmes partitions et
    métriques lorsque cela est pertinent.
-   La validation croisée doit respecter la nature des données ; les
    séries temporelles ne sont pas mélangées aléatoirement.
-   Les métriques sont propres à la tâche et leurs limites sont
    expliquées.
-   Les classes déséquilibrées nécessitent des métriques adaptées et une
    analyse de la matrice de confusion.
-   Les probabilités ne sont affichées que si le modèle les fournit de
    façon valide.
-   L'importance des variables et SHAP sont des explications du
    comportement du modèle, pas des preuves de causalité.
-   Un modèle sauvegardé doit être accompagné de ses paramètres,
    dépendances, variables attendues, transformations, métriques et
    version.
-   Avant prédiction, vérifier schéma, types, unités si disponibles et
    ordre/noms des variables.
-   Une prédiction reste distincte d'une observation réelle.

## 9. Séries temporelles et prévisions

-   Vérifier la colonne temporelle, le fuseau, les doublons, l'ordre et
    la fréquence.
-   Ne pas supposer une fréquence régulière si elle n'est pas vérifiée.
-   Documenter toute agrégation, interpolation ou rééchantillonnage.
-   Les validations de prévision respectent l'ordre chronologique
    (holdout temporel ou walk-forward).
-   Les intervalles de prévision et incertitudes sont affichés lorsque
    disponibles.
-   Une prévision est une estimation conditionnelle, pas une certitude.

## 10. Traitement du signal

-   Les opérations fréquentielles nécessitent une fréquence
    d'échantillonnage valide.
-   Les opérations temporelles nécessitent un axe temporel exploitable.
-   Les signaux irréguliers, incomplets ou non synchronisés doivent être
    signalés.
-   La synchronisation ou le rééchantillonnage doit être documenté.
-   Les filtres enregistrent type, ordre, fréquence(s) de coupure,
    méthode et conditions d'application.
-   Les signaux originaux restent accessibles et les résultats filtrés
    sont des dérivés.
-   Une comparaison multicanale ne doit pas suggérer une relation
    physique si les canaux ne sont pas synchronisés.

## 11. Unités, métrologie et calcul scientifique

-   Toute conversion d'unité doit conserver l'unité source, l'unité
    cible et la règle utilisée.
-   Une formule dimensionnellement incohérente doit être refusée ou
    signalée avant calcul.
-   Les constantes et références doivent avoir une source/version
    lorsqu'elles influencent un résultat.
-   Distinguer incertitude de mesure, erreur, variabilité statistique et
    incertitude du modèle.
-   Les corrections de calibration ne s'appliquent que sur demande
    explicite et créent un jeu dérivé.
-   Les certificats, références et périodes de validité sont attachés
    aux opérations concernées.

## 12. Images, géospatial et multidimensionnel

-   Les images originales sont préservées ; les traitements créent des
    dérivés.
-   Les mesures de région d'intérêt doivent documenter l'échelle et les
    unités.
-   Les opérations spatiales utilisent un système de coordonnées
    approprié ; les distances/surfaces ne sont pas calculées sur des
    coordonnées incompatibles.
-   Toute reprojection conserve la référence source et la cible.
-   Les valeurs interpolées ou estimées sont distinguées des
    observations.
-   Les dimensions et axes des données multidimensionnelles doivent être
    nommés ou décrits avant analyse.
-   Les sous-ensembles et transformations conservent les métadonnées
    nécessaires à l'interprétation.

## 13. Temps réel et connecteurs

-   L'absence de message ne prouve pas l'absence de mesure.
-   Les horodatages d'acquisition et de réception sont distingués
    lorsqu'ils existent.
-   Les données tardives, désordonnées ou dupliquées sont gérées selon
    une politique documentée.
-   Les connecteurs ne transmettent que les champs autorisés.
-   Les identifiants et secrets de connexion sont protégés et jamais
    inscrits en clair dans les journaux.
-   Les synchronisations externes sont déclenchées et autorisées
    explicitement.

## 14. Rapports, exports et bibliographie

-   Un rapport identifie les données, périodes, variables, méthodes,
    paramètres et versions.
-   Un graphique exporté conserve titre, axes, unités et légende
    lorsqu'ils sont disponibles.
-   Un export respecte la sélection de colonnes et le format choisi.
-   L'export ne modifie pas la source.
-   Les références bibliographiques doivent être liées à une source
    vérifiable ; ne pas fabriquer de DOI ou de citation.
-   Les interprétations automatiques sont présentées comme des aides et
    non comme des conclusions incontestables.

## 15. Automatisation et notifications

-   Une automatisation ne s'exécute que selon une configuration activée
    par l'utilisateur.
-   Les opérations destructrices ou irréversibles exigent une règle
    explicite et une protection adaptée.
-   Chaque exécution conserve état, date, durée, entrées, sorties et
    erreurs.
-   Une notification doit préciser sa catégorie, sa priorité, sa source
    et l'action éventuelle attendue.
-   Pause, reprise et annulation dépendent de la possibilité technique
    de préserver la cohérence.

## 16. Sécurité, confidentialité et rétention

-   Les mots de passe sont hachés avec un algorithme adapté ; jamais
    stockés en clair.
-   Les sessions expirent selon une politique configurable et peuvent
    être fermées explicitement.
-   Les tentatives répétées de connexion sont limitées.
-   Les communications en ligne utilisent TLS.
-   Les secrets, jetons et données sensibles sont exclus des journaux.
-   Les données scientifiques ne sont jamais téléversées
    automatiquement.
-   La télémétrie d'usage est désactivable et soumise au consentement.
-   Les politiques de conservation distinguent fichiers originaux,
    données importées, résultats, modèles, rapports et journaux.
-   Les suppressions et restaurations sont traçables dans la mesure
    permise par les obligations applicables.

## 17. Sauvegarde, restauration et mises à jour

-   Les sauvegardes sont indépendantes du stockage actif.
-   Une sauvegarde indique son contenu, sa date, sa version et son
    intégrité.
-   Les restaurations complètes ou sélectives sont précédées d'un
    contrôle de compatibilité.
-   Les mises à jour majeures prévoient sauvegarde, migration contrôlée
    et possibilité de retour arrière lorsque techniquement possible.
-   Aucun changement de schéma ne doit détruire silencieusement les
    données existantes.

## 18. Collaboration et extensions

-   Le partage est désactivé par défaut.
-   Chaque rôle possède des permissions explicites.
-   La révocation coupe les accès futurs selon la politique de partage.
-   Une extension est inactive par défaut jusqu'à validation de sa
    compatibilité et de ses permissions.
-   Les extensions sont isolées autant que possible, limitées en
    ressources et n'accèdent pas librement aux fichiers ou secrets.
