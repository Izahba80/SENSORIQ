# ADR-0010 — Intégration systemd du cycle de vie des workers T-008 S2

- **Statut :** décision d'architecture retenue pour le prototype; intégration de production et critères runtime encore à démontrer.
- **Date de révision :** 15 décembre 2026.
- **Portée :** Linux avec systemd utilisateur et cgroup v2.
- **Référence normative :** `docs/T008_SYSTEMD_BACKEND_CONTRACT.md`.
- **Compatibilité :** Windows Job Object préservé; POSIX process-group reste un profil distinct et de niveau de confinement inférieur.

## Décision

Le modèle de production retenu est constitué d'un superviseur hébergé dans une unité systemd utilisateur persistante et d'une unité **`.service` transitoire par worker**. Le modèle précédent fondé sur `systemd-run --scope` et un launcher client est abandonné pour cette intégration : il introduisait une distinction launcher/worker et une propriété du scope plus difficile à prouver, alors que le contrat service fournit un `MainPID`, un `ControlGroup` et un cycle de vie géré par systemd.

Chaque worker doit être créé avec :
- un nom d'unité unique, construit à partir de la génération du superviseur et de l'UUID du worker;
- `Type=exec`, `Restart=no` et `KillMode=control-group`;
- `BindsTo=<unité exacte du superviseur>` et `After=<unité exacte du superviseur>`;
- `MemoryMax=<limite attendue>` lorsque la limite est configurée.

Le processus worker est le `MainPID` de son unité. Le PID du client `systemd-run` n'est jamais exposé comme PID worker et ne sert pas à déterminer son état.

## Propriété et identité

- Une génération du superviseur possède une unité systemd distincte et stable.
- Chaque worker possède un UUID technique, un nom d'unité distinct, un `MainPID`, un `ControlGroup` et un état systemd.
- Les noms d'unité ne sont jamais dérivés du libellé libre fourni par l'utilisateur.
- Un worker n'est déclaré prêt qu'après validation des propriétés systemd, de son PID réel et de son appartenance au cgroup exact.

## Séquence de démarrage fail-closed

1. Vérifier le gestionnaire systemd utilisateur et les prérequis cgroup v2.
2. Générer l'identité worker et le nom d'unité uniques.
3. Créer l'unité `.service` avec une liste d'arguments contrôlée, sans shell.
4. Attendre que systemd rapporte une unité démarrée; lire les propriétés par nom.
5. Vérifier `MainPID`, `ActiveState`, `SubState`, `ControlGroup`, `KillMode`, `MemoryMax`, `BindsTo` et `After`.
6. Vérifier dans `/proc/<MainPID>/cgroup` que le vrai worker appartient au cgroup annoncé; vérifier aussi `memory.max` et la séparation du cgroup superviseur.
7. Accepter le canal readiness authentifié et à usage unique; confirmer que son PID et son UUID correspondent à l'unité et au worker attendus.
8. Seulement après ces contrôles, publier le handle au superviseur.

Tout échec après création possible de l'unité déclenche un arrêt explicite, une attente bornée de l'état terminal et une vérification de nettoyage. Aucun handle partiellement confiné ne doit être retourné.

## Contrat de cycle de vie

Le superviseur utilise une abstraction sémantique commune : identité, PID worker, état vivant, attente avec timeout, terminaison, lecture mémoire et fermeture. Le backend systemd agit sur l'unité; le backend Windows conserve Popen + Job Object. `close()` ne doit jamais oublier une unité encore active.

Sous Linux systemd, `alive()` et `wait()` se fondent sur l'état de l'unité, pas sur le PID du client. `terminate()` arrête l'unité entière et attend l'état terminal. `memory.current` et `memory.max` du cgroup validé sont la source des mesures de confinement; RSS psutil peut rester une métrique diagnostique distincte.

Le mécanisme `PR_SET_PDEATHSIG` ne remplace pas la dépendance systemd. Son éventuelle conservation comme défense en profondeur doit être explicitement décidée et testée; ne pas activer implicitement `--die-with-parent` pour le nouveau profil.

## Tests bloquants avant raccordement à Supervisor.spawn()

- Tests unitaires déterministes du parseur, du handle et des transitions.
- Tests simulés des échecs de création, readiness, timeout, arrêt et nettoyage.
- Tests runtime réels : arrêt normal et SIGKILL du superviseur; arrêt worker; descendant détaché; plusieurs workers; création concurrente; générations successives; arrêt du gestionnaire utilisateur; application effective de MemoryMax.
- Vérification que la mort d'un superviseur arrête tous les workers liés, sans affecter une autre génération.
- Régression Windows démontrant le maintien du rattachement Job Object avant reprise et du kill-on-close.
- CI Linux, Windows et PostgreSQL verte sur le dernier commit.

Les probes WSL2 existants valident le prototype de dépendance systemd et certains scénarios à worker unique. Ils ne prouvent pas encore l'intégration de production, les scénarios multi-workers ni le watchdog cgroup.

## Décision de migration

Le prototype `systemd_scope_bootstrap.py` et les expériences `.scope` restent des artefacts de diagnostic; ils ne sont pas le backend retenu et ne doivent pas être raccordés à `Supervisor.spawn()` tels quels. Le contrat de référence est le backend `.service` décrit dans `T008_SYSTEMD_BACKEND_CONTRACT.md`.

Aucun changement du chemin Windows n'est autorisé dans cette migration. Le profil POSIX par PGID, s'il est conservé, doit être clairement identifié comme solution de compatibilité et ne pas revendiquer l'équivalence cgroup.

**État :** abstraction `WorkerLifecycle` et parseur de propriétés ajoutés; backend systemd de production non implémenté. AUD-01 à AUD-06 et C9/C10 restent ouverts. Aucun merge vers `main`.


## Revue d'implémentation — C1-A/B/C (20 décembre 2026)

C1-A (contrat de lifecycle) et C1-B (readiness authentifiée avant publication du handle du contrôleur) sont implémentés dans le prototype et validés par le run CI 50649940752 sur le commit 102bcad6a626e3d99bf7ef0d8546cd81d1bee919, succès 4/4. Cela ne démontre pas l'intégration de production dans Supervisor.spawn().

L'audit C1-C a identifié le dernier blocage d'identité à traiter avant le backend : l'unité superviseur donnée au contrôleur n'est pas encore liée au MainPID et au cgroup du processus qui exécute réellement Supervisor. Supervisor ne possède pas encore d'identifiant de génération durable ; WorkerHandle ne transporte pas generation_id/unit_name ; le readiness payload ne transporte pas explicitement la génération. Les probes actuelles utilisent des processus superviseurs de démonstration.

Le contrat reste : le processus moteur Supervisor doit être le MainPID d'une unité propriétaire stable par génération, ou être contrôlé par une architecture hôte/IPC explicitement conçue. Le modèle recommandé est un daemon Supervisor autonome par génération avec IPC local authentifié. C1-C doit d'abord implémenter cette topologie et son identité vérifiable ; le branchement de Supervisor.spawn() reste interdit jusque-là.

Le backend Windows Popen/Job Object demeure inchangé. C1-D, C9 et C10 restent ouverts.
