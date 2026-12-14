# Note de passation — T-008 S2

## État du dépôt
- Branche : spike/t-008-s2-v2-review.
- HEAD avant TESTPLAN-04 : d14c3400d7d58221988743e0b123ff2ac9ad82e2.
- CI exacte : run 49391083325, 4/4 jobs réussis (Windows, Ubuntu, PostgreSQL, diagnostic Linux parent-death).
- Aucun changement de code d'exécution dans les lots documentaires récents.
- Ne pas fusionner vers main avant clôture et validation explicite.

## État technique
Le bootstrap systemd n'est pas intégré à Supervisor.spawn(). Le probe existant ne prouve pas le chemin complet superviseur → launcher → scope → bootstrap → worker.

## Risques bloquants
1. Distinguer launcher PID, worker PID et scope unit.
2. Ne pas traiter le PID launcher comme PID worker.
3. Readiness liée à une instance et vérifiée avant retour du handle.
4. Bootstrap vérifie scope/cgroup et MemoryMax avant exec.
5. Annulation et arrêt portent sur le scope entier.
6. Watchdog systemd lit memory.current.
7. Prouver la mort du superviseur et du launcher; un scope survivant au client systemd-run exige un mécanisme de nettoyage indépendant.
8. Chemin Windows Job Object inchangé.

## Documents
- docs/QUALITY_REVIEW.md : registre.
- docs/adr/0010-systemd-worker-lifecycle.md : conception.
- docs/design/T-008-S2-systemd-test-plan.md : tests et gates.
- docs/tasks/T-008.md : spécification du spike.
- CHANGELOG-T008.md : historique.

## Prochaine séquence
1. Implémenter le protocole readiness isolé et les tests unitaires.
2. Implémenter le contrôleur launcher derrière une interface dédiée et les tests simulés.
3. Prouver les cas réels systemd de mort superviseur/launcher avant connexion à Supervisor.spawn().
4. Connecter le contrôleur au superviseur après réussite des gates.
5. Adapter handle, arrêt, attente et watchdog sans régression Windows.
6. Exécuter CI Linux/Windows/PostgreSQL; ensuite validation locale Windows/Ubuntu.
7. Préparer la décision de fusion seulement après revue du diff.