# Note de passation

À lire au début de chaque séance, à réécrire à la fin.

## État

- **Fait** : T-001 à T-007 implémentées ; ADR-004, ADR-005, ADR-006 et ADR-009 acceptées.
- **Validé localement sous Windows** : `uv sync --locked`, format Ruff, Ruff, mypy strict,
  import-linter ; 43 tests réussis et 1 test PostgreSQL ignoré faute d'URL locale. Le smoke test
  de la CLI S1 a également produit et validé son rapport JSON. Interface : `npm ci`, lint, build et
  `npm audit` réussis ; roue Python vérifiée avec le bundle inclus.
- **Validé en CI** : T-006, run 13, et T-007, run 14, verts sur Windows, Ubuntu et PostgreSQL.
- **Publication** : T-007 est sur `main`, commit `831f44e`.
- **Correction Vite — terminée et fusionnée** : PR #13, branche `fix/main-vite-7.3.8`, mise à jour
  de Vite `7.3.7` vers `7.3.8` dans `web/package.json` et `web/package-lock.json`.
  CI run `51145007326` réussie sur Ubuntu, Windows et PostgreSQL. Fusionnée dans `main`
  le 22 décembre 2026, méthode merge, commit `aa8cb656de514a53840af409def3ee1173b134bf`.
  PR : https://github.com/Izahba80/SENSORIQ/pull/13.
