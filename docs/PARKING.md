# Parking : idées hors périmètre immédiat

Toute idée qui n'est pas la tâche en cours arrive ici, pas dans le code. Réexamen à chaque revue de jalon (G0 à G13).

- Version dérivée « par ajout de colonnes » sans réécriture (jointure positionnelle) : permise par le format du manifeste, hors V1 (architecture v2.0, §6.4).
- Mises à jour automatiques des dépendances (Dependabot ou Renovate) : à examiner après le premier cycle de CI.
- Signature de code Windows : coût à budgéter avant la bêta (ADR-012).
- Packs optionnels (géospatial, images, multidimensionnel) pour limiter la taille de l'installateur (ADR-012).
- Contrat d'import « domaine et application indépendants des frameworks » : à ajouter avec T-002, T-003 et T-004 (ADR-001, action 2).
