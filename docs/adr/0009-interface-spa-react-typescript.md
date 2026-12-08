# ADR-009 : Interface SPA React + TypeScript

**Statut :** Acceptée
**Date :** 2026-12-07
**Décideur :** propriétaire du projet ; validation : propriétaire et implémentation T-006

## Contexte

SensorIQ doit proposer une interface locale et en ligne, utilisable hors ligne, traduite en
français et en anglais, et synchronisée avec l'API FastAPI. Le client TypeScript doit rester
cohérent avec le schéma OpenAPI ; le lancement local doit échanger son jeton sans l'envoyer dans
une requête GET.

## Décision

L'interface est une SPA React + TypeScript, construite avec Vite et servie par FastAPI sous forme
de fichiers statiques. Le client API est généré depuis OpenAPI. Le choix React + TypeScript + Vite
a été confirmé par le propriétaire avant T-006.

## Options envisagées

| Option | Avantages | Inconvénients |
|---|---|---|
| React + TypeScript + Vite | Écosystème mûr, client OpenAPI typé, mêmes écrans en local et en ligne | Chaîne front-end séparée à maintenir |
| NiceGUI ou autre interface 100 % Python | Prototype rapide, une seule chaîne de langage | Moins adapté aux écrans riches et à une interface remplaçable côté API |

## Analyse des compromis

La SPA sépare clairement le client de l'API et permet une construction locale sans CDN à
l'exécution. La chaîne Node n'est nécessaire qu'au développement et à la compilation. Vite 7.3.7
est retenu pour respecter la politique de licences et éviter les vulnérabilités corrigées après
les premières versions 7.x ; Vite 8 introduisait une dépendance MPL-2.0.

## Conséquences

- Le shell, les ressources et le client OpenAPI compilés sont livrés avec le paquet Python.
- Les dépendances JavaScript sont verrouillées dans `web/package-lock.json` et leur audit est
  intégré aux validations de la tâche.
- Toute dépendance de construction ou d'exécution doit respecter la politique de licences du
  projet ; l'interface conserve une solution de repli textuelle en cas d'erreur API.
- La décision sera réévaluée si la chaîne SPA bloque les écrans prévus jusqu'à la phase 3.

## Validation

Le propriétaire a confirmé le choix React + TypeScript + Vite. T-006 a validé localement la
génération OpenAPI, le typage, le lint, la construction, l'échange du cookie, le service statique
et l'inclusion du bundle dans la roue. `npm audit` ne signale aucune vulnérabilité. La CI distante
Windows/Linux/PostgreSQL doit encore confirmer cette validation.

## Actions

1. [x] Implémenter le squelette SPA, son client OpenAPI et le bootstrap local dans T-006.
2. [x] Verrouiller et contrôler les licences et vulnérabilités des dépendances front-end.
3. [ ] Confirmer les jobs CI Windows, Linux et PostgreSQL après publication.