- **Stabilisation PR #2 + PR #3** : réconciliation effectuée sur la branche isolée
  `integration/pr2-pr3-stabilization` (PR #14). La configuration Compose de PR #2 et les
  contrôles/tests de PR #3 sont réunis depuis `main`. Les findings A3-112, A3-101, TEST-01,
  A3-119/120/121/122/125/126/127, A3-83, A3-133, A3-134, A3-135, A3-136 et DOC-11 sont corrigés et consignés.
  HEAD code post-correction A3-136 : `80867f8d8efc524593a3b9a2f6deffb2abcce189` ;
  validation documentaire correspondante : `c76190b4e83df358b2feca70b5c039f4c894ea1c`,
  CI run `51256148361`, succès **5/5** (120 tests Python pass / 4 skip sur Windows et Ubuntu,
  couverture 97,91 %, 14 E2E Chromium, 14 E2E Firefox, PostgreSQL 38 pass / 1 skip / 3 deselected).
  Après cette validation, quatre commits documentaires ont porté la branche au HEAD
  `1a0c01c703b396c31a445dbfe42a87a536e6f18b` ; la CI de ce HEAD exact, run `51256648227`,
  est également **completed / success, 5/5** (Windows, Ubuntu, PostgreSQL Compose, Chromium, Firefox).
  Le lot DOC-11 ci-dessous corrige le résumé de passation ; il ne modifie aucun code applicatif.
  CI de validation DOC-11 : run `51258395803`, completed / success, **5/5 jobs** sur le SHA `b890de11ed4eec04880f4f920e05dff495d6fd46` ; détails dans `docs/QUALITY_REVIEW.md`, section 29. Le présent commit met à jour le registre à partir de cette preuve et reste documentaire uniquement.
  SEC-01 est couvert automatiquement sur les deux moteurs ; l'essai manuel avec lecteur d'écran
  et l'inspection sur appareils/navigateurs réellement utilisés restent à consigner.
  PR #14 reste en brouillon/non fusionnée.
- **T-008** : audit transversal terminé en lecture seule ; corrections à engager par lots contrôlés
  après la réconciliation PR #2/#3. PR #12 reste un spike d'architecture non accepté pour la
  production. Les limites d'intégration systemd dans `Supervisor.spawn()`, l'identité durable du
  superviseur et les gates runtime C9/C10 restent ouvertes. Ne pas présenter la CI simulée comme
  une validation systemd de production.
- **Décisions/pièges** : React + TypeScript + Vite confirmé par le propriétaire. Vite `7.3.8`
  est désormais la version corrigée et validée par `npm audit` dans la CI de PR #13.
  Parquet + DuckDB sont retenus pour les tables ; les temps S1 sont propres au poste mesuré et ne
  sont pas des garanties. Le bundle compilé est dans `src/sensoriq/_web/` (ignoré par Git,
  inclus dans la roue). Dans PowerShell, utiliser `npm.cmd`. Aucun serveur utilisateur n'a été
  arrêté.
- **Commandes** : `uv sync --locked` · `uv run ruff format --check` · `uv run ruff check`
  · `uv run mypy` · `uv run lint-imports` · `uv run pytest` · `cd web; npm ci; npm run lint;
  npm run build; npm audit`.

## Réconciliation PR #2 + PR #3 — branche d'intégration

- Branche de travail isolée : `integration/pr2-pr3-stabilization`, créée depuis `main`
  au SHA `339f0598287432ad65ba05babea389a684a764b3`. Aucun merge dans `main`.
- Base fonctionnelle PR #3 : `873f77782534c23a0c99a276445578c8ba6270b4`.
  Base PostgreSQL PR #2 : `ea63382d1db1b91c4a6b3b84a9c721bb3d5fd083`.
- Réconciliation prévue dans l'arbre : contrôles unitaires web, E2E Chromium, uv audit,
  build et smoke test de la roue, couverture et cycle de migration PostgreSQL de PR #3;
  validation `docker compose ... config --quiet` et fichiers `deploy/` de PR #2.
- Vite `7.3.8` de `main` est conservé dans `web/package.json` et le lockfile,
  avec les scripts Playwright de PR #3.
- Cette branche est une proposition d'intégration. Les résultats CI et la revue du diff
  restent requis avant toute décision de fusion.

## Validation CI de la réconciliation — PR #14

- PR #14 : https://github.com/Izahba80/SENSORIQ/pull/14 — brouillon, branche
  `integration/pr2-pr3-stabilization` vers `main`. Aucune fusion effectuée.
- SHA testé : `18594daad8e4bd086484b09118ba74f8786cd21d`.
- Run GitHub Actions `51148955831` : **completed / success**, 22 décembre 2026.
  Détail : https://github.com/Izahba80/SENSORIQ/actions/runs/51148955831.
- Résultats des quatre jobs : `check (windows-latest)` réussi ;
  `check (ubuntu-latest)` réussi ; `Browser E2E (Chromium)` réussi ;
  `PostgreSQL integration` réussi.
- Étapes vérifiées notamment : validation Compose sur Ubuntu, audits de dépendances,
  analyse et tests web, build frontend, construction/installation et smoke test de la roue,
  formatage, analyse statique, typage, contrats d'architecture, tests et couverture Python,
  E2E navigateur multi-onglets, tests d'intégration et cycle de migration PostgreSQL.
- **Conclusion** : la CI de la réconciliation PR #2 + PR #3 est verte sur ce SHA.
  Cela valide les jobs automatisés exécutés par ce workflow, mais ne remplace ni la revue
  finale du diff ni les validations runtime systemd de T-008.
- **Réécriture contrôlée de l'historique** : l'ancien head multi-parent a été remplacé par
  un commit à parent unique depuis `main`. Ancien head : `3c0e8364e659902f732e7fbaa5d4e930ae9c173b`.
  Nouveau commit : `692ce38326772c6f39bc0f4e39f71fdc73f2f12c`, parent unique
  `339f0598287432ad65ba05babea389a684a764b3`. L'arbre de fichiers est inchangé ; le diff
  reste de 61 fichiers et la branche est en avance d'un commit sur `main`.
- **Validation CI finale après réécriture** : SHA `692ce38326772c6f39bc0f4e39f71fdc73f2f12c`.
  Run `51150953380` : **completed / success**, avec les quatre jobs réussis
  (Windows, Ubuntu, Browser E2E Chromium, PostgreSQL integration).
  Détail : https://github.com/Izahba80/SENSORIQ/actions/runs/51150953380.
- **Statut** : CI validée ; PR #14 toujours en brouillon/non fusionnée ; `main` inchangée.
  La revue finale doit encore confirmer les corrections documentaires et traiter les findings
  ouverts avant toute décision de fusion. Ne pas fusionner sans autorisation explicite du propriétaire.


## Corrections PR #14 — A3-112, A3-101 et TEST-01

- Baseline auditée avant correction : `8d143a0a9252c96c2bb031ac338d1068f3ad63b3`.
- HEAD post-correction : `bcd6e5fe14b312895f057db8cb3dd8d7b95c9686`.
- Commits : `69fa10392b6bd22ad09ae5e55db1a1866b2f83f5` (état utilisateur, pagination et seuil de couverture) ; `bcd6e5fe14b312895f057db8cb3dd8d7b95c9686` (révocation immédiate des sessions inactives).
- A3-112 : seul un utilisateur persistant à l'état `active` peut continuer à utiliser sa session. Les états `disabled` et `locked` provoquent 403 et révocation.
- A3-101 : la liste est limitée à 50 éléments par défaut ; le maximum explicite reste 100.
- TEST-01 : seuil pytest-cov `--cov-fail-under=95`.
- CI run `51155507440` : **4/4 jobs réussis** (Windows, Ubuntu, Browser E2E Chromium, PostgreSQL). Windows et Ubuntu : 118 tests réussis, 4 ignorés, couverture 97,98 %.
- Détail : `docs/QUALITY_REVIEW.md`, section 20. PR #14 reste ouverte, brouillon et non fusionnée ; `main` n'a pas été modifiée.
- Lien : https://github.com/Izahba80/SENSORIQ/actions/runs/51155507440.


## Lot Web / session / OpenAPI — 22 décembre 2026

- Baseline avant lot : `e986c3207cff0f11cd1a3189880ff1347ba745ec`.
- HEAD code validé : `878835638efca0f8269796ad254d41600f300e2e`.
- Findings corrigés : A3-119, A3-120, A3-121, A3-122 et A3-125.
- Erreurs d'identité 401/403 désormais traduites et invalidantes côté client ; l'interface ferme la session et demande un redémarrage manuel de SensorIQ, sans boucle de reconnexion.
- Échange du jeton de lancement : statut 204 exigé.
- Build web : `api:check` régénère le schéma OpenAPI et échoue si `web/src/api/schema.d.ts` diverge du backend.
- E2E Chromium : 12 tests réussis, dont les cas `auth.identity_invalid` et `auth.identity_inactive`.
- CI run `51158645097` : **4/4 jobs réussis** ; Windows/Ubuntu 118 tests réussis, 4 ignorés, couverture 97,98 %.
- PR #14 : brouillon, fusionnable, non fusionnée. `main` inchangée.
- Findings à poursuivre : A3-126 (icônes) et A3-127 (persistance des préférences).
- Détail du registre : `docs/QUALITY_REVIEW.md`, section 21.


## Lot interface — icônes et préférences persistantes

- Baseline avant lot : `83ef58df6aaaa58b2a5c191928c3fb97df98a9b4`.
- HEAD code validé : `296052463469663b70288b5399e6e97e4c222bcc`.
- Findings corrigés : A3-126 (bibliothèque d'icônes) et A3-127 (persistance thème/langue).
- Dépendance runtime ajoutée : `lucide-react@1.77.0`, verrouillée dans `web/package-lock.json). Les icônes UI fonctionnelles utilisent Lucide ; le logo de marque reste un SVG dédié.
- Préférences enregistrées dans `localStorage` : `sensoriq.theme` et `sensoriq.language`, avec repli système/navigateur et gestion des erreurs de stockage.
- E2E Chromium : 13 tests réussis, dont le test de persistance après rechargement.
- CI run `51161254909` : **4/4 jobs réussis** ; Windows/Ubuntu 118 tests réussis, 4 ignorés, couverture 97,98 % ; npm audit 0 vulnérabilité.
- PR #14 : brouillon, fusionnable, non fusionnée ; `main` inchangée.
- Détail : `docs/QUALITY_REVIEW.md`, section 22.


## Lot backend — redaction des secrets (A3-83)

- Baseline avant correction sur la branche d'intégration : `38817cfffe7cc7037e25817649bd29c9176ed8f3`.
- SHA validé : `165c1a5bf77624febd1a7aa4a778ec86334faecb`.
- A3-83 corrigé : masquage des identifiants dans les URL de connexion, des champs `connection_string` / `database_url` et des secrets dans les messages d'exception.
- Nouveau test unitaire couvre URL PostgreSQL, champs sensibles et exception.
- CI run `51163636440` : **4/4 jobs réussis** ; 119 tests passés, 4 ignorés, couverture 97,99 %.
- A3-132 est corrigé et validé sur la branche T-008 PR #12 : SHA code `3193f568cb750d85360df0e68ec47c989fec3b93`, CI `51167313123` success 4/4. La validation stricte du schéma `resource_governor_config` A2 est restaurée dans le constructeur A3 ; sept cas de non-régression passent sur Windows et Ubuntu. Détail central : `docs/QUALITY_REVIEW.md`, section 24. PR #12 reste brouillon/non fusionnée ; les gates C1-C, C9/C10 et le raccordement réel de `Supervisor.spawn()` restent ouverts.
- PR #14 reste en brouillon et non fusionnée ; `main` inchangée.
- Détail : `docs/QUALITY_REVIEW.md`, section 23.


## Mise à jour — A3-132 sur PR #12 (22 décembre 2026)

- Finding A3-132 P2 : **corrigé et validé** sur `fix/t008-adr007-controlled-integration`.
- Baseline avant correction : `41db70b9eb4bc1d75714c24c050fba02f1a0a83c`.
- SHA code final : `3193f568cb750d85360df0e68ec47c989fec3b93`.
- Validateur SQLite de `resource_governor_config` restauré avant lecture de la configuration ; les schémas personnalisés/non canoniques échouent fermés dans la transaction.
- Tests dédiés : 7 cas effectifs, tous réussis sur Windows et Ubuntu.
- CI code run `51167313123` : **4/4 jobs réussis**. Ubuntu 363 passed / 4 skipped ; Windows 335 passed / 32 skipped ; PostgreSQL 11 passed / 1 skipped / 3 deselected ; diagnostic Linux parent-death success.
- CI docs run `51167999063` sur `c92a6ea9021520fc15a771828891d4800bee4c94` : success 4/4.
- PR #12 reste brouillon et non fusionnée. PR #14 reste brouillon et non fusionnée. `main` inchangée.
- Les gates T-008 C1-C, C9/C10 et le raccordement du backend systemd au vrai `Supervisor.spawn()` restent ouverts ; A3-132 ne vaut pas acceptation de production.


## Mise à jour T-008 — PR #12 : nettoyage systemd et codes de sortie

Le lot est réalisé sur la branche distincte `fix/t008-adr007-controlled-integration` (ne pas confondre avec PR #14) :

- Baseline : `f86da12ce899086eae54648fc0c4e79018f2f630`.
- SHA code validé : `4e8aa92dd02269bca97af94fb30af8a957fd22c3`.
- CI code : run `51176665829`, **4/4 success**.
- Windows : 54 pass/2 skip (tests généraux), 347 pass/32 skip (T-008 S2).
- Ubuntu : 54 pass/2 skip, 375 pass/4 skip.
- PostgreSQL : 11 pass/1 skip/3 deselected.
- Corrections : cleanup du timeout `systemd-run` avec découverte/arrêt/vérification cgroup bornés ; mapping `ExecMainCode` des sorties normales et signaux vers la convention Popen ; fermeture Popen/Job Object idempotente ; retry borné sur verrou SQLite transitoire pendant l'initialisation.
- Les tests dédiés des timeouts, du mapping signal/core dump, du cycle de vie idempotent et de l'initialisation SQLite concurrente passent sur Windows et Ubuntu.
- Détail : `docs/QUALITY_REVIEW.md`, section 25.
- PR #12 reste brouillon/non fusionnée. PR #14 reste brouillon/non fusionnée. `main` inchangée.
- **Gates T-008 restantes :** C1-C (pas de raccordement au vrai `Supervisor.spawn()`/identité durable et propriété de l'unité) et C9/C10 (preuve runtime de suppression de l'unité et des descendants à la mort du superviseur). La CI verte ne vaut pas acceptation production.
- CI : https://github.com/Izahba80/SENSORIQ/actions/runs/51176665829.


## PR #14 — corrections A3-133 / A3-134 (23 décembre 2026)

- Branche de correction : `integration/pr2-pr3-stabilization`, baseline auditée `2592fbf6d492a3f113838df09cad456574b5550b`, PR #14 vers `main`.
- A3-133 : un logout émis avant la première réponse authentifiée diffuse désormais une invalidation globale BroadcastChannel ; les autres onglets ferment leur état et une réponse tardive ne peut pas le rétablir.
- Tests : tests unitaires du coordinateur, BroadcastChannel natif et E2E depuis l'onglet initiateur à réponse retardée.
- A3-134 : le job d'intégration PostgreSQL CI démarre le même `deploy/compose.yaml` que l'installation locale, vérifie son healthcheck, exécute les tests et migrations, puis nettoie le volume CI.
- Documentation : ajout de commandes Bash/WSL PostgreSQL et correction du descriptif SEC-01.
- **SHA post-correction validé :** `203c6374476cb7c57446510b36a0f51aeaab1c16`; commit unique du lot `203c6374476cb7c57446510b36a0f51aeaab1c16`.
- **CI run `51250183150` :** succès **4/4** (Windows, Ubuntu, E2E Chromium, PostgreSQL Compose). Python 119 pass / 4 skip, couverture 97,99 %, E2E 13 pass ; job PostgreSQL Compose 37 pass / 1 skip / 3 deselected, migrations réussies.
- A3-133 et A3-134 sont corrigés et validés. SEC-01 conserve une vérification manuelle multi-navigateurs à effectuer.
- PR #14 reste ouverte, en brouillon et non fusionnée ; aucune fusion vers `main`. La branche T-008 PR #12 n'a pas été modifiée.


## Correction A3-135 — échéances absolues de session

- **Baseline avant correction :** `db0598305ed307823bf9917459e13dd5b6ad35b9`.
- **SHA code post-correction validé :** `15e5e899d3978780d98c3572313c6ea9d56fcac1`.
- Le serveur recalcule le statut de session après le traitement de la route et transmet des timestamps absolus en millisecondes Unix. Le coordinateur frontend garde la meilleure échéance idle connue, sans repousser une date avec une réponse reçue dans le désordre ; une première réponse arrivée après expiration ferme immédiatement la session locale.
- Tests : réponse tardive/out-of-order au niveau unitaire, horloge avancée pendant la route au niveau API, réponse bloquée neuf secondes contre huit secondes d'inactivité au niveau E2E.
- **CI run `51254329258` : succès 4/4**. Windows/Ubuntu : 120 tests pass / 4 skip et 97,91 % de couverture ; PostgreSQL : 38 pass / 1 skip / 3 deselected ; Chromium : 14 E2E pass.
- PR #14 reste ouverte en brouillon, sans fusion. `main` et PR #12/T-008 restent inchangées. SEC-01 conserve la vérification manuelle Firefox/multi-navigateurs à effectuer.


## Extension SEC-01 — Firefox en CI (23 décembre 2026)

- **Baseline avant correction :** `31a16e26cf54ccdfeb352de07e663a1fa0467ccb`.
- **SHA post-correction validé :** `c76190b4e83df358b2feca70b5c039f4c894ea1c`.
- La configuration Playwright accepte désormais `SENSORIQ_E2E_BROWSER` ; Chromium reste le moteur par défaut. Le workflow exécute la même suite dans une matrice Chromium/Firefox avec `npx playwright install --with-deps`.
- **CI run `51256148361` : succès 5/5** (Windows, Ubuntu, PostgreSQL Compose, Browser E2E Chromium et Browser E2E Firefox). Les deux moteurs exécutent **14 tests E2E réussis chacun**. Python : 120 pass / 4 skip sur Windows et Ubuntu, couverture 97,91 % ; PostgreSQL : 38 pass / 1 skip / 3 deselected.
- Fichiers : `.github/workflows/ci.yml`, `web/playwright.config.ts`, `docs/SEC-01-browser-verification.md`.
- La couverture automatisée Firefox est validée. SEC-01 reste partiellement ouvert pour les essais manuels sur appareils/navigateurs réels et lecteur d'écran. Aucune fusion vers `main`, aucun changement T-008/PR #12.
