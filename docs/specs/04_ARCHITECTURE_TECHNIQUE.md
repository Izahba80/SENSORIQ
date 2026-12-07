# SensorIQ Next --- Architecture technique

**Version :** 1.0 --- principes et options à instruire\
**Statut :** architecture cible préliminaire ; aucun choix technologique
irréversible n'est arrêté

## 1. Objectifs techniques

L'architecture doit supporter : - une application scientifique modulaire
; - des données à colonnes dynamiques ; - des fichiers jusqu'à un
objectif de 10 millions d'observations ; - des traitements en mémoire ou
par blocs selon leur nature ; - un fonctionnement local hors ligne pour
le cœur fonctionnel ; - un déploiement en ligne indépendant ; - Windows
et Linux ; - des extensions contrôlées ; - la traçabilité et la
reproductibilité.

## 2. Principes d'architecture

1.  **Séparation des responsabilités :** interface, logique métier,
    calcul scientifique, persistance et infrastructure sont séparés.
2.  **Noyau commun :** même logique métier dans les déploiements local
    et en ligne.
3.  **Adaptateurs :** les formats et domaines spécialisés s'intègrent
    par interfaces.
4.  **Schéma dynamique :** aucune liste fixe de paramètres
    instrumentaux.
5.  **Traitement progressif :** éviter de charger systématiquement un
    fichier complet en RAM.
6.  **Immutabilité logique :** sources et versions antérieures
    préservées.
7.  **Traçabilité native :** chaque tâche produit une provenance et un
    résultat identifiable.
8.  **Sécurité par défaut :** moindre privilège, secrets protégés et
    extensions isolées.

## 3. Architecture logique proposée

### 3.1 Interface utilisateur

Une interface web commune peut être utilisée dans le navigateur local et
en ligne. Une enveloppe desktop peut lancer/embarquer cette interface et
gérer le cycle de vie du service local. Cette approche évite deux
interfaces fonctionnellement divergentes.

### 3.2 API applicative

Une API interne versionnée expose les opérations : espaces, imports,
jeux de données, statistiques, qualité, anomalies, pipelines, ML,
prévisions, rapports, connecteurs et administration. Les contrats
doivent être documentés et authentifiés selon le mode de déploiement.

### 3.3 Services métier

Services séparés par domaine : gestion des espaces, registre des
données, import, schéma/colonnes, exécution, statistiques, ML, signal,
temps, géospatial, rapports, notifications, sauvegarde et sécurité.

### 3.4 Moteurs scientifiques

Les calculs doivent être exécutés dans des composants dédiés, avec
contrôle des dépendances, mémoire et temps. Les tâches coûteuses
s'exécutent en arrière-plan. Les opérations compatibles avec le
traitement par blocs doivent utiliser des itérateurs/flux ou moteurs
adaptés.

### 3.5 Persistance

Séparer logiquement : - métadonnées et identité ; - fichiers sources ; -
données tabulaires normalisées/dérivées ; - artefacts ML et
configurations ; - rapports, graphiques et exports ; - journaux et
événements ; - sauvegardes.

La technologie exacte sera choisie après benchmark et prototype. Les
formats Parquet, HDF5, NetCDF et Zarr sont des candidats selon la nature
des données ; ils ne sont pas interchangeables et doivent être évalués
selon les usages.

## 4. Stratégie de traitement des grands fichiers

-   Inspection de structure sans lecture complète lorsque possible.
-   Import en blocs avec validation et compteurs.
-   Stockage colonne/format analytique lorsque cela améliore les usages.
-   Calculs agrégés et statistiques incrémentales lorsque les
    algorithmes le permettent.
-   Échantillonnage ou agrégation uniquement pour l'affichage, jamais
    comme modification implicite de la source.
-   Exports en flux.
-   Limites configurables de mémoire, durée, taille et concurrence.
-   Estimation de ressources avant les tâches lourdes.
-   Benchmarks séparés par nombre de lignes, nombre de colonnes, types,
    valeurs manquantes et algorithme.

La cible « 10 millions d'observations » n'est pas une garantie
universelle pour chaque module. Les performances dépendront du matériel,
de la largeur du tableau, des types et de l'algorithme.

