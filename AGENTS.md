# AGENTS.md : consignes pour tout assistant de code

Valable pour Claude Code, ChatGPT/Codex et tout autre assistant. SensorIQ Next est une plateforme d'analyse de données scientifiques et instrumentales (local et en ligne). Cibles : Windows et Linux, hors ligne par défaut, tables jusqu'à 10 millions de lignes.

## 1. Lire d'abord

1. `docs/HANDOFF.md` : état courant, prochaine tâche, pièges.
2. La fiche de la tâche en cours dans `docs/tasks/`.
3. `docs/adr/README.md` : décisions et statuts ; les ADR acceptés font foi.
4. `docs/architecture/` (architecture technique v2.0), puis `docs/specs/` (cadrage v1.0).

En cas de contradiction : **ADR accepté > architecture v2.0 > specs v1.0**. Si un critère d'acceptation est ambigu, **s'arrêter et poser la question** plutôt que deviner.

## 2. Commandes

```bash
uv sync --locked  # respecte exactement uv.lock sans le modifier
just check     # format, analyse, types, architecture, tests : AVANT et APRÈS chaque tâche
just fmt       # formate le code
just test      # tests seuls
```

Sans `just` : `uv run ruff format --check`, `uv run ruff check`, `uv run mypy`, `uv run lint-imports`, `uv run pytest`. Pour l'interface, depuis `web/` : `npm ci`, `npm run lint`, `npm run build`, `npm audit`.

## 3. Architecture (vérifiée par `just arch`, ADR-001)

Sous-paquets de `src/sensoriq/` et ce que chacun peut importer :

- `sdk` : aucun autre sous-paquet ; porte le vocabulaire et les protocoles partagés.
- `domain` : `sdk` seulement ; Python pur, aucune entrée/sortie.
- `application` : `domain`, `sdk` ; cas d'usage ; **définit les ports** que les adaptateurs implémentent.
- `adapters` : implémentent les ports ; jamais `api`.
- `api` : `application` ; jamais `adapters` ni `modules`.
- `modules` : `sdk` et bibliothèques numériques seulement.
- `cli` : racine de composition ; seul à tout câbler.

Un nouveau concept partagé par deux sous-paquets va dans le niveau inférieur commun (en général `sdk`). Ne jamais contourner un contrat d'import : changer le contrat exige un ADR.

## 4. Règles impératives

- **Jamais de SQL libre venant d'un client.** Requêtes construites par un constructeur structuré ; identifiants résolus par identifiant de colonne ; valeurs en paramètres.
- **Une entrée n'est jamais modifiée** (fichier source, version de jeu de données). Les sorties s'écrivent dans un dossier temporaire puis sont promues atomiquement.
- **Rien de silencieux** : ni conversion de type, ni échantillonnage, ni imputation. Tout est un paramètre visible et journalisé, et reste dans la provenance.
- **Jamais** `eval`, `exec` ni `pickle` non vérifié ; les formules utilisateur passent par un évaluateur à liste blanche.
- **Aucun accès réseau sortant non déclaré**, aucun CDN à l'exécution.
- Erreurs applicatives = **code stable + paramètres** ; la traduction se fait côté client. Chaînes d'interface via i18n (FR et EN).
- Journaux structurés, **sans secret ni contenu scientifique**.
- Dépendances à licence permissive (MIT, BSD, Apache-2.0, PostgreSQL). GPL et AGPL sont exclues du cœur. Toute nouvelle dépendance est justifiée dans la tâche ou l'ADR.
- **Ne jamais inventer** une référence bibliographique, un DOI ou une valeur de référence (règles métier, §14).
- Ne pas modifier `docs/specs/` sans ADR.

## 5. Code

Python 3.12, typage strict, ruff (100 colonnes). Identifiants de code en anglais ; docstrings, commentaires et documentation en français. Fichiers courts (repère : moins de 400 lignes).

## 6. Tests

- Un dossier par type : `tests/unit`, `integration`, `scientific`, `performance`, `security`, `e2e` (marqueurs pytest correspondants).
- **Test scientifique** : la valeur attendue vient d'une **source indépendante du code testé** (solution analytique, autre bibliothèque, calcul tiers) ; tolérance (rtol, atol) écrite et justifiée dans le test. Jamais une bibliothèque comparée à elle-même, jamais une valeur recopiée depuis la sortie du code.
- Fuite de données en ML : tests dédiés (statistiques apprises sur l'entraînement seul ; validation chronologique avec zone tampon pour les séries).
- Chaque module scientifique passe la suite de contrat commune (architecture v2.0, §8).
- Aucun test ne dépend du réseau, de l'heure courante ni de l'ordre d'exécution.

## 7. Définition de terminé

- **Tâche** : code typé, tests unitaires et d'intégration verts, erreurs traitées, `just check` vert.
- **Fonctionnalité** : en plus, résultats validés sur références indépendantes, provenance enregistrée, comportement sur gros volumes noté, documentation en français.
- **Jalon Gn** : critères de sortie du document `docs/specs/07_STRATEGIE_DE_TEST.md` (§19).

## 8. Fin de séance

1. `just check` vert.
2. ADR créé ou mis à jour si une décision a été prise (et ligne du registre `docs/adr/README.md`).
3. `docs/HANDOFF.md` réécrit (état, prochaine tâche, pièges).
4. Commit : `T-00x : résumé court` (une tâche par commit ou par série de commits).
5. Les idées hors tâche vont dans `docs/PARKING.md`, pas dans le code.
