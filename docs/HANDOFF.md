[object Object]

## Mise à jour de passation — CI T-008 et revue des erreurs de persistance (12 décembre 2026)

- CI PR #1, run `48968723565` : **3/3 jobs réussis** — Ubuntu, Windows et PostgreSQL. La validation porte sur la fiche T-008 consolidée au commit `7caee4588ce2a9b65c048cb3a392be9b8475be50`. PR #1 reste ouverte, en brouillon et non fusionnée ; le moteur de production n'est pas implémenté.
- Revue statique des traductions d'erreurs SQLAlchemy : conflit de nom et propriétaire absent sont traduits en erreurs applicatives ; rollback testé sur SQLite et PostgreSQL. Les autres erreurs DBAPI remontent vers le gestionnaire générique sans exposition de détails SQL.
- Point AUD-03 : le port expose encore `create_workspace` (sans événement) et `create_workspace_with_audit_event` (atomique). Le cas d'usage applicatif actuel utilise la seconde, mais le premier chemin reste un contournement possible de l'invariant d'audit. À résoudre avec tests après vérification/migration des appels de test ; aucune modification de code non validée n'a été faite.
- Point secondaire : le bootstrap `local-owner` réalise une lecture puis une insertion. Deux démarrages simultanés peuvent se heurter à l'unicité du username ; cela entraîne un échec propre du démarrage, pas une corruption. À couvrir si le démarrage concurrent est retenu comme scénario supporté.
- HEAD courant PR #3 : `94e4d6bbc880fadc6807998c3aeca6f4037f523a`. Les runs #99/#100 sont des validations de commits de code antérieurs, pas du HEAD documentaire actuel.
- PR #3 reste ouverte, en brouillon et non fusionnée ; `main` n'a pas été modifiée.

**Prochaine action :** traiter AUD-03 sans refactor large : inventorier les appels à `create_workspace`, migrer les fixtures/tests nécessaires, puis supprimer le chemin non audité du port si aucun usage métier légitime ne le justifie. Ensuite, reprendre packaging en environnement isolé et audit des dépendances. Ne pas fusionner sans autorisation explicite.
