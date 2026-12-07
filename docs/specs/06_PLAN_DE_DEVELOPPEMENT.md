# SensorIQ Next --- Plan de développement

**Version :** 1.0 --- feuille de route proposée\
**Principe :** développement progressif, avec jalons de validation avant
extension du périmètre.

## 1. Stratégie générale

Le périmètre fonctionnel retenu est très large. Il ne doit pas être
développé en une seule livraison monolithique. Le développement doit
commencer par un socle robuste, puis ajouter les modules par familles
cohérentes. Chaque phase doit produire un résultat testable, documenté
et démontrable.

Le terme « première version » désigne le périmètre fonctionnel cible
convenu ; il ne signifie pas que toutes les fonctionnalités doivent être
livrées simultanément dans le premier prototype technique.

## 2. Phase 0 --- cadrage et décisions

Livrables : - cahier des charges validé ; - règles métier validées ; -
architecture fonctionnelle validée ; - architecture technique détaillée
; - modèle de données physique ; - stratégie de tests ; - registre des
risques et décisions.

Travaux : - définir les limites de capacité matérielle et nombre maximal
de colonnes à tester ; - décider la structure JSON prise en charge ; -
préciser la rétention par défaut ; - choisir les technologies après
comparaison ; - fixer licence, distribution, identité visuelle et
hébergement en ligne ; - préciser récupération de compte et bootstrap du
premier compte.

**Jalon G0 :** aucune implémentation structurante avant validation des
décisions techniques et du modèle de données.

## 3. Phase 1 --- socle applicatif

Fonctions : - structure modulaire ; - configuration centralisée ; -
interface bilingue ; - thèmes et navigation ; - authentification locale
; - espaces de travail ; - journalisation et gestion des erreurs ; -
paramètres et profils ; - installation initiale Windows/Linux.

**Jalon G1 :** l'utilisateur peut s'authentifier, créer un espace et
retrouver ses paramètres après redémarrage.

## 4. Phase 2 --- ingestion et gestion des données

Fonctions : - import CSV, XLS/XLSX, JSON ; - prévisualisation
configurable ; - détection types/colonnes ; - gestion des rôles ; -
validation et rapport d'erreurs ; - import par blocs ; - historique ; -
versions et rétention ; - stockage de données sources et dérivées.

**Jalon G2 :** import fiable de jeux de données à schéma variable, sans
écrasement des sources.

## 5. Phase 3 --- exploration, statistiques et visualisation

Fonctions : - statistiques descriptives ; - corrélations ; - dix
familles de graphiques retenues ; - sélection dynamique des variables
; - export des graphiques ; - visualisation adaptée aux grands jeux.

**Jalon G3 :** résultats numériques validés sur jeux de référence et
graphiques fidèles aux données.

## 6. Phase 4 --- qualité, anomalies et imputation

Fonctions : - diagnostics de qualité ; - règles et seuils personnalisés
; - méthodes statistiques et ML d'anomalies ; - méthodes d'imputation
; - simulation de données manquantes ; - évaluation et comparaison ; -
comparaison avant/après.

**Jalon G4 :** méthodes validées, limites documentées et données
originales intactes.

## 7. Phase 5 --- pipelines et reproductibilité

Fonctions : - éditeur de pipelines ; - étapes configurables ; -
exécution complète ou progressive ; - versionnage ; - compatibilité
inter-jeux ; - comparaison de pipelines ; - reproduction depuis
configuration.

**Jalon G5 :** un pipeline peut être sauvegardé, réutilisé avec contrôle
et reproduit.

## 8. Phase 6 --- machine learning

Fonctions : - classification, régression, non supervisé ; - préparation
des données ; - validation et métriques ; - comparaison de modèles ; -
optimisation d'hyperparamètres ; - interprétabilité ; - cycle de vie des
modèles ; - prédictions sur nouvelles données.

**Jalon G6 :** entraînement reproductible et absence de fuite de données
démontrée sur scénarios tests.

## 9. Phase 7 --- temps, prévision, multivarié et signal

Livraison par sous-modules : - harmonisation et analyse temporelle ; -
prévision ; - analyses multivariées ; - DSP et analyse multicanale ; -
calcul numérique général.

