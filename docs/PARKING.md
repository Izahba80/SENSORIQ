# Parking : idées hors périmètre immédiat

Les idées non prévues dans la tâche en cours sont enregistrées ici. Elles sont réexaminées à chaque revue de jalon (G0 à G13). Les éléments déjà réalisés ou devenus obsolètes doivent être retirés plutôt que laissés comme actions futures.

- Version dérivée « par ajout de colonnes » sans réécriture (jointure positionnelle) : permise par le format du manifeste, hors V1 (architecture v2.0, §6.4).
- Mises à jour automatiques des dépendances (Dependabot ou Renovate) : à examiner pendant la stabilisation de la CI.
- Signature de code Windows : coût à budgéter avant la bêta (ADR-012).
- Packs optionnels (géospatial, images, multidimensionnel) pour limiter la taille de l'installateur (ADR-012).
- Contrat d'import indépendant des frameworks : ne plus le traiter comme une action T-002/T-003/T-004 en attente. Vérifier son état réel lors de la conception du pipeline d'import et le rattacher à une tâche future si nécessaire.
