# Registre de revue qualité — T-008 S2

## Référence
- Branche : spike/t-008-s2-v2-review.
- HEAD de référence avant TESTPLAN-04 : d14c3400d7d58221988743e0b123ff2ac9ad82e2.
- CI du commit d14c340 : run 49391083325, 4/4 jobs réussis (Windows, Ubuntu, PostgreSQL, diagnostic Linux parent-death).
- État : audit en cours; aucune fusion vers main.

## Registre des constats
| ID | Priorité | Constat | Action | Statut |
|---|---|---|---|---|
| AUD-01 | P1 | WorkerHandle et consommateurs confondent potentiellement launcher et worker. | Distinguer identités et préserver attente/code retour. | Ouvert |
| AUD-02 | P1 | Supervisor.spawn() démarre directement le worker; bootstrap non intégré. | Intégrer après preuve end-to-end. | Ouvert |
| AUD-03 | P1 | Watchdog utilise RSS psutil, pas mémoire cgroup agrégée. | Lire memory.current du cgroup validé. | Ouvert |
| AUD-04 | P1 | Probe actuel ne prouve pas la chaîne complète. | Tests réels systemd. | Ouvert |
| AUD-05 | P1 | Propriété du scope à la mort superviseur/launcher non démontrée. | Gates C9/C10. | Ouvert |
| AUD-06 | P1 | confine.launch_confined() valide popen.pid. | Contrôleur dédié; préserver Windows. | Ouvert |
| DOC-01 | P2 | Registre initialement absent. | Maintenir le registre. | Corrigé |
| DOC-02 | P2 | Passation initialement obsolète. | Actualiser la passation. | Corrigé |

## Décision et plan
- ADR : docs/adr/0010-systemd-worker-lifecycle.md.
- Tests : docs/design/T-008-S2-systemd-test-plan.md.
- Readiness proposée : socket Unix privée, jeton aléatoire, message borné, vérification PID/cgroup.
- Gate bloquant : prouver la mort du superviseur et du launcher; un PDEATHSIG du launcher seul ne suffit pas.
- Aucun code d'exécution systemd intégré à Supervisor.spawn().

## Journal
- DOC-01 : registre et passation restaurés.
- AUD-02 : contrat de confinement et consommateurs examinés; AUD-06 ajouté.
- DESIGN-03 : ADR-0010 ajoutée.
- TESTPLAN-04 : CI d14c340 confirmée 4/4; plan unitaire/simulé/réel défini; socket Unix proposée; tests mort superviseur/launcher bloquants; aucun code d'exécution modifié.