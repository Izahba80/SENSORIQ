# SensorIQ Next — Architecture technique détaillée, modèle physique et plan de travail (v2.0)

*Complète les documents 01 à 07 (v1.0) · Phase 0 · 4 décembre 2026 · Statut : proposition à valider au jalon G0*

## 0. Comment lire ce document

- Il transforme les « options à instruire » du document 04 en **décisions proposées** (ADR-001 à ADR-018). Chacune a ses alternatives et, quand elle est risquée, un **spike** : un essai court et borné qui la confirme ou l'infirme avant de la figer, comme l'exige le §13 du document 04.
- Il livre les deux pièces qui manquaient à la phase 0 : le **modèle de données physique** (§7) et le **registre des décisions** (§1). Il adapte aussi le plan 06 à un développement **à temps partiel** (§15 et §16).
- Statuts : **Proposée** (raisonnable sans essai) · **À valider** (spike obligatoire) · **À confirmer** (dépend d'une préférence du propriétaire) · **Différée** (décidée à une échéance précise, pas avant). Rien n'est figé avant le jalon G0 : les « Proposée » deviennent « Acceptée » après le squelette de la phase 0, les « À valider » après leur spike.
- Limites : les comparaisons reposent sur l'état général de l'écosystème, sans enquête fraîche à la date du jour. Aucune version de bibliothèque n'est figée ici ; chaque spike vérifie licence, maintenance et performance au moment de la décision.

## 1. Registre des décisions

| ADR | Décision | Alternative écartée | Statut |
| --- | --- | --- | --- |
| 001 | Monolithe modulaire + processus workers | Microservices | Proposée |
| 002 | Python 3.12, uv, typage strict (mypy), ruff | Autre langage pour le cœur | Proposée |
| 003 | API REST /api/v1 en FastAPI + Pydantic ; SSE et WebSocket | Django REST, Flask | Proposée |
| 004 | Métadonnées : SQLite (local) / PostgreSQL (en ligne) via SQLAlchemy 2 + Alembic | SQLite partout, PostgreSQL partout | Proposée |
| 005 | Données tabulaires : Parquet immuable adressé par contenu, interrogé par un DuckDB éphémère | HDF5, tables SQLite, Polars en parallèle | À valider (S1) |
| 006 | Schéma dynamique : colonnes physiques à identifiants stables (c001…), noms affichés en métadonnées | Noms d'origine comme colonnes | À valider (S1) |
| 007 | Exécutions : file en base + workers en processus, annulation coopérative | Celery/Redis, Prefect | À valider (S2) |
| 008 | Contrat de module (SDK) + tests de contrat communs | Fonctions libres sans contrat | Proposée |
| 009 | UI : SPA React + TypeScript servie par l'API | UI 100 % Python (NiceGUI, Streamlit) | À confirmer |
| 010 | Graphiques : spécifications Vega-Lite (JSON) + vl-convert, agrégation côté serveur | Plotly, ECharts | À valider (S3) |
| 011 | Authentification maison sur argon2id + sessions serveur ; jeton de lancement en local | Bibliothèque d'auth couplée à l'ORM | Proposée |
| 012 | Distribution : lanceur + navigateur d'abord, puis PyInstaller + pywebview ; Docker en ligne | Electron, Tauri | À valider (S4) |
| 013 | Extensions : trois niveaux de confiance, isolation par processus | Exécution en processus pour tous | Différée (phase 11, S5) |
| 014 | Temps réel : collecteurs séparés, micro-lots vers Parquet | Kafka/Flink, TimescaleDB | Différée (phase 10) |
| 015 | Rapports : modèle intermédiaire commun → HTML, PDF, DOCX | Trois gabarits indépendants | Différée (phase 11, S6) |
| 016 | Modèles ML : skops ou joblib signé, jamais de pickle non vérifié | Pickle brut | Proposée |
| 017 | Temps : UTC en interne + fuseau d'origine conservé ; tzdata embarqué | Heures locales naïves | Proposée |
| 018 | Licences : cœur 100 % permissif ; GPL/AGPL exclues ou isolées en processus externe | Dépendances sans filtre | Proposée |

**Spikes** (chacun limité à 2 séances et conclu par un ADR écrit, même négatif) : **S1** stockage et benchmark 1 M / 10 M de lignes · **S2** file d'exécutions, annulation, limites mémoire sous Windows et Linux · **S3** dix familles de graphiques en Vega-Lite avec export · **S4** paquet PyInstaller + pywebview contenant DuckDB et scikit-learn, sous Windows et Linux · **S5** confinement des extensions · **S6** rapports PDF et DOCX.

## 2. Contraintes qui structurent l'architecture

Au-delà du cahier des charges, sept contraintes pèsent sur les choix :

1. **Développeur unique, par séances courtes, plusieurs projets en parallèle.** L'architecture doit rendre la reprise bon marché : conventions strictes, contrats typés, boucle de test de moins de 30 secondes, branche principale toujours verte, décisions écrites (ADR), note de passation à chaque séance.
2. **Développement sous Linux/WSL, cible Windows.** Intégration continue Windows dès la phase 0 : chemins, encodages, verrous de fichiers et base de fuseaux horaires (tzdata) sont les pièges habituels.
3. **Hors ligne par défaut.** Aucune dépendance à un CDN (scripts, polices, tuiles de carte) à l'exécution, aucune extension téléchargée à la volée, reprise des imports et des téléversements après une coupure.
4. **Zéro coût de licence, cœur permissif**, pour laisser ouvert le choix de licence du projet (§9 du cahier).
5. **Rigueur avant vitesse.** Un résultat faux mais plausible est le pire défaut du produit : aucun module n'est livré sans tests de référence.
6. **10 millions d'observations = objectif d'entrées/sorties, de statistiques et de graphiques**, pas une promesse pour les algorithmes quadratiques (voir 6.6).
7. **Développement assisté par un agent de code** (le §18 du plan 06 va dans ce sens) : dépôt lisible par un agent, avec un fichier AGENTS.md, de petits fichiers, des contrats explicites et des tests comme critères d'acceptation.

## 3. Vue d'ensemble

```
Client (navigateur ou coque desktop) : SPA React/TypeScript, Vega-Embed, i18n FR/EN
    │  HTTP/JSON · SSE · WebSocket  (127.0.0.1 en local, HTTPS en ligne)
API (FastAPI) : authentification, validation, OpenAPI
    │
Application : cas d'usage, permissions, orchestration     ┐ cœur
Domaine : entités, règles métier, invariants (Python pur) ┘ sans entrées/sorties
    │  ports : MetadataStore · ObjectStore · JobQueue · SecretStore
Adaptateurs : SQLite/PostgreSQL · fichiers · table execution · trousseau ou variables d'environnement
    │
Workers (processus séparés) : modules scientifiques via le SDK
    DuckDB éphémère + Arrow · écriture dans scratch/ puis promotion atomique
```

**Trois types de processus** : `api`, `worker` (un ou plusieurs) et, selon le besoin, `scheduler` et `collecteurs` (temps réel). En local, un **superviseur** lancé par `sensoriq serve` démarre l'ensemble ; en ligne, chacun est un conteneur.

**Règle de dépendance**, vérifiée en intégration continue (import-linter) : `domain` n'importe rien ; `application` importe `domain` et définit les ports ; `adapters` implémentent les ports ; `api` appelle `application` ; `modules` n'importent que `sdk` et les bibliothèques numériques. Aucun cycle. Un module scientifique ne connaît ni la base, ni l'API, ni le disque : c'est ce qui rend les calculs testables seuls et les deux déploiements identiques.

|  | Local | En ligne |
| --- | --- | --- |
| Processus | superviseur : api + workers | conteneurs api, worker, scheduler, collecteurs |
| Métadonnées | SQLite (WAL) | PostgreSQL |
| Objets | dossier de l'utilisateur | volume, puis stockage compatible S3 |
| Accès | 127.0.0.1 + jeton de lancement | HTTPS (Caddy), comptes, sessions, rôles |
| Sortie réseau | refusée par défaut | connecteurs explicitement configurés |

## 4. Choix technologiques (comparaisons exigées par le §12 du document 04)

Critères appliqués à chaque choix : fonctionnement hors ligne, maturité, licence, performance, sécurité, coût de maintenance pour un développeur seul.

### 4.1 Interface et coque desktop (ADR-009, ADR-012)

**Décision.** SPA React + TypeScript (Vite), compilée en fichiers statiques servis par l'API : les mêmes écrans en local et en ligne. Bibliothèques : TanStack Query (état serveur), TanStack Table + Virtual (grilles virtualisées), i18next (FR/EN), composants accessibles (Radix/shadcn), Vega-Embed (graphiques). Coque desktop **différée** : d'abord un lanceur qui ouvre le navigateur par défaut, puis pywebview (WebView2 sous Windows, WebKitGTK sous Linux).

**Écartées.** NiceGUI, Streamlit, Dash : démarrage très rapide, mais mal adaptés aux onglets multiples, à un éditeur de pipelines, à l'accessibilité et à l'i18n fines. Electron, Tauri : coque lourde ou seconde chaîne d'outils (Node, Rust).

**Risque.** Le front-end est le plus gros poste de travail pour un développeur seul. Parades : six écrans seulement jusqu'à la phase 3 ; API d'abord (l'interface reste remplaçable) ; formulaires de paramètres générés depuis le JSON Schema des modules (aucun code d'interface par module) ; plan B NiceGUI pour un prototype si la SPA bloque. **À confirmer par le propriétaire.**

### 4.2 API (ADR-003)

**Décision.** FastAPI + Pydantic v2 : OpenAPI automatique (exigé par le §4.12 du cahier), validation typée, SSE pour la progression des exécutions, WebSocket pour les flux. Client TypeScript généré depuis OpenAPI, ce qui garde interface et API synchrones.

**Écartées.** Django REST (ORM imposé, lourd), Flask (validation et OpenAPI à assembler), Litestar (bon, écosystème plus petit).

### 4.3 Métadonnées transactionnelles (ADR-004)

**Décision.** SQLAlchemy 2 + Alembic ; SQLite en mode WAL en local, PostgreSQL en ligne : **même schéma, même code**, testés sur les deux moteurs en intégration continue.

**Pièges à neutraliser dès le départ.** `PRAGMA foreign_keys=ON` à chaque connexion SQLite (désactivé par défaut) ; un seul écrivain à la fois en SQLite : transactions courtes, `busy_timeout`, `BEGIN IMMEDIATE` pour écrire, jamais d'écriture de gros fichier dans une transaction ; aucune fonctionnalité propre à un moteur dans le cœur ; identifiants UUIDv7 générés côté application ; JSON validé par Pydantic aux frontières.

**Écartées.** SQLite partout (pas de multi-utilisateur en ligne), PostgreSQL partout (installation locale trop lourde).

### 4.4 Stockage analytique des grands tableaux (ADR-005, ADR-006)

**Décision.** Chaque version d'un jeu de données est un ensemble de fichiers **Parquet** (compression zstd, groupes de lignes de l'ordre de 10⁵ à 10⁶ lignes), **immuables et adressés par leur empreinte SHA-256**. Les requêtes passent par **DuckDB** : moteur embarqué, SQL, lecture directe de Parquet et de CSV, exécution hors mémoire, fonctions utiles ici (`time_bucket`, jointure ASOF pour synchroniser des canaux, quantiles exacts et approchés). DuckDB est **éphémère** : une connexion en mémoire par exécution, des vues sur les fichiers de l'espace concerné, aucun fichier de base DuckDB à sauvegarder ni à migrer. Arrow sert d'échange avec NumPy, pandas et scikit-learn.

**Réglages de sûreté.** Pas d'installation automatique d'extensions ni d'accès externe inutile (réglages `autoinstall_known_extensions`, `autoload_known_extensions`, `enable_external_access`, à vérifier au spike), pour tenir la règle « aucune donnée sortante, aucun téléchargement caché ».

**Écartées.** HDF5 (concurrence faible, portabilité moyenne : réservé à l'import et à l'export), tables SQLite (lentes en analytique), Polars **en plus** de DuckDB (recouvrement : deux paradigmes pour un seul développeur, à reconsidérer sur besoin démontré), TimescaleDB et ClickHouse (disproportionnés en local).

**Schéma dynamique (ADR-006).** Les colonnes physiques portent des identifiants stables (c001, c002…) ; noms affichés, types confirmés, rôles et unités vivent dans `column_definition`. Un renommage ou un changement de rôle est donc une **nouvelle version sans réécriture des données**, et le nom d'origine reste inscrit dans les métadonnées du fichier Parquet.

**Hors tableaux.** Images, rasters et cubes multidimensionnels : format interne tranché à la phase 8 (Zarr ou NetCDF4/HDF5 ; ces formats ne sont pas interchangeables, §3.5 du document 04). Le manifeste de version (§6.4) sait déjà lister des fichiers de n'importe quel format.

**Spike S1.** Générer 1 M et 10 M de lignes (5, 20 et 100 colonnes ; types mixtes ; 0 %, 5 % et 30 % de valeurs manquantes) ; mesurer import, `describe`, agrégation temporelle, écriture Parquet et mémoire maximale ; comparer aux objectifs du §17.

### 4.5 Moteurs de calcul par domaine (ADR-002, ADR-018)

| Domaine | Bibliothèques retenues | Notes |
| --- | --- | --- |
| Tableaux, SQL | DuckDB, PyArrow | pandas et NumPy aux frontières seulement |
| Statistiques | SciPy, statsmodels | moments incrémentaux (Welford, Pébay) et sommes compensées pour la stabilité numérique |
| Apprentissage automatique | scikit-learn (dont HistGradientBoosting), SHAP | XGBoost et LightGBM : extensions ultérieures |
| Anomalies, imputation | scikit-learn : IsolationForest, LocalOutlierFactor, OneClassSVM, KNNImputer, IterativeImputer | IterativeImputer est classé expérimental par scikit-learn : le signaler dans l'interface |
| Séries temporelles | statsmodels : ARIMA, SARIMAX, lissage exponentiel, STL | validation chronologique et intervalles écrits dans le cœur |
| Multivarié | scikit-learn : PCA, FastICA, PLS, LDA, QDA, t-SNE, FactorAnalysis ; umap-learn | éviter factor\_analyzer (GPL) |
| Signal | SciPy.signal, PyWavelets |  |
| Unités, incertitudes | pint, uncertainties ; propagation Monte-Carlo en NumPy |  |
| Calcul numérique | NumPy, SciPy (linalg, integrate, optimize, interpolate) | formules utilisateur : évaluateur d'expressions à liste blanche, jamais eval ni exec |
| Images | scikit-image, Pillow | OpenCV en option |
| Géospatial | pyproj, shapely, geopandas, rasterio | tuiles de carte locales (PMTiles) |
| Multidimensionnel | xarray avec netCDF4, h5netcdf, zarr | Dask seulement si un besoin hors mémoire est démontré ; Zarr : vérifier la version du format au spike |

### 4.6 Exécutions et file de tâches (ADR-007)

**Décision.** Une **file persistée dans la table `execution`** (§7), consommée par des workers en **processus séparés** : isolation des plantages, des fuites mémoire et du GIL, annulation par arrêt du processus, limites de ressources par processus. Prise d'une tâche par une requête atomique : `UPDATE … RETURNING` sur SQLite (version 3.35 ou plus), `FOR UPDATE SKIP LOCKED` sur PostgreSQL. Le tout derrière un port `JobQueue`. Planification temporelle (automatisations) : APScheduler.

**Pourquoi pas Celery, RQ, Dramatiq, arq.** Ils exigent un courtier (Redis ou RabbitMQ) : inacceptable pour une installation locale hors ligne, et leurs états ne correspondent pas aux six états du cahier (en attente, en cours, suspendu, terminé, échoué, annulé). Redis a en outre changé de licence selon les versions, avec des conditions non permissives. Prefect et Dagster : orchestrateurs de plateforme, disproportionnés.

**Garde-fou de complexité.** Si cette file dépasse environ 800 lignes ou doit devenir multi-nœuds, basculer vers Procrastinate (PostgreSQL) ou Celery derrière le même port.

**Spike S2.** Annulation coopérative puis arrêt forcé ; orphelins (battement de cœur manquant) ; limite mémoire par processus (cgroups ou `resource` sous Linux, Job Object sous Windows) ; concurrence SQLite avec 1 API et 4 workers.

### 4.7 Authentification et autorisations (ADR-011)

**Local.** Un propriétaire local ; le serveur n'écoute que sur 127.0.0.1 ; un **jeton aléatoire par lancement** est exigé (posé en cookie par le lanceur) et les en-têtes Host et Origin sont vérifiés, car un serveur local est attaquable depuis une page web malveillante (CSRF, DNS rebinding). Mot de passe local optionnel.

