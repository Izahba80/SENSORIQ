# Registre de revue qualité — T-008 S2

## Référence
- Branche : spike/t-008-s2-v2-review.
- HEAD examiné : a2fa3793dcaa4b965e17cde0fd85de2d6a1d0628.
- CI : run 49394980259 — PostgreSQL et diagnostic Linux réussis; Windows et Ubuntu échouent sur le même test T-008 S2.
- Cause exacte : `test_encode_rejects_oversized_message` fournit un `instance_id` de 4090 caractères, alors que `_validate_text` limite ce champ à 256 caractères. L'encodage échoue donc sur le champ avant d'atteindre le contrôle global de taille.
- Analyse : avec les limites de champs actuelles, construire un message valide de plus de 4096 octets n'est pas possible de manière fiable pour ce test. Le garde-fou de taille doit être testé indépendamment en abaissant temporairement `MAX_MESSAGE_BYTES` via `monkeypatch`, après avoir encodé un message valide.
- Correctif préparé : le test encode d'abord un message valide, réduit temporairement la limite à un octet sous sa taille, puis vérifie l'erreur de dépassement. Le protocole de production reste inchangé.
- CI du correctif à confirmer; aucun test local n'a été exécuté dans cet environnement.

## Registre des constats
| ID | Priorité | Constat | Action | Statut |
|---|---|---|---|---|
| AUD-01 | P1 | WorkerHandle et consommateurs confondent potentiellement launcher et worker. | Distinguer identités. | Ouvert |
| AUD-02 | P1 | Supervisor.spawn() démarre directement le worker; bootstrap non intégré. | Intégrer après preuve end-to-end. | Ouvert |
| AUD-03 | P1 | Watchdog RSS psutil, pas mémoire cgroup. | Lire memory.current. | Ouvert |
| AUD-04 | P1 | Probe ne prouve pas la chaîne complète. | Tests systemd réels. | Ouvert |
| AUD-05 | P1 | Propriété du scope à la mort superviseur/launcher non démontrée. | Gates C9/C10. | Ouvert |
| AUD-06 | P1 | confine.launch_confined() valide popen.pid. | Contrôleur dédié. | Ouvert |
| DOC-01 | P2 | Registre initialement absent. | Maintenir. | Corrigé |
| DOC-02 | P2 | Passation initialement obsolète. | Actualiser. | Corrigé |
| FORMAT-06 | P2 | readiness.py avait une condition non conforme à Ruff format. | Reformater. | Corrigé |
| LINT-07 | P2 | test_readiness.py avait échoué à Ruff check (I001, S106, S101). | Imports, assertion et réutilisation du jeton corrigés. | Corrigé |
| TEST-08 | P2 | Test de dépassement encode échouait avant le garde-fou global car instance_id dépassait sa limite propre. | Isoler le garde-fou avec monkeypatch sans modifier le protocole. | Correctif publié; CI à confirmer |

## READINESS-05 — codec isolé
- Module : benchmarks/s2_executions/readiness.py.
- Tests : benchmarks/s2_executions/tests/test_readiness.py.
- Contrat : JSON UTF-8 borné à 4096 octets, schéma exact, version explicite, champs bornés, PID strictement entier, nom de scope validé, comparaison constante du jeton et des identifiants.
- Tests : round-trip, mauvais jeton/instance/scope, PID invalide, schéma/version incorrects, clés dupliquées, JSON malformé et dépassement de taille.
- Limite : aucune socket, aucun contrôle des credentials Unix du pair, aucune vérification PID/cgroup et aucune readiness réelle.
- Transport et authentification du pair restent à implémenter avant raccordement au superviseur.

## Décision
ADR : docs/adr/0010-systemd-worker-lifecycle.md.
Plan : docs/design/T-008-S2-systemd-test-plan.md.
Les gates de propriété du scope à la mort du superviseur/launcher restent bloquants. Windows Job Object inchangé. Pas de fusion vers main.