## 5. Schéma dynamique et métadonnées

Chaque colonne possède un identifiant stable, un nom affiché, un type
détecté, un type confirmé, un rôle, une unité éventuelle, une
description et des règles de validation. Les renommages et changements
de rôle doivent être historisés.

Les données temporelles, géospatiales, images et multidimensionnelles
nécessitent des métadonnées propres : fréquence, fuseau, CRS, axes,
dimensions, résolution et provenance.

## 6. Exécution et tâches en arrière-plan

Un ordonnanceur gère : - file d'attente ; - priorité ; - progression ; -
état (en attente, en cours, suspendu, terminé, échoué, annulé) ; -
ressources consommées ; - journaux ; - reprise lorsque l'opération le
permet.

Les opérations non interruptibles doivent l'indiquer avant le lancement.
Les écritures utilisent des résultats temporaires puis une validation
finale afin d'éviter les artefacts partiels incohérents.

## 7. Déploiement local

-   Installation guidée Windows et Linux.
-   Service applicatif local lié par défaut à l'interface locale, non
    exposé au réseau sans action explicite.
-   Stockage dans un répertoire utilisateur configurable.
-   Enveloppe desktop ouvrant l'interface locale.
-   Fonctionnement essentiel sans connexion Internet.
-   Mises à jour signées/vérifiées et possibilité de sauvegarde avant
    migration.

## 8. Déploiement en ligne

-   Serveur accessible par HTTPS.
-   Comptes et autorisations multi-utilisateurs préparés.
-   Isolation stricte des espaces.
-   Stockage et sauvegardes séparés.
-   Limitation des ressources par utilisateur/tâche.
-   Journaux d'audit sans secrets ni contenu scientifique non
    nécessaire.
-   Politique de conservation et suppression documentée.

## 9. Sécurité technique

-   Hachage de mots de passe avec fonction dédiée et paramètres actuels.
-   Protection contre force brute et énumération de comptes.
-   Cookies/session sécurisés, expiration et révocation.
-   TLS en ligne.
-   Validation stricte des fichiers et entrées.
-   Protection contre injection, XSS, CSRF, traversée de chemin et
    désérialisation dangereuse.
-   Secrets stockés dans un coffre ou mécanisme adapté à
    l'environnement.
-   Chiffrement des sauvegardes et données sensibles selon le risque.
-   Extensions exécutées avec permissions minimales et limites de
    ressources.
-   Dépendances verrouillées, analysées et mises à jour.

## 10. API et connecteurs

-   API REST versionnée.
-   Documentation interactive disponible avec authentification
    appropriée.
-   Contrats de schéma et erreurs cohérents.
-   Limites de débit et permissions.
-   Connecteurs isolés et configurables.
-   Journalisation des opérations de transfert.
-   Aucun secret ni jeu de données envoyé à l'extérieur sans
    consentement explicite.

## 11. Observabilité et maintenance

-   Journaux structurés avec niveaux de gravité.
-   Mesures CPU, mémoire, stockage et durée.
-   Diagnostic de l'environnement.
-   Contrôle d'intégrité.
-   Bundle de diagnostic exportable après nettoyage des secrets.
-   Historique des mises à jour et migrations.
-   Rapports de benchmark reproductibles.

## 12. Options technologiques à évaluer

Les technologies ne sont pas figées par ce document. L'étude technique
devra comparer, au minimum : - interface web et enveloppe desktop ; -
framework API ; - stockage transactionnel des métadonnées ; - stockage
analytique des grands tableaux ; - moteurs de calcul tabulaire et
multidimensionnel ; - file de tâches ; - authentification ; - packaging
multiplateforme ; - visualisation scientifique ; - gestion des plugins
et sandbox.

Chaque choix sera justifié par compatibilité, maturité, licence,
performance, sécurité, facilité de maintenance et fonctionnement hors
ligne.

## 13. Décisions techniques interdites à ce stade

Ne pas figer un framework, une base de données, un fournisseur cloud, un
format interne unique ou une architecture de microservices avant : -
comparaison des options ; - prototype minimal ; - benchmark sur données
représentatives ; - analyse des licences ; - validation des contraintes
de déploiement.
