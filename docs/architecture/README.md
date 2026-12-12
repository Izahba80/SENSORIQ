# Architecture technique détaillée (v2.0)

Document de référence : [`architecture_V2.md`](architecture_V2.md), version 2.0, exportée en Markdown dans ce dossier.

Les écarts décidés depuis sa rédaction sont consignés dans les ADR et priment sur le document :

1. Le domaine peut importer le SDK pour le vocabulaire et les protocoles partagés : [ADR-001](../adr/0001-monolithe-modulaire.md).
2. La commande `serve` a été introduite en T-004, et non en T-002, car elle dépend de l'API.
3. Les choix de stockage des métadonnées, de stockage tabulaire, d'identifiants de colonnes et d'interface sont consignés dans [ADR-004](../adr/0004-stockage-metadonnees.md), [ADR-005](../adr/0005-stockage-tabulaire-parquet-duckdb.md), [ADR-006](../adr/0006-schema-dynamique-identifiants-stables.md) et [ADR-009](../adr/0009-interface-spa-react-typescript.md).
4. La file persistante et les workers (ADR-007) restent à valider par le spike S2 ; ne pas traiter la proposition comme une décision acceptée.

En cas de contradiction : ADR acceptée > architecture v2.0 > spécifications v1.0.