**En ligne.** Mots de passe hachés en argon2id (au minimum 19 Mio, 2 itérations, 1 thread selon l'OWASP, à calibrer sur le matériel) ; sessions **côté serveur** (jeton opaque en cookie HttpOnly, Secure, SameSite, haché en base, révocable) ; protection CSRF ; limitation de débit par compte et par adresse ; réponses uniformes contre l'énumération de comptes ; TOTP en option ultérieure. Rôles par espace (propriétaire, éditeur, lecteur) traduits en permissions explicites dans le code. OIDC possible plus tard par un adaptateur.

**Pourquoi un module maison.** Il reste petit (environ 400 lignes), auditable, indépendant de l'ORM et identique en local et en ligne ; il s'appuie sur des primitives éprouvées (argon2-cffi) et sera revu avant la mise en ligne (jalon G12, liste de contrôle OWASP ASVS niveau 2).

### 4.8 Distribution multiplateforme (ADR-012)

**Décision.** (1) Dès la phase 1 : `uv` et la commande `sensoriq serve`, qui ouvre le navigateur : aucun paquet à maintenir. (2) Bêta : bundle PyInstaller (mode dossier, pas fichier unique, pour le temps de démarrage) + pywebview ; installateurs Inno Setup (Windows), AppImage et .deb (Linux). (3) En ligne : image Docker multi-étapes + Docker Compose (Caddy, api, worker, PostgreSQL).

**Pourquoi tôt.** Les bibliothèques à extensions natives (DuckDB, scikit-learn, GDAL via rasterio, HDF5) sont la cause classique d'échecs de paquetage découverts trop tard : **spike S4** dès la phase 1.

**Réserves.** WebKitGTK n'est pas toujours disponible sous Linux : on reste alors sur lanceur + navigateur. La signature de code Windows a un coût ; sans elle, SmartScreen avertit. L'installateur peut dépasser 500 Mo avec la pile scientifique complète : prévoir des **packs optionnels** (géospatial, images, multidimensionnel). Plan B de paquetage : Briefcase ou conda-constructor.

**Mises à jour.** Manifeste de version signé (Ed25519), vérifié avant installation, avec sauvegarde automatique avant migration (§12).

### 4.9 Visualisation scientifique (ADR-010)

**Principe directeur.** Le navigateur ne reçoit jamais 10 millions de points : toute requête graphique est **agrégée à la résolution d'affichage côté serveur** (par pixel : minimum, maximum, premier et dernier point, dite M4, ou LTTB ; histogrammes, quantiles et densités calculés en SQL ; matrices de corrélation et spectrogrammes réduits à moins de 100 000 cellules). Un zoom ou un déplacement redemande les données au serveur. Les sources ne sont jamais modifiées (document 04, §4).

**Décision.** Un graphique est une **spécification déclarative Vega-Lite (JSON)**, stockée comme artefact avec la référence de sa requête : rendu interactif dans l'interface (Vega-Embed), **rendu statique identique dans les rapports, sans navigateur**, grâce à vl-convert (SVG, PNG, PDF), et régénération depuis la configuration conservée (§2.7 de l'architecture fonctionnelle).

**Alternatives.** Plotly : très riche, mais l'export statique côté serveur dépend d'un navigateur sans interface. ECharts : excellent en canvas, même limite pour les rapports. Les deux restent le plan B si S3 échoue sur une famille de graphiques.

**Spike S3.** Les dix familles du cahier avec 20 000 points, exports SVG et PDF, latence d'un zoom (objectif : p95 inférieur à 500 ms en local), contrastes et accessibilité.

**Cartes.** MapLibre avec tuiles locales (PMTiles) ; jamais de serveur de tuiles tiers sans consentement explicite.

### 4.10 Extensions et confinement (ADR-013)

**Trois niveaux de confiance.** (1) **Modules du cœur** : dans le dépôt, exécutés dans le worker. (2) **Extensions signées** (première partie) : paquet Python déclaré par point d'entrée, exécuté dans un sous-processus. (3) **Extensions tierces ou scripts utilisateur** : sous-processus **confiné** (pas de réseau, lecture seule sur la tranche de données fournie, écriture dans un dossier temporaire, limites de processeur, de mémoire et de durée, permissions déclarées dans un manifeste), **inactives par défaut** (§18 des règles métier).

**Réalité du confinement.** Sous Linux, bubblewrap ou Landlock/seccomp donnent une isolation sérieuse. Sous Windows, les Job Objects limitent les ressources mais n'isolent ni le système de fichiers ni le réseau aussi finement : en V1, les extensions tierces y sont **refusées ou signalées comme non confinées**. WebAssembly est écarté (les extensions natives de la pile scientifique n'y fonctionnent pas).

**Décision différée à la phase 11**, après le spike S5. D'ici là, seuls les modules du cœur existent, mais le contrat SDK (§8) est déjà celui des futures extensions.

## 5. Structure du dépôt et des modules

```
sensoriq/
  pyproject.toml  uv.lock  justfile  AGENTS.md
  src/sensoriq/
    sdk/           contrat de module : types stables, aucune dépendance lourde
    domain/        entités, règles métier, invariants (Python pur)
    application/   cas d'usage, permissions, orchestration ; définit les ports
    adapters/      SQL, magasin d'objets, DuckDB, file d'exécutions, secrets
    modules/       modules scientifiques : stats/, quality/, ml/, timeseries/, signal/ ...
    api/           FastAPI, schémas HTTP, SSE et WebSocket
    cli/           serve, migrate, bench, diag
  web/             SPA React/TypeScript
  tests/           unit/ integration/ scientific/ performance/ security/ e2e/ fixtures/
  benchmarks/      générateurs de données et scénarios
  docs/            adr/ tasks/ user/fr/ user/en/ HANDOFF.md PARKING.md
  deploy/          docker/ installers/
```

Conventions : un module scientifique = un dossier avec `manifest.py`, `run.py`, un `README.md` qui sert de contrat (entrées, hypothèses, limites, références) et ses tests de référence. Identifiants de module en `famille.opération` (`stats.describe`, `quality.detect_outliers`). Erreurs applicatives = exceptions typées portant un **code stable** (`schema.incompatible_type`), jamais des messages localisés : la traduction se fait côté client. Fichiers courts (repère : moins de 400 lignes), aucune dépendance circulaire.

## 6. Noyau de données

### 6.1 Disposition sur disque et écriture atomique

```
{data_root}/
  meta.db                      SQLite en local (en ligne : PostgreSQL, DSN en configuration)
  objects/ab/cd/{sha256}       objets immuables : sources, Parquet, artefacts, manifestes
  scratch/{execution_id}/      sorties temporaires d'une exécution
  backups/   logs/   tmp/
```

**Cycle d'écriture.** Une exécution écrit dans `scratch/`. À la fin, chaque fichier est synchronisé sur disque (fsync), son SHA-256 est calculé, puis le fichier est **renommé** dans `objects/` (même volume : opération atomique). Une seule transaction SQL enregistre ensuite objets, versions, artefacts et état. En cas d'échec, `scratch/` est purgé ; un objet orphelin éventuel est ramassé par une tâche de nettoyage. Un objet n'est jamais modifié ni écrasé ; deux contenus identiques partagent le même fichier.

### 6.2 Import en sept étapes

| Étape | Rôle | Points d'attention |
| --- | --- | --- |
| 1. Inspection | encodage (charset-normalizer), séparateur, en-tête, feuilles XLSX | heuristiques puis confirmation ; aucune supposition silencieuse |
| 2. Aperçu | 200 premières lignes, types proposés, avertissements | l'utilisateur voit tout avant que quoi que ce soit soit écrit |
| 3. Configuration | types, rôles, unités, valeurs manquantes, formats de date, séparateur décimal | enregistrée avec l'import, donc rejouable |
| 4. Lecture | CSV : DuckDB avec types explicites ; XLSX : python-calamine ou openpyxl en lecture seule ; XLS : xlrd ; JSON : voir 6.3 | lecture en flux, mémoire bornée |
| 5. Validation | conversion cellule par cellule | lignes rejetées dans un fichier annexe avec code de motif ; jamais de conversion silencieuse |
| 6. Écriture | Parquet dans scratch, promotion atomique | voir 6.1 |
| 7. Enregistrement | source, version 1, schéma, rapport d'import | une seule transaction |

Un import interrompu repart de l'étape 4 : la source est déjà dans le magasin d'objets, rien n'est retéléversé.

### 6.3 Types, valeurs sentinelles et JSON

**Types.** La détection est une **proposition**, jamais une décision. Les ambiguïtés (jj/mm contre mm/jj, virgule décimale, séparateur de milliers, fuseau absent) sont signalées et à confirmer.

**Valeurs sentinelles.** Configurables par colonne (-9999, -999, NA, n/a, cellule vide) : elles sont fréquentes dans les séries météorologiques et hydrologiques. Elles sont converties en valeurs manquantes **avec trace** ; la valeur d'origine reste dans la source, qui n'est jamais modifiée.

