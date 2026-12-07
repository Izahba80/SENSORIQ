# SensorIQ Next --- Stratégie de test et validation

**Version :** 1.0 --- stratégie de qualification

## 1. Objectifs

La stratégie doit démontrer que SensorIQ Next : - importe et conserve
correctement des données hétérogènes ; - respecte les règles métier ; -
produit des résultats scientifiques vérifiables ; - fonctionne sur
Windows et Linux ; - prend en charge les modes local et en ligne ; -
protège données, comptes et secrets ; - conserve la traçabilité et
permet la reproduction ; - atteint des performances mesurées et
documentées.

## 2. Niveaux de test

### 2.1 Tests unitaires

Tester les fonctions isolées : parsing, détection de types, conversions,
statistiques, algorithmes, validation, permissions et règles de calcul.

### 2.2 Tests d'intégration

Tester les interactions entre import, stockage, schéma, moteur
d'exécution, modules scientifiques, rapports et API.

### 2.3 Tests fonctionnels

Vérifier les parcours complets à partir des actions utilisateur et
critères d'acceptation.

### 2.4 Tests scientifiques

Comparer les résultats à des jeux de référence, solutions analytiques,
bibliothèques reconnues ou résultats calculés indépendamment.

### 2.5 Tests de performance

Mesurer durée, mémoire, CPU, stockage et concurrence sur des jeux
représentatifs.

### 2.6 Tests de sécurité

Tester authentification, sessions, permissions, validation de fichiers,
API, secrets, isolation, extensions et communications.

### 2.7 Tests de portabilité

Tester installation, exécution, mise à jour et désinstallation sur
Windows 10/11 et distributions Linux retenues.

## 3. Jeux de données de test

Préparer des jeux contrôlés comprenant : - petits fichiers pour tests
rapides ; - grands fichiers synthétiques à plusieurs tailles ; - nombre
variable de colonnes ; - noms de colonnes personnalisés/inconnus ; -
types numériques, texte, dates, booléens et identifiants ; - valeurs
manquantes et invalides ; - doublons ; - séries temporelles régulières
et irrégulières ; - données multi-unités ; - signaux connus et signaux
bruités ; - données multicanales synchronisées et non synchronisées ; -
données géospatiales avec CRS documenté ; - images de référence ; -
tableaux multidimensionnels ; - exemples représentatifs des domaines
spécialisés.

Les jeux de test doivent être documentés, reproductibles et libres de
restrictions non autorisées.

## 4. Tests d'importation

Vérifier : - CSV avec séparateurs et encodages variés ; - XLS/XLSX et
sélection de feuille ; - structures JSON prises en charge ; - en-têtes
absents ou dupliqués ; - lignes mal formées ; - dates et formats ambigus
; - colonnes vides ou constantes ; - fichiers tronqués ; - import
multi-fichiers ; - prévisualisation et pagination ; - reprise/échec
d'import ; - historique, suppression et remplacement contrôlés.

Critère : aucune perte ou conversion silencieuse non signalée. Les
lignes rejetées et raisons doivent être accessibles.

## 5. Tests de schéma dynamique

-   Importer un fichier avec 1, 4, 20, puis un nombre supérieur de
    colonnes.
-   Ajouter des noms totalement inconnus.
-   Corriger manuellement un type.
-   Changer le rôle d'une colonne.
-   Vérifier que les modules n'utilisent que les colonnes compatibles
    sélectionnées.
-   Vérifier que les identifiants et dates ne deviennent pas
    automatiquement des mesures ou variables ML inadaptées.

Critère : aucune dépendance cachée à un schéma fixe.

## 6. Tests statistiques et visualisation

Utiliser des jeux dont les résultats attendus sont connus. Vérifier
moyenne, médiane, dispersion, quantiles, fréquences, valeurs uniques,
manquantes, asymétrie, aplatissement et corrélations. Tester valeurs
extrêmes, échantillons vides, petites tailles, constantes et données non
numériques.

Vérifier les dix familles de graphiques, sélection de variables, unités,
axes, légendes, zoom, export et comportement sur grands volumes.
Confirmer que l'échantillonnage d'affichage ne modifie pas les données
sources.

## 7. Tests qualité, anomalies et imputation

-   Cas connus pour Z-score, MAD et IQR.
-   Données synthétiques pour Isolation Forest, LOF et One-Class SVM.
-   Seuils spécifiques par variable.
-   Distinguer dépassement, anomalie statistique et anomalie ML.
-   Tester chaque méthode d'imputation sur types compatibles.
-   Vérifier l'interpolation temporelle avec dates régulières,
    irrégulières et doublons.
-   Simuler MCAR, MAR et MNAR.
-   Masquer artificiellement des valeurs connues et comparer les
    reconstructions.
-   Vérifier MAE/RMSE et les conditions d'utilisation de MAPE.
-   Confirmer la conservation de l'original.

## 8. Tests de pipelines

-   Création, modification et versionnage.
-   Ordre des étapes.
-   Activation/désactivation.
-   Exécution complète et pas à pas.
-   Échec d'étape et reprise.
-   Annulation lorsque possible.
-   Réutilisation sur schéma compatible/incompatible.
-   Comparaison de plusieurs pipelines.
-   Reproduction depuis les paramètres sauvegardés.

Critère : les sorties et paramètres d'une exécution sont traçables.

## 9. Tests ML

