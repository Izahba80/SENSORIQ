# Parking : idées hors périmètre immédiat

Toute idée qui n'est pas la tâche en cours arrive ici, pas dans le code. Réexamen à chaque revue de jalon (G0 à G13).

- Version dérivée « par ajout de colonnes » sans réécriture (jointure positionnelle) : permise par le format du manifeste, hors V1 (architecture v2.0, §6.4).
- Mises à jour automatiques des dépendances (Dependabot ou Renovate) : à examiner après le premier cycle de CI.
- Signature de code Windows : coût à budgéter avant la bêta (ADR-012).
- Packs optionnels (géospatial, images, multidimensionnel) pour limiter la taille de l'installateur (ADR-012).
- Contrat d'import « domaine et application indépendants des frameworks » : à ajouter avec T-002, T-003 et T-004 (ADR-001, action 2).

- Périmètre climatique et environnemental : cinq familles de données (stations météo/hydro, satellites, réanalyse, modèles climatiques, agriculture/environnement) et modules transversaux de traitement, contrôle qualité, analyse Big Data, IA et système expert. Fiche : [docs/roadmap/CLIMATE_ENVIRONMENT_SCOPE.md](roadmap/CLIMATE_ENVIRONMENT_SCOPE.md). À détailler lors de la revue G0/T-010 ; ne pas interrompre la tâche en cours.