**JSON.** Quatre structures prises en charge : tableau d'objets, NDJSON, objet de colonnes (clé → tableau), objets imbriqués aplatis sur un niveau (profondeur configurable, noms en notation pointée). Les gros tableaux JSON sont lus en flux (ijson) ; NDJSON est recommandé.

### 6.4 Schéma dynamique et manifeste de version

Les colonnes physiques `c001`, `c002`… sont **stables sur toute la lignée** d'un jeu de données. Les requêtes sont produites par un **constructeur structuré** : jamais de SQL venant du client, identifiants résolus par identifiant de colonne, valeurs passées comme paramètres. Pour l'affichage, une vue DuckDB associe les noms affichés aux colonnes physiques.

```
manifeste de version (JSON, stocké comme objet immuable)
  format_version : 1
  parts : [ { sha256, colonnes : [c001, c002, ...], lignes : [0, 1048575], octets } ]
  schema_hash, content_hash
```

**Statut par cellule.** Imputations, interpolations et valeurs masquées sont portées par des **colonnes compagnes** (`c007__src` : observée, manquante d'origine, invalide, masquée pour évaluation, imputée). Une estimation n'est ainsi jamais confondue avec une observation (§6 des règles métier).

**Optimisation prévue, hors V1.** Une version dérivée « par ajout de colonnes » sans réécriture (jointure positionnelle sur des fichiers de même ordre de lignes) est permise par le format du manifeste. La V1 réécrit la table complète : plus simple, et suffisant tant que S1 ne dit pas le contraire.

### 6.5 Versions, provenance et reproductibilité

- Un jeu de données est un **graphe de versions** (`parent_version_id`, `produced_by_execution`) ; la lignée se lit par requête récursive.
- `execution_io` relie chaque exécution à ses entrées et sorties : la provenance est un graphe interrogeable (« d'où vient cette courbe ? »).
- **Clé de cache** = empreinte de (module et version, paramètres, empreintes des entrées, graine, empreinte d'environnement). Un résultat déjà calculé est proposé tel quel, avec option de recalcul.
- **Reproductibilité** : graine enregistrée ; nombre de threads des bibliothèques numériques fixé (threadpoolctl) quand le module se déclare déterministe. L'égalité bit à bit entre machines n'est pas garantie (algèbre linéaire optimisée) : elle est remplacée par une **tolérance définie et testée** pour chaque module.
- **Empreinte d'environnement** = empreinte du fichier de verrouillage des dépendances + versions des bibliothèques scientifiques clés.

### 6.6 Grands volumes : budget mémoire et classes d'échelle

**Budget mémoire** (float64, hors surcoût de calcul) :

| Lignes × colonnes numériques | Mémoire brute |
| --- | --- |
| 10 M × 10 | 0,8 Go |
| 10 M × 50 | 4 Go |
| 10 M × 100 | 8 Go |

pandas et NumPy multiplient souvent ce chiffre par 2 à 3 pendant un calcul : au-delà d'une vingtaine de colonnes sur une machine de 8 Go, le traitement par blocs ou la sélection de colonnes devient obligatoire.

**Classes de passage à l'échelle.** Chaque manifeste de module déclare la sienne ; elle pilote les garde-fous.

| Classe | Exemples | Politique |
| --- | --- | --- |
| STREAMING | effectifs, moyenne, variance, asymétrie, aplatissement (Welford, Pébay), min/max, histogrammes, Z-score, filtres par blocs, agrégations, rééchantillonnage | pleine échelle (10 M), mémoire constante |
| BLOCKWISE | quantiles, médiane, MAD, IQR exacts par colonne ; FFT d'une série ; Isolation Forest (entraînement sur sous-échantillon par conception) ; K-Means par mini-lots ; HistGradientBoosting | pleine échelle, une ou quelques colonnes en mémoire |
| IN\_MEMORY | régressions multi-colonnes, Random Forest, PCA, ARIMA | estimation mémoire avant lancement ; refus ou échantillonnage explicite |
| QUADRATIC | SVM à noyau, One-Class SVM, LOF, KNN (imputation, classification), t-SNE, UMAP, DBSCAN dense | plafond de lignes (valeurs initiales : 50 000 ; 100 000 pour t-SNE et UMAP ; à calibrer) ; échantillonnage stratifié ou chronologique **explicite**, affiché dans le résultat et la provenance |

**Garde-fous communs.** (1) `estimate()` avant lancement, montré à l'utilisateur ; (2) budget de 60 % de la mémoire disponible au démarrage de l'exécution (psutil) ; (3) au plus deux exécutions lourdes simultanées par défaut ; (4) limite mémoire par processus (cgroups ou `resource` sous Linux, Job Object sous Windows) ; (5) tout échantillonnage est un paramètre visible et journalisé, jamais appliqué en silence.

### 6.7 Temps et fuseaux horaires (ADR-017)

- UTC en interne ; fuseau d'origine conservé comme métadonnée de colonne ; aucune heure locale naïve acceptée sans confirmation ; heure d'été gérée par zoneinfo.
- Le paquet **tzdata est obligatoire sous Windows** (pas de base de fuseaux fournie par le système). Les regroupements temporels s'appuient sur le module ICU de DuckDB.
- **Aucune hypothèse de fréquence** : irrégularités, doublons d'horodatage et trous sont détectés à l'import et affichés. Le rééchantillonnage est une opération explicite et journalisée.

### 6.8 Flux, suppression et rétention

- **Flux.** Un jeu de données de type `stream` est une suite de partitions Parquet en ajout seul par période (heure ou jour), compactées en tâche de fond. Une **version** est un instantané (liste de partitions + filigrane) : une analyse sur données vivantes reste reproductible.
- **Suppression.** Les objets sont comptés par références (versions, artefacts, sources). Suppression logique, puis corbeille de 30 jours, puis ramassage. La **purge définitive** reste possible sur demande, avec contrôle des dépendances et trace d'audit sans contenu.
- **Sauvegarde et restauration** : voir §12.

## 7. Modèle de données physique

**Conventions.** Identifiants UUIDv7 (ordre temporel) : TEXT en SQLite, UUID en PostgreSQL. Horodatages en UTC (TIMESTAMP en SQLite, TIMESTAMPTZ en PostgreSQL). JSON : TEXT en SQLite, JSONB en PostgreSQL, contenu validé par Pydantic. Suppression logique (`deleted_at`) puis purge ; `audit_event` en ajout seul.

**Isolation par espace.** Toute table métier porte `workspace_id`. Les références entre tables métier utilisent des **clés composées** (`workspace_id`, `id`) : il devient physiquement impossible qu'une version référence un jeu de données d'un autre espace. Tout dépôt (repository) exige `workspace_id` ; PostgreSQL ajoute des politiques RLS en défense en profondeur (en ligne).

**Tables du socle (phases 1 à 3).**

```sql
CREATE TABLE app_user (
  id            TEXT PRIMARY KEY,
  username      TEXT NOT NULL UNIQUE,
  password_hash TEXT,                              -- argon2id ; NULL pour le propriétaire local sans mot de passe
  state         TEXT NOT NULL DEFAULT 'active',   -- active | disabled | locked
  locale        TEXT NOT NULL DEFAULT 'fr',
  created_at    TIMESTAMP NOT NULL,
  updated_at    TIMESTAMP NOT NULL
);

CREATE TABLE session (
  id         TEXT PRIMARY KEY,
  user_id    TEXT NOT NULL REFERENCES app_user(id),
  token_hash TEXT NOT NULL UNIQUE,                -- jamais le jeton en clair
  created_at TIMESTAMP NOT NULL,
  expires_at TIMESTAMP NOT NULL,
  revoked_at TIMESTAMP
);

CREATE TABLE workspace (
  id               TEXT PRIMARY KEY,
  owner_id         TEXT NOT NULL REFERENCES app_user(id),
  name             TEXT NOT NULL,
  description      TEXT,
  state            TEXT NOT NULL DEFAULT 'active', -- active | archived | deleting
  retention_policy JSON NOT NULL,
  settings         JSON NOT NULL,
  created_at       TIMESTAMP NOT NULL,
  updated_at       TIMESTAMP NOT NULL,
  UNIQUE (owner_id, name)
);

CREATE TABLE workspace_member (
  workspace_id TEXT NOT NULL REFERENCES workspace(id),
  user_id      TEXT NOT NULL REFERENCES app_user(id),
  role         TEXT NOT NULL,                     -- owner | editor | viewer
  PRIMARY KEY (workspace_id, user_id)
);

CREATE TABLE stored_blob (                        -- objets immuables dédupliqués
  sha256     TEXT PRIMARY KEY,
  size_bytes BIGINT NOT NULL,
  media_type TEXT,
  created_at TIMESTAMP NOT NULL
);

CREATE TABLE source_file (
  id            TEXT PRIMARY KEY,
  workspace_id  TEXT NOT NULL REFERENCES workspace(id),
  blob_sha256   TEXT NOT NULL REFERENCES stored_blob(sha256),
  original_name TEXT NOT NULL,
  format        TEXT NOT NULL,                    -- csv | xlsx | xls | json ...
  origin        TEXT,
  retention     TEXT NOT NULL DEFAULT 'kept',     -- kept | expired | purged
  imported_at   TIMESTAMP NOT NULL,
  UNIQUE (workspace_id, id)
);

CREATE TABLE execution (                          -- file d'exécutions ET provenance
  id              TEXT PRIMARY KEY,
  workspace_id    TEXT NOT NULL REFERENCES workspace(id),
  parent_id       TEXT REFERENCES execution(id),  -- étape d'un pipeline
  kind            TEXT NOT NULL,                  -- import | module | pipeline | export ...
  module_id       TEXT,                           -- ex. stats.describe
  module_version  TEXT,
  state           TEXT NOT NULL,                  -- queued | running | paused | succeeded | failed | cancelled
  priority        INTEGER NOT NULL DEFAULT 0,
  params          JSON NOT NULL,
  cache_key       TEXT,
  seed            BIGINT,
  env_fingerprint TEXT,                           -- empreinte du verrouillage + versions clés
  triggered_by    TEXT NOT NULL,                  -- user:{id} | automation:{id} | system
  progress        REAL,
  worker_id       TEXT,
  heartbeat_at    TIMESTAMP,
  created_at      TIMESTAMP NOT NULL,
  started_at      TIMESTAMP,
  finished_at     TIMESTAMP,
  resources       JSON,                           -- durée, RAM max, CPU, octets lus et écrits
  error           JSON,                           -- code stable + paramètres + trace technique
  log_sha256      TEXT REFERENCES stored_blob(sha256),
  UNIQUE (workspace_id, id)
);
CREATE INDEX ix_execution_queue ON execution (state, priority DESC, created_at);
CREATE INDEX ix_execution_cache ON execution (workspace_id, cache_key);

CREATE TABLE dataset (
  id                 TEXT PRIMARY KEY,
  workspace_id       TEXT NOT NULL REFERENCES workspace(id),
  name               TEXT NOT NULL,
  description        TEXT,
  content_kind       TEXT NOT NULL,               -- table | timeseries | signal | stream | image_set | geo_vector | geo_raster | ndarray
  origin             TEXT NOT NULL DEFAULT 'observation', -- observation | derived | prediction | simulation | interpolation
  current_version_id TEXT,                        -- référence vérifiée par le code (dépendance circulaire)
  deleted_at         TIMESTAMP,
  created_at         TIMESTAMP NOT NULL,
  UNIQUE (workspace_id, id)
);

CREATE TABLE dataset_version (
  id                    TEXT PRIMARY KEY,
  workspace_id          TEXT NOT NULL,
  dataset_id            TEXT NOT NULL,
  version_no            INTEGER NOT NULL,
  parent_version_id     TEXT REFERENCES dataset_version(id),
  produced_by_execution TEXT REFERENCES execution(id),
  manifest_sha256       TEXT NOT NULL REFERENCES stored_blob(sha256), -- manifeste JSON des parties Parquet
  format_version        INTEGER NOT NULL,
  row_count             BIGINT,
  column_count          INTEGER,
  content_hash          TEXT NOT NULL,
  schema_hash           TEXT NOT NULL,
  created_by            TEXT NOT NULL,            -- user:{id} | system
  created_at            TIMESTAMP NOT NULL,
  UNIQUE (dataset_id, version_no),
  UNIQUE (workspace_id, id),
  FOREIGN KEY (workspace_id, dataset_id) REFERENCES dataset (workspace_id, id)
);

CREATE TABLE column_definition (
  version_id     TEXT NOT NULL REFERENCES dataset_version(id),
  column_id      TEXT NOT NULL,                   -- identifiant stable : c001, c002 ...
  ordinal        INTEGER NOT NULL,
  source_name    TEXT NOT NULL,                   -- nom d'origine, immuable
  display_name   TEXT NOT NULL,
  detected_type  TEXT NOT NULL,
  confirmed_type TEXT NOT NULL,
  role           TEXT NOT NULL DEFAULT 'other',   -- measure | datetime | identifier | category | target | feature | other
  unit           TEXT,
  description    TEXT,
  missing_codes  JSON,                            -- valeurs sentinelles, ex. [-9999, 'NA']
  rules          JSON,                            -- bornes, valeurs permises
  PRIMARY KEY (version_id, column_id)
);

CREATE TABLE execution_io (                       -- graphe de provenance
  execution_id TEXT NOT NULL REFERENCES execution(id),
  direction    TEXT NOT NULL,                     -- in | out
  object_kind  TEXT NOT NULL,                     -- source_file | dataset_version | artifact | model_version
  object_id    TEXT NOT NULL,
  alias        TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (execution_id, direction, object_kind, object_id, alias)
);
CREATE INDEX ix_execution_io_object ON execution_io (object_kind, object_id);

CREATE TABLE artifact (
  id           TEXT PRIMARY KEY,
  workspace_id TEXT NOT NULL REFERENCES workspace(id),
  execution_id TEXT REFERENCES execution(id),
  kind         TEXT NOT NULL,                     -- chart | table | metrics | report | export | model | image
  title        TEXT,
  media_type   TEXT NOT NULL,
  blob_sha256  TEXT NOT NULL REFERENCES stored_blob(sha256),
  retention    TEXT NOT NULL DEFAULT 'kept',
  created_at   TIMESTAMP NOT NULL,
  UNIQUE (workspace_id, id)
);

CREATE TABLE audit_event (                        -- ajout seul : UPDATE et DELETE interdits par déclencheurs
  id            TEXT PRIMARY KEY,
  ts            TIMESTAMP NOT NULL,
  actor         TEXT NOT NULL,
  workspace_id  TEXT,
  action        TEXT NOT NULL,
  resource_kind TEXT,
  resource_id   TEXT,
  outcome       TEXT NOT NULL,                    -- success | denied | error
  context       JSON                              -- jamais de secret ni de contenu scientifique
);
CREATE INDEX ix_audit_ws_ts ON audit_event (workspace_id, ts);
```

**Tables des phases suivantes** (conçues au moment de leur phase, sur le même modèle : `workspace_id`, clés composées, JSON validé).

| Table(s) | Phase | Colonnes clés |
| --- | --- | --- |
| scientific\_metadata | 2 | subject\_kind, subject\_id, key, value (JSON), unit, source, period\_start, period\_end, method, license |
| analysis | 3 | execution\_id, kind, title, sélection (colonnes, filtres), interprétation |
| pipeline, pipeline\_version | 5 | version\_no, steps (JSON ordonné et validé), exigences de compatibilité ; une exécution parente et une exécution enfant par étape |
| ml\_model, model\_version | 6 | task, family, params, target\_column\_id, feature\_column\_ids, preprocessing, split, metrics, dépendances, objet du modèle signé |
| prediction\_run | 6 | model\_version\_id, input\_version\_id, output\_version\_id (jeu d'origine prediction), execution\_id |
| experiment, experiment\_trial | 8 | facteurs, niveaux, plan, réponses, résultats |
| calibration\_record, uncertainty\_record | 8 | instrument, référence, unité, domaine de validité, incertitude-type, méthode |
| stream\_source, stream\_state, connector, transfer\_log | 10 | protocole, secret\_ref, dernière réception, intervalles sans réception, liste d'autorisation, transferts sortants et consentement |
| reference, reference\_link | 11 | citation ou DOI vérifié, objet cité, statut de vérification |
| report, export\_job, notification, automation | 11 | modèle, sections (JSON), formats, déclencheur, conditions, actions ; l'exécution porte triggered\_by = automation:{id} |
| plugin, plugin\_permission, share\_grant | 11 et 12 | manifeste, niveau de confiance, signature, permissions accordées ; objet, bénéficiaire, droits, expiration |
| backup\_record | 12 | portée, manifeste, empreinte, date de dernière vérification |

**Index.** Ceux du DDL ci-dessus suffisent au départ ; un index n'est ajouté qu'avec la requête mesurée qui le justifie.

**Migrations (Alembic).** Une migration par fonctionnalité ; schéma « étendre puis contracter » (ajouter, remplir, basculer, supprimer à la version suivante) ; jamais de migration destructive sans sauvegarde préalable ; chaque migration est testée depuis toutes les versions publiées jusqu'à la version courante, sur SQLite et sur PostgreSQL.

**Tests d'isolation.** Pour chaque fonction de dépôt, un test l'appelle avec l'identifiant d'un autre espace et vérifie qu'elle renvoie zéro ligne ou refuse.

## 8. Exécutions et contrat de module (SDK)

```python
# sensoriq/sdk/module.py : signatures stables du contrat
from typing import Protocol


class ScientificModule(Protocol):
    manifest: ModuleManifest

    def check(self, ctx: CheckContext) -> list[Diagnostic]:
        """Compatibilité : types, rôles, unités, dimensions, métadonnées requises."""

    def estimate(self, ctx: CheckContext) -> ResourceEstimate:
        """Mémoire, temps et disque attendus : refuser ou échantillonner avant lancement."""

    def run(self, ctx: RunContext) -> RunResult:
        """Lire par blocs, publier la progression, respecter l'annulation, écrire via ctx.emit_*."""
```

```
id: stats.describe              # identifiant stable
version: 1.2.0                  # semver ; un résultat qui change = nouvelle version
title: {fr: Statistiques descriptives, en: Descriptive statistics}
requires: colonnes, types, rôles, unités et métadonnées exigés
params_schema: JSON Schema généré depuis un modèle Pydantic
outputs: [table, figure, metrics, model]
scaling: STREAMING | BLOCKWISE | IN_MEMORY | QUADRATIC
interruptible: true
resumable: false
deterministic: true
references: [références bibliographiques vérifiables uniquement]
```

**Ce que le module reçoit (`RunContext`).** Ses entrées comme relations DuckDB paresseuses ou flux Arrow ; ses paramètres déjà validés ; `progress(fraction, message)` ; `should_cancel()` ; un dossier `scratch_dir` ; un générateur aléatoire initialisé par la graine enregistrée ; les méthodes `emit_table`, `emit_figure`, `emit_metrics`, `emit_model`. **Il ne touche jamais** la base, le réseau ni un fichier hors de `scratch_dir`.

**Cycle de vie d'une exécution.**

1. **Soumission** : l'API valide les paramètres contre le JSON Schema, appelle `check` (refus clair si incompatible) puis `estimate` (montré à l'utilisateur, refus si le budget est dépassé), et crée l'exécution à l'état `queued`.
2. **Prise en charge** par un worker (requête atomique), état `running`, battement de cœur toutes les 5 secondes. Un battement absent depuis plus de 30 secondes (valeurs initiales) rend l'exécution orpheline : `failed` avec le code `orphaned`, ou remise en file si le module est reprenable.
3. **Calcul** dans `scratch/{execution_id}/`, progression publiée par SSE. Annulation coopérative entre deux blocs, puis arrêt forcé du processus après un délai de grâce.
4. **Validation des sorties** (schéma, empreintes), **promotion atomique** vers `objects/`, puis une seule transaction : versions, artefacts, `execution_io`, état `succeeded`.
5. **Échec** : code d'erreur stable et paramètres (traduits côté client), trace technique dans le journal, sorties partielles supprimées, aucune version créée.
6. **Cache** : si une exécution réussie porte la même clé (§6.5), son résultat est proposé tel quel.

**Concurrence.** Taille du pool de workers = nombre de cœurs moins un (configurable) ; le gouverneur de ressources n'admet une exécution que si la somme des estimations mémoire reste dans le budget (§6.6).

**Tests de contrat**, génériques et exécutés pour chaque module : manifeste valide ; `check` refuse un type ou un rôle incompatible ; les entrées sont inchangées (empreinte avant et après) ; mêmes sorties à graine égale, dans la tolérance déclarée ; annulation honorée en moins de N secondes ; consommation réelle dans un facteur 2 de `estimate` ; chaque sortie porte sa provenance.

## 9. API

**Conventions.** Préfixe `/api/v1`, ressources au pluriel, JSON partout (Arrow IPC ou CSV en flux pour les exports volumineux). Erreurs au format **RFC 9457** (`application/problem+json`) avec un **code stable** et des paramètres, traduits par le client. Pagination par curseur. Concurrence optimiste (ETag et If-Match) sur les modifications. Clé d'idempotence (`Idempotency-Key`) pour les imports et les exécutions. Changements additifs au sein d'une version majeure ; une rupture devient `/api/v2` avec en-têtes de dépréciation. Limitation de débit en ligne. Le schéma OpenAPI génère le client TypeScript.

**Modèle asynchrone.** Toute opération longue renvoie `202 Accepted` et un en-tête `Location: /executions/{id}` ; la progression arrive par SSE (`/executions/{id}/events`) ; l'annulation est `POST /executions/{id}/cancel`. Le client n'attend jamais une requête HTTP longue.

**Formulaires générés.** `GET /modules/{id}` renvoie le manifeste et le JSON Schema des paramètres : l'interface construit le formulaire, valide, affiche les diagnostics de `check` et l'estimation de ressources sans code propre au module. Ajouter un module ne demande aucune modification de l'interface.

**Imports volumineux.** Le téléversement est un **flux binaire** : le serveur écrit et calcule le SHA-256 à la volée, à mémoire constante. La reprise après coupure (protocole de type tus) arrive avec la mise en ligne (phase 12). En local, la coque desktop peut transmettre un chemin choisi par une boîte de dialogue native ; le fichier est alors copié et vérifié dans le magasin d'objets, jamais lu en place.

| Famille | Points d'accès principaux (phase) |
| --- | --- |
| Session | POST /auth/login, POST /auth/logout, GET /me (1) |
| Espaces | GET et POST /workspaces ; GET, PATCH et DELETE /workspaces/{ws} (1) |
| Fichiers et imports | POST /workspaces/{ws}/uploads ; POST /workspaces/{ws}/imports, puis .../preview et .../confirm (2) |
| Jeux de données | GET /workspaces/{ws}/datasets ; GET /datasets/{id}/versions ; GET et PATCH /versions/{v}/schema (le PATCH crée une version) ; GET /versions/{v}/rows?cursor= ; GET /versions/{v}/profile (2 et 3) |
| Modules et exécutions | GET /modules et /modules/{id} ; POST /workspaces/{ws}/executions ; GET /executions/{id} et /executions/{id}/events ; POST /executions/{id}/cancel (3) |
| Artefacts et exports | GET /artifacts/{id}/content ; POST /workspaces/{ws}/exports (3) |
| Provenance | GET /workspaces/{ws}/lineage/{kind}/{id} (3) |
| Ensuite | /pipelines (5) ; /models et /predictions (6) ; /streams et /connectors (10) ; /reports et /automations (11) ; /admin (12) |

## 10. Temps réel et connecteurs (ADR-014)

Décision **différée à la phase 10**. Ce qui suit fixe la direction, pour que les choix précédents (Parquet en ajout seul, versions-instantanés, table `execution`) ne la bloquent pas.

- **Collecteurs.** Processus dédiés et supervisés, un par source : client MQTT asynchrone, récepteur HTTP avec clé d'API par source, client WebSocket. Le courtier MQTT (Mosquitto ou EMQX) est un service externe, jamais embarqué dans le cœur.
- **Observation normalisée.** Source, horodatage d'acquisition (nullable), horodatage de réception, charge utile, clé de dédoublonnage, numéro de séquence éventuel.
- **Écriture en micro-lots** (par taille ou par durée) vers des partitions Parquet en ajout seul, plus une table d'état par source (dernière réception, trous, reconnexions) : c'est l'« historique des interruptions » du cahier (§4.12). Une absence de message est enregistrée comme **intervalle sans réception**, jamais comme valeur manquante.
- **Retards, désordre, doublons.** Acceptés jusqu'à un délai de tolérance configurable et rangés par horodatage d'acquisition quand il existe ; doublons écartés selon une politique documentée, et comptés.
- **Fenêtres et alertes.** Exécutions planifiées sur micro-lots (filigrane), sans moteur de streaming : l'échelle visée (des sources instrumentales, pas des millions d'appareils) ne le justifie pas. Pression arrière : files bornées, politique de rejet journalisée.
- **Connecteurs (REST, SQL, NoSQL).** Interface `Connector` (`test`, `list_resources`, `fetch(range)` renvoyant un flux Arrow), secrets par référence (`secret://`), liste d'autorisation de destinations, chaque transfert inscrit dans `transfer_log`. Collecte planifiée ou à la demande, avec reprise.
- **Connectivité intermittente.** Le collecteur garde une file tampon locale (stocker puis transmettre) : une coupure réseau ne doit pas faire perdre de mesures.

## 11. Sécurité : mise en œuvre technique

Traduction des exigences du document 04 (§9) et des règles métier (§16) en mesures vérifiables.

| Menace | Mesure |
| --- | --- |
| Page web malveillante contre le serveur local (CSRF, DNS rebinding) | écoute sur 127.0.0.1 seulement, jeton de lancement, validation des en-têtes Host et Origin, pas de CORS, cookies SameSite |
| Fichier piégé (bombe de décompression XLSX, XML hostile, HDF5 ou NetCDF malformé) | analyse dans un sous-processus limité en mémoire et en temps, defusedxml, plafonds de taille et de taux de compression, contrôle des signatures de fichier |
| Injection SQL, traversée de chemin | aucun SQL libre venant du client ; constructeur structuré ; identifiants résolus par identifiant de colonne ; chemins reconstruits à partir d'empreintes, jamais de noms fournis par l'utilisateur |
| Formules utilisateur | évaluateur d'expressions à liste blanche, jamais eval ni exec ; unités vérifiées |
| Désérialisation (modèles ML) | skops ou joblib signé (HMAC propre à l'installation) ; refus de tout objet non signé |
| XSS | échappement par défaut de React, aucun HTML issu des données injecté tel quel, CSP stricte, DOMPurify si un aperçu HTML est indispensable |
| Extensions malveillantes | niveaux de confiance, sous-processus sans réseau, permissions déclarées, inactives par défaut (§4.10) |
| Vol ou devinette de comptes (en ligne) | argon2id, limitation par compte et par adresse, sessions serveur révocables, réponses uniformes, TOTP ensuite |
| Fuite entre espaces | clés composées, dépôts exigeant workspace\_id, tests d'isolation, RLS PostgreSQL |
| Secrets | trousseau du système en local, secrets de conteneur en ligne, références secret:// en base, journaux filtrés à la source |
| Chaîne d'approvisionnement | uv.lock avec empreintes, pip-audit, inventaire SBOM (CycloneDX), revue des licences, mises à jour planifiées |
| Sortie réseau non voulue | refus par défaut ; connecteurs explicites ; DuckDB sans installation automatique d'extensions ; télémétrie sur consentement ; test automatisé (pytest-socket) qui échoue si une connexion sortante non déclarée est tentée |

## 12. Déploiement et exploitation

**Local.** Dossier de données via platformdirs (`%APPDATA%/SensorIQ` sous Windows, `~/.local/share/sensoriq` sous Linux), configurable. Priorité de configuration : valeurs par défaut, puis fichier, puis variables d'environnement, puis ligne de commande. Instance unique par verrou, port libre choisi automatiquement, arrêt propre (les exécutions en cours reçoivent l'annulation coopérative).

**Migrations au démarrage.** Une base plus ancienne déclenche une **sauvegarde automatique** (copie cohérente de la base + manifeste), puis la migration Alembic, puis un contrôle d'intégrité ; en cas d'échec, la sauvegarde est restaurée. Les fichiers Parquet n'étant jamais modifiés, une migration ne touche que les métadonnées et les manifestes (`format_version`). Aucun changement de schéma ne détruit de donnée sans sauvegarde préalable (règles métier §17).

**En ligne.** Docker Compose : Caddy (TLS automatique), api, worker(s), scheduler, PostgreSQL, volumes séparés pour la base, les objets et les sauvegardes. L'hébergement **serverless est inadapté** (tâches longues, disque, workers) : un VPS ou un hébergeur de conteneurs suffit. Le fournisseur reste une décision ouverte (§17).

**Sauvegarde.** Indépendante du stockage actif. Base : API de sauvegarde de SQLite ou `pg_dump`. Objets : synchronisation incrémentale, triviale grâce à l'adressage par contenu. Un manifeste indique contenu, date, version et empreintes ; chiffrement par phrase secrète (clé dérivée par Argon2id, chiffrement authentifié). **Restauration** dans un nouveau dossier, avec contrôle de compatibilité puis vérification, avant bascule : jamais en place.

**Compatibilité descendante.** Chaque version publiée laisse un jeu de données et un export de référence dans `tests/fixtures/releases/` : la suite de tests les ouvre avec la version courante.

## 13. Observabilité et benchmarks

- **Journaux structurés** (JSON, structlog) avec un identifiant de corrélation égal à l'identifiant de requête ou d'exécution ; niveaux de gravité ; secrets filtrés à la source.
- **Mesures par exécution** (durée, mémoire maximale, processeur, octets lus et écrits) enregistrées dans `execution.resources` via psutil : les benchmarks sont des exécutions comme les autres.
- **Banc d'essai** dans `benchmarks/` : générateur de données synthétiques à graine fixe (10⁴ à 10⁷ lignes, largeurs 5, 20 et 100, types homogènes et mixtes, taux de manquants), scénarios d'import, statistiques, qualité, anomalies, imputation, ML et export, conformes à la matrice du §18 du document 07. Chaque rapport indique matériel, système, versions, taille, colonnes, types, paramètres et répétitions. Une exécution réduite tourne chaque nuit ; une dégradation de plus de 20 % (seuil initial) bloque la fusion suivante. **Aucune promesse de performance n'est publiée sans mesure reproductible.**
- **Diagnostic.** `sensoriq diag` produit un paquet (versions, configuration sans secrets, fin des journaux, résultat du contrôle d'intégrité) et l'historique des mises à jour et des migrations.

## 14. Qualité logicielle et tests

Typage : mypy en mode strict sur `sdk`, `domain` et `application` ; ruff partout.

| Niveau (document 07) | Outils | Règle d'architecture |
| --- | --- | --- |
| Unitaires | pytest, Hypothesis | domaine : 90 % de couverture ou plus ; tests de propriétés pour la détection de types et les conversions |
| Contrat de module | suite générique (§8) | obligatoire pour tout module |
| Scientifiques | pytest + valeurs de référence | références issues d'une **source indépendante** (solution analytique, autre bibliothèque, calcul tiers), tolérance (rtol, atol) écrite dans le test ; jamais une bibliothèque comparée à elle-même |
| Fuite de données (ML) | tests dédiés | partition de test contenant des valeurs sentinelles : les statistiques apprises doivent être égales à celles du seul entraînement ; séries autocorrélées : validation par blocs chronologiques avec zone tampon |
| Architecture | import-linter | contrats de dépendance du §3 |
| Intégration | pytest, SQLite et PostgreSQL | migrations de toutes les versions publiées jusqu'à la version courante |
| Sécurité | bandit, pip-audit, pytest-socket, tests d'isolation | un test échoue si une connexion sortante non déclarée est tentée |
| Portabilité | GitHub Actions | matrice Linux + Windows ; rapide à chaque commit, lourde la nuit |
| Bout en bout, accessibilité | Playwright, axe-core | parcours principal : import, statistiques, graphique |

## 15. Méthode de travail à temps partiel

**Principe : une séance = une tranche verticale terminée.** Chaque séance de 2 à 3 heures livre un incrément **fusionnable** (code, tests, note), jamais un chantier ouvert. Les tranches sont verticales (de l'API à l'écran, tests compris) plutôt que par couche, pour que le produit soit utilisable à chaque jalon.

**Rituel de séance (10 minutes de reprise au plus).**

1. Lire `docs/HANDOFF.md` : état, prochaine tâche, pièges.
2. Lancer `just check` (format, types, tests rapides) : la base doit être verte avant de commencer.
3. Traiter **une** tâche de `docs/tasks/`.
4. Mettre à jour tests, documentation et, si une décision a été prise, l'ADR correspondant.
5. Réécrire HANDOFF (cinq lignes) et committer.

```
## État au {date}
- Fait : ...
- En cours : ...
- Prochaine tâche : T-0xx
- Pièges et décisions récentes : ...
- Commandes utiles : just check · just test · just bench
```

**Format d'une tâche** (celui du §18 du plan 06) : titre · fichiers concernés · comportement attendu · tests · critères d'acceptation. Les idées hors sujet vont dans `docs/PARKING.md`, pas dans le code ; toute modification de périmètre passe par le registre des décisions. **Format d'un ADR** (`docs/adr/NNN-titre.md`) : contexte · décision · alternatives · conséquences · statut · validation (spike, mesures, date).

**Définition de terminé.** *Tâche* : code typé, tests unitaires et d'intégration verts, erreurs traitées. *Fonctionnalité* : en plus, résultats validés sur références indépendantes, provenance enregistrée, comportement sur gros volumes noté, documentation en français (anglais avant la bêta). *Jalon Gn* : critères du §19 du document 07.

**Règles anti-dispersion.** Une seule tâche en cours ; spikes plafonnés à 2 séances et toujours conclus par un ADR, même négatif ; pas de refactorisation large sans ADR ; branche principale toujours verte ; chaque module a son README de contrat.

**AGENTS.md (si un agent de code est utilisé).** Commandes (`just check`, `just test`) ; règles d'architecture du §3 ; interdits (SQL libre venant du client, modification d'une entrée, `eval`, pickle non vérifié, DOI ou citation inventés : règles métier §14) ; format de tâche ; consigne de s'arrêter et de demander quand un critère d'acceptation est ambigu. Un agent accélère l'écriture du code ; il ne remplace ni la validation scientifique ni la revue des décisions d'architecture.

**Premières tâches (phase 0).**

| Tâche | Contenu | Séances |
| --- | --- | --- |
| T-001 | Squelette du dépôt : uv, ruff, mypy, pytest, pre-commit, justfile, AGENTS.md ; intégration continue Linux + Windows | 1 à 2 |
| T-002 | Configuration centralisée, journaux structurés, dossiers de données (platformdirs), commande `sensoriq serve` | 1 |
| T-003 | Port MetadataStore, SQLAlchemy + Alembic, migration 0001 (utilisateur, espace, audit), tests SQLite et PostgreSQL | 2 |
| T-004 | API minimale : /health, /workspaces, erreurs RFC 9457, OpenAPI, tests | 1 à 2 |
| T-005 | Sécurité locale : jeton de lancement, contrôle Host et Origin, en-têtes, tests d'attaque de base | 1 |
| T-006 | Squelette de la SPA : Vite, React, TypeScript, i18n FR/EN, thème, liste d'espaces, client OpenAPI généré | 2 |
| T-007 | Spike S1 : générateur de données synthétiques, Parquet + DuckDB, benchmark 1 M et 10 M, ADR-005 et ADR-006 | 2 |
| T-008 | Spike S2 : file d'exécutions, annulation, orphelins, limites mémoire Windows et Linux, ADR-007 | 2 |
| T-009 | Spike S3 : dix familles Vega-Lite, export SVG et PDF, latence de zoom, ADR-010 | 2 |
| T-010 | Revue G0 : statuts des ADR, valeurs du §17, décision sur ADR-009, plan des phases 1 à 3 | 1 |

## 16. Jalons et séances

Une séance = 2 à 3 heures. Les phases et jalons G0 à G13 sont ceux du plan 06, inchangés.

| Phase (jalon) | Livrable utile | Séances |
| --- | --- | --- |
| 0 (G0) | décisions, squelette, intégration continue, spikes S1 à S3 (T-001 à T-010) | 15 à 18 |
| 1 (G1) | socle : authentification locale, espaces, i18n, thèmes, paramètres ; spike S4 | 8 à 12 |
| 2 (G2) | import CSV, XLSX, JSON : aperçu, types, rôles, rejets, versions | 12 à 18 |
| 3 (G3) | statistiques, corrélations, dix familles de graphiques | 18 à 28 |
| 4 (G4) | qualité, anomalies, imputation | 12 à 18 |
| 5 (G5) | pipelines et reproductibilité | 8 à 14 |
| 6 (G6) | machine learning | 14 à 22 |
| 7 (G7) | séries temporelles, prévision, multivarié, signal | 30 à 45 |
| 8 (G8) | métrologie, expériences, images, géospatial, multidimensionnel | 35 à 55 |
| 9 (G9) | domaines scientifiques spécialisés | 12 à 20 |
| 10 (G10) | temps réel, connecteurs, API | 14 à 22 |
| 11 (G11) | rapports, automatisation, collaboration, extensions | 25 à 40 |
| 12 (G12) | mise en ligne et durcissement | 20 à 30 |
| 13 (G13) | qualification et publication | 20 à 30 |

**Ensemble : 240 à 370 séances.** À 3 séances par semaine, environ 1,5 à 2,5 ans ; à 2 séances par semaine, multiplier par 1,5.

**Première version utile** (import, statistiques et quatre graphiques essentiels : phases 0 à 2 et début de la phase 3) : **45 à 60 séances**, soit 15 à 20 semaines à 3 séances par semaine. C'est le premier moment où l'outil sert sur de vraies données : l'utiliser alors sur ses propres jeux de données d'instruments, sans attendre la fin.

**Fiabilité de ces chiffres.** Fourchettes larges, établies à partir de la lecture du périmètre et de l'effort habituel pour des modules testés et validés ; à **recalibrer après la phase 1** avec la vitesse réellement mesurée. L'ordre de grandeur est plus fiable que le détail. Les phases 7 et 8 portent le plus d'incertitude (beaucoup de méthodes, chacune à valider) : le plan 06 prévoit déjà de livrer la phase 7 par sous-modules indépendants, et l'ordre des phases 6 à 9 peut être permuté selon l'usage réel. Les phases 0 à 5 forment le socle commun.

## 17. Points ouverts du cahier des charges (§9) : valeurs proposées

| Point ouvert | Valeur proposée | À valider par |
| --- | --- | --- |
| Profils matériels de référence | A « minimal » : 4 cœurs, 8 Go de RAM, SSD ; B « confort » : 8 cœurs, 16 Go, SSD | S1 |
| Nombre maximal de colonnes | testé jusqu'à 500 ; limite configurable à 1 000 | S1 |
| Limites de mémoire | 60 % de la mémoire disponible par exécution ; deux exécutions lourdes simultanées au plus | S2 |
| Structure JSON acceptée | tableau d'objets, NDJSON, objet de colonnes, objets imbriqués aplatis sur un niveau (§6.3) | phase 2 |
| Rétention par défaut | sources et résultats conservés ; corbeille de 30 jours avant purge ; journaux d'exécution 180 jours ; journal d'audit 1 an | propriétaire |
| Récupération de compte | local : sans objet (propriétaire unique) ; en ligne : lien par courriel + codes de secours, réinitialisation par un administrateur | phase 12 |
| Hébergement en ligne | VPS ou hébergeur de conteneurs (Docker Compose), région choisie selon la latence des utilisateurs ; pas de serverless | propriétaire |
| Licence | à décider avant la première distribution publique ; le cœur permissif (ADR-018) laisse tous les choix ouverts | propriétaire |
| Identité éditoriale | nom, logo, mentions d'indépendance (§1 du cahier : aucune affiliation sous-entendue) | propriétaire |
| Critères chiffrés de performance | objectifs de travail initiaux : import CSV de 10 M lignes × 10 colonnes numériques en moins de 3 minutes (profil B) ; mémoire maximale d'import de 1,5 Go ou moins, quelle que soit la taille du fichier ; `describe` sur 10 M × 10 en moins de 30 secondes ; zoom d'un graphique temporel p95 sous 500 ms ; import de 1 M lignes en moins de 20 secondes | S1, S3 |

Ces critères sont des **objectifs à resserrer après S1**, pas des promesses : le document 07 (§18) interdit toute promesse de performance sans mesure reproductible.

## 18. Risques d'architecture

| Risque | Parade | Signal d'alerte |
| --- | --- | --- |
| Vitesse insuffisante (temps partiel, projets concurrents) | tranches verticales, phases 0 à 3 d'abord, ordre des phases 6 à 9 modifiable | trois séances de suite sans avancée vers le jalon |
| Charge du front-end | six écrans, formulaires générés, API d'abord, plan B NiceGUI | plus de 40 % des séances passées sur l'interface |
| Échec de paquetage (extensions natives) | S4 dès la phase 1, packs optionnels, plan B Briefcase ou conda-constructor | le bundle de test ne démarre pas sous Windows |
| Confinement des extensions sous Windows | niveaux de confiance, V1 sans extensions tierces sous Windows | S5 non concluant |
| Divergence SQLite et PostgreSQL | même schéma, CI sur les deux, aucune fonction propre à un moteur | migration réussie sur un seul moteur |
| Dépassement mémoire (tables larges, algorithmes quadratiques) | classes d'échelle, estimation avant lancement, plafonds, budget par exécution | exécution tuée par le système |
| Résultat scientifique faux mais plausible | références indépendantes, revue méthodologique, tests de fuite, limites affichées | test de référence écrit après coup, à partir du résultat obtenu |
| Évolution des formats et migrations | `format_version`, fixtures par version publiée, sauvegarde avant migration | fixture d'une ancienne version illisible |
| Licences GPL ou AGPL | pip-licenses en CI, liste d'autorisation, isolation en processus externe | dépendance transitive copyleft détectée |
| Serveur local attaqué depuis le navigateur | jeton, Host et Origin, 127.0.0.1, tests de sécurité | requête sans jeton acceptée |
| Dérive de périmètre | registre des décisions, PARKING.md, jalons | tâche sans critère d'acceptation |
| Changements d'API des dépendances | uv.lock, mises à jour planifiées, tests de référence | échec de CI après une mise à jour |

**Prochaine décision à prendre : ADR-009** (interface React/TypeScript, ou 100 % Python pour la première version). Elle conditionne T-006 et la charge de travail des phases 1 à 3.
