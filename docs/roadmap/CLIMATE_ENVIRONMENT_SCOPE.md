# Périmètre climatique et environnemental — SensorIQ Next

**Statut :** périmètre fonctionnel retenu pour la planification ; tâches détaillées et critères de validation à confirmer à la revue G0 (T-010).  
**Portée :** extension du produit SensorIQ Next sur son socle commun ; ne constitue pas un sous-projet ni une autorisation de commencer immédiatement son implémentation.

## 1. Catégories de données retenues

SensorIQ Next doit pouvoir prendre en charge les cinq familles suivantes :

1. **Stations météorologiques et hydrologiques** : précipitations, température, humidité, vent, pression, débit, niveau d'eau et métadonnées de station.
2. **Données satellitaires** : précipitations, température de surface, végétation, occupation des sols et autres variables dérivées de capteurs.
3. **Données de réanalyse climatique** : variables atmosphériques et terrestres sur des grilles spatio-temporelles.
4. **Données de modèles climatiques** : simulations historiques, projections et scénarios, avec conservation des informations de modèle, membre, expérience et scénario.
5. **Données agricoles et environnementales** : humidité des sols, cultures, rendements, sécheresse et variables environnementales.

La prise en charge sera progressive. Les formats, produits, services et connecteurs exacts seront sélectionnés dans les tâches dédiées après vérification de leurs spécifications, licences, disponibilité et contraintes techniques.

## 2. Modules fonctionnels cibles

- **Acquisition et intégration** : import de fichiers, connecteurs, métadonnées, validation des structures, unités, dates, calendriers et coordonnées.
- **Préparation et traitement** : nettoyage explicite, harmonisation, conversion d'unités, fusion, agrégation et préparation des séries temporelles et données spatiales.
- **Contrôle qualité climatique et environnemental** : valeurs manquantes, doublons, valeurs aberrantes, plausibilité physique, cohérence temporelle et spatiale, comparaison inter-stations et drapeaux qualité.
- **Analyse scientifique et Big Data** : statistiques, séries temporelles, tendances, ruptures, extrêmes, sécheresses, comparaisons multi-sources et traitements à grande échelle.
- **IA scientifique** : détection avancée, classification et prévision, avec validation indépendante et évaluation des incertitudes.
- **Système expert et aide à la décision** : base de connaissances, règles explicites, moteur d'inférence, diagnostic, alertes et recommandations traçables.
- **Restitution et diffusion** : tableaux de bord, graphiques, cartes, rapports, exports et API.

## 3. Principes de gouvernance scientifique

1. Les données sources et les versions importées restent immuables.
2. Toute correction, imputation, conversion ou agrégation est explicite, paramétrée et inscrite dans la provenance.
3. Les observations de stations, estimations satellitaires, réanalyses et simulations de modèles conservent leur nature et leurs métadonnées propres ; elles ne sont pas considérées comme interchangeables.
4. Les unités, calendriers, fuseaux horaires, résolutions spatiales et temporelles et systèmes de coordonnées sont gérés explicitement.
5. Les valeurs originales, suspectes, corrigées et validées sont distinguées ; aucune correction n'écrase silencieusement une observation.
6. Les méthodes scientifiques sont testées avec des références indépendantes, des tolérances justifiées et des jeux de données documentés.
7. Le système expert consomme des indicateurs et résultats validés ; il ne duplique pas les calculs scientifiques.
8. Toute recommandation expose les données, indicateurs, règles déclenchées, incertitudes et limites. Les décisions sensibles restent soumises à validation humaine selon une politique explicite.

## 4. Feuille de route indicative

Les tâches ci-dessous sont des axes de planification, pas des identifiants T-xxx officiels.

| Axe | Contenu | Phase cible |
|---|---|---|
| C-01 — Modèle commun climatique | variables, unités, stations, grilles, calendriers, géoréférencement, provenance | G2 |
| C-02 — Traitement climatique | nettoyage, harmonisation, agrégation, fusion et pipelines | G2–G5 |
| C-03 — Contrôle qualité climatique | contrôles physiques, temporels, spatiaux et inter-sources | G4 |
| C-04 — Données géospatiales et multidimensionnelles | rasters, grilles, cubes spatio-temporels et cartes | G8 |
| C-05 — Analyse climatique avancée | tendances, ruptures, extrêmes, sécheresses et comparaisons | G7–G9 |
| C-06 — Agriculture et environnement | indicateurs agro-climatiques et environnementaux | G9 |
| C-07 — Système expert climatique | connaissances, règles, inférence, alertes et recommandations | G11 |

Le socle de données, la provenance, les pipelines, l'exécution et la sécurité restent mutualisés avec les autres domaines scientifiques de SensorIQ Next.

## 5. Rattachement à la feuille de route existante

- G1–G2 : socle applicatif, acquisition, import et versionnement.
- G3–G4 : analyses générales et contrôle qualité.
- G5 : pipelines et reproductibilité.
- G6–G7 : apprentissage automatique et analyses temporelles.
- G8 : géospatial et données multidimensionnelles.
- G9 : méthodes spécialisées climat, hydrologie, agriculture et environnement.
- G10 : connecteurs et alimentation externe.
- G11 : rapports, automatisation et système expert.
- G12–G13 : déploiement, qualification et publication.

La numérotation et les critères des tâches existantes T-001 à T-010 ne sont pas modifiés par cette fiche. Le découpage détaillé et les priorités seront validés lors de la revue G0/T-010, après vérification des chevauchements avec les tâches existantes.

## 6. Hors périmètre immédiat

Aucun connecteur fournisseur, format spécialisé, algorithme climatique particulier, modèle d'IA ou règle de décision n'est considéré comme implémenté ou sélectionné par cette décision. Ces choix nécessitent des spécifications, des références scientifiques, des critères d'acceptation et des tests dédiés.