**Jalon G7 :** prérequis et résultats validés avec signaux/séries de
référence.

## 10. Phase 8 --- métrologie, expériences, images et géospatial

Livraison progressive : - gestion d'expériences et protocoles ; -
unités, incertitudes et étalonnage ; - traitement d'images ; - analyses
géospatiales ; - formats multidimensionnels.

**Jalon G8 :** validations scientifiques spécifiques à chaque domaine.

## 11. Phase 9 --- domaines scientifiques spécialisés

Ajouter les profils et outils adaptés pour : - agronomie ; -
hydrologie/hydraulique ; - météorologie/climatologie ; -
environnement/écologie ; - télédétection ; - télémétrie/acquisition
instrumentale.

**Jalon G9 :** chaque domaine utilise le noyau commun et fournit ses
tests, unités, indicateurs et rapports propres.

## 12. Phase 10 --- temps réel, connecteurs et API

Fonctions : - MQTT, HTTP, WebSocket ; - acquisition continue et
traitement par fenêtres ; - gestion des interruptions et retards ; -
connecteurs REST, SQL, NoSQL et services scientifiques ; - API interne
versionnée ; - documentation interactive ; - contrôle des transferts.

**Jalon G10 :** réception, stockage et traitement traçables, y compris
en présence d'interruptions.

## 13. Phase 11 --- rapports, automatisation et collaboration

Fonctions : - rapports PDF/Word/HTML ; - exports CSV/XLSX/JSON/Parquet
; - automatisations et notifications ; - bibliographie ; - partage et
permissions ; - plugins et algorithmes personnalisés ; - documentation
complète.

**Jalon G11 :** cycle de production, partage et reproduction documenté.

## 14. Phase 12 --- déploiement en ligne et durcissement

Fonctions : - comptes et permissions multi-utilisateurs ; - déploiement
serveur ; - TLS ; - isolation des espaces ; - sauvegarde/restauration
; - mises à jour/migrations ; - audits de sécurité ; - diagnostics et
support.

**Jalon G12 :** déploiement en ligne testé, sécurisé et exploitable.

## 15. Phase 13 --- qualification et publication

-   campagne de tests fonctionnels, scientifiques, performance et
    sécurité ;
-   benchmarks sur plusieurs profils matériels ;
-   documentation utilisateur et administrateur ;
-   tests d'installation et désinstallation Windows/Linux ;
-   tests de restauration ;
-   vérification des licences tierces ;
-   préparation des versions et notes de publication.

**Jalon G13 :** décision de publication sur la base des critères de
réception.

## 16. Gestion des versions

Utiliser des versions incrémentales et des jalons : - prototype
technique ; - version alpha interne ; - version bêta de validation ; -
version candidate ; - version stable.

Le numéro de version, les migrations, les changements de format et les
compatibilités doivent être documentés.

## 17. Gestion des risques

  -----------------------------------------------------------------------
  Risque                              Mesure
  ----------------------------------- -----------------------------------
  Périmètre trop vaste                Livraison par modules et jalons

  Mémoire insuffisante sur grands     Traitement par blocs et benchmarks
  fichiers  

  Colonnes hétérogènes                Schéma dynamique et validation des
                                      types

  Résultats scientifiques incorrects  Jeux de référence, tests numériques
                                      et revue méthodologique

  Fuite de données ML                 Pipelines entraînés uniquement sur
                                      les partitions d'entraînement

  Perte/corruption                    Versions, sauvegardes et contrôles
                                      d'intégrité

  Extension malveillante              Sandbox, permissions et contrôle de
                                      dépendances

  Divergence local/en ligne           Noyau commun et tests de parité

  Dépendances/licences incompatibles  Inventaire logiciel et revue
                                      juridique
  -----------------------------------------------------------------------

## 18. Méthode de travail recommandée

-   Une fonctionnalité ou un petit groupe cohérent par tâche.
-   Chaque tâche indique fichiers concernés, comportement attendu, tests
    et critères d'acceptation.
-   Pas de refactorisation large sans justification.
-   Tests automatisés après chaque modification significative.
-   Revue des résultats avant de passer au jalon suivant.
-   Toute modification de périmètre est inscrite au registre des
    décisions.