-   Classification, régression et clustering.
-   Sélection cible/caractéristiques.
-   Encodage, imputation et mise à l'échelle.
-   Partition train/test et validation croisée.
-   Validation chronologique pour séries temporelles.
-   Comparaison équitable des modèles.
-   Optimisation Grid Search et Random Search.
-   Métriques et matrices de confusion.
-   Déséquilibre de classes.
-   ROC/PR lorsque pertinentes.
-   Importance, permutation et SHAP si compatibles.
-   Sauvegarde, chargement, versionnage et prédiction.
-   Données d'entrée incompatibles.

Tests spécifiques de fuite : les transformations apprises ne doivent
jamais utiliser les données de test avant évaluation.

## 10. Tests temporels et prévision

-   Fuseaux horaires et changements d'heure.
-   Dates dupliquées, manquantes et désordonnées.
-   Fréquences irrégulières.
-   Agrégation et rééchantillonnage.
-   Tendances et saisonnalité synthétiques.
-   Validation walk-forward.
-   Horizons multiples et intervalles.
-   Comparaison des métriques et limites de MAPE.

## 11. Tests DSP

Utiliser signaux synthétiques dont les fréquences, phases et amplitudes
sont connues : - sinusoïdes simples et composites ; - impulsions ; -
bruit blanc ; - signaux transitoires ; - signaux multicanaux
synchronisés/décalés ; - signaux irréguliers ou incomplets.

Vérifier FFT, PSD, filtres, fréquences de coupure, ondelettes,
spectrogrammes, autocorrélation, corrélation croisée, cohérence et
phase. Vérifier les unités et la fréquence d'échantillonnage. Les
résultats filtrés ne doivent pas écraser le signal source.

## 12. Tests numériques, unités et métrologie

-   Résoudre des équations et systèmes à solution connue.
-   Vérifier intégration et dérivation numériques.
-   Tester interpolation et optimisation.
-   Vérifier dimensions et conversions d'unités.
-   Tester propagation d'incertitudes sur cas analytiques.
-   Vérifier courbes de calibration et corrections.
-   Vérifier que les corrections sont appliquées uniquement sur demande
    et sur données dérivées.

## 13. Tests image, géospatial et multidimensionnel

-   Formats d'image annoncés, métadonnées, filtrage, segmentation et
    ROI.
-   Préservation des images originales.
-   Coordonnées et conversions de CRS connues.
-   Distances et surfaces dans des CRS adaptés.
-   GeoJSON, Shapefile et GeoTIFF.
-   Axes et dimensions NetCDF/HDF5/Zarr selon formats effectivement
    implémentés.
-   Sous-ensembles, agrégations et export.
-   Distinction entre observations et interpolations.

## 14. Tests domaines spécialisés

Pour agronomie, hydrologie, météorologie, environnement, télédétection
et télémétrie : - données représentatives ; - unités et indicateurs
documentés ; - valeurs limites et cas aberrants ; - cohérence
temporelle/spatiale ; - rapports spécifiques ; - comparaison avec
calculs de référence lorsque disponibles.

## 15. Tests temps réel et connecteurs

-   Connexion et déconnexion.
-   Messages perdus, dupliqués, retardés et désordonnés.
-   Horodatages acquisition/réception.
-   Reconnexion et continuité.
-   Contrôle des accès et secrets.
-   API versionnée, authentification, permissions, limites et erreurs.
-   Vérification qu'aucun transfert externe non autorisé n'a lieu.

## 16. Tests de sécurité et confidentialité

-   Mots de passe jamais stockés en clair.
-   Limitation des tentatives de connexion.
-   Expiration et révocation des sessions.
-   Protection CSRF/XSS/injection/traversée de chemin.
-   Validation des fichiers malformés et volumineux.
-   Isolation entre espaces et utilisateurs.
-   Permissions de partage et révocation.
-   Protection des secrets et journaux.
-   TLS en ligne.
-   Consentement de télémétrie.
-   Vérification de l'absence de téléversement scientifique automatique.
-   Extensions limitées par permissions et ressources.

## 17. Tests sauvegarde, restauration et mise à jour

-   Sauvegarde complète et sélective.
-   Contrôle d'intégrité.
-   Restauration complète et sélective.
-   Destination externe.
-   Chiffrement.
-   Rétention et suppression automatique.
-   Mise à jour et migration.
-   Échec de migration et rollback.
-   Compatibilité des modèles, pipelines et formats antérieurs.

## 18. Benchmarks de performance

Établir une matrice de tests, par exemple : - 10 000 ; 100 000 ; 1 000
000 ; 10 000 000 observations ; - plusieurs largeurs de tableau ; -
données numériques homogènes et mixtes ; - différents taux de valeurs
manquantes ; - import, statistiques, qualité, anomalies, imputation, ML
et export.

Mesurer : - temps d'import ; - débit d'observations/s ; - mémoire
maximale ; - CPU ; - espace disque ; - temps de statistiques et
graphiques ; - temps d'entraînement/inférence ; - durée de
sauvegarde/restauration.

Chaque rapport de benchmark indique matériel, OS, versions logicielles,
taille, colonnes, types, paramètres et répétitions. Ne pas publier de
promesse de performance sans mesure reproductible.

## 19. Critères de sortie

Une fonctionnalité est considérée prête lorsque : - ses tests unitaires
et d'intégration passent ; - ses résultats scientifiques sont validés
; - ses erreurs et incompatibilités sont traitées ; - sa traçabilité est
présente ; - son comportement sur données volumineuses est documenté ; -
ses exigences de sécurité sont vérifiées ; - sa documentation
utilisateur et technique est disponible.

Une version stable nécessite en plus : - aucun défaut bloquant connu ; -
sauvegarde/restauration validée ; - installation Windows/Linux validée
; - tests de sécurité prioritaires passés ; - régression complète ; -
documentation de version et changements.
