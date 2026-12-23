# PostgreSQL local pour les tests d'intégration

Ce service est réservé aux tests SensorIQ en local. Il utilise une base dédiée nommée
`sensoriq_test`, écoute uniquement sur `127.0.0.1:5432` et conserve les données dans un
volume Docker nommé.

## Prérequis

- Docker Desktop avec le moteur Linux et Docker Compose v2 ;
- le dépôt SensorIQ cloné localement.

## Première configuration

Depuis la racine du dépôt, créer le fichier local ignoré par Git :

```powershell
Copy-Item deploy/.env.example deploy/.env
python -c "import secrets; print(secrets.token_hex(32))"
```

Remplacer la valeur de POSTGRES_PASSWORD dans `deploy/.env` par le secret généré.
Ne jamais committer `deploy/.env`, ni partager son contenu.

Sous Linux/macOS/WSL (depuis la racine du dépôt) :

```bash
cp deploy/.env.example deploy/.env
python -c 'import secrets; print(secrets.token_hex(32))'
```

Copier le secret généré dans `deploy/.env`. Ne jamais committer `deploy/.env`, ni partager
son contenu.

## Démarrer et vérifier

Depuis la racine du dépôt :

```powershell
docker compose --env-file deploy/.env -f deploy/compose.yaml up -d --wait
docker compose --env-file deploy/.env -f deploy/compose.yaml ps
```

Configurer ensuite l'URL réservée à la base locale de test.

PowerShell :

```powershell
$env:SENSORIQ_TEST_POSTGRES_URL = "postgresql+pg8000://sensoriq_test_user:<MOT_DE_PASSE>@127.0.0.1:5432/sensoriq_test"
uv run pytest tests/integration -m integration
```

Linux/macOS/WSL (Bash) :

```bash
export SENSORIQ_TEST_POSTGRES_URL="postgresql+pg8000://sensoriq_test_user:<MOT_DE_PASSE>@127.0.0.1:5432/sensoriq_test"
uv run pytest tests/integration -m integration
```

Si le mot de passe contient des caractères réservés aux URL, l'encoder avant de l'insérer dans
l'URL. Le secret hexadécimal généré par la commande ci-dessus évite ce problème.

## Arrêter le service

```powershell
docker compose --env-file deploy/.env -f deploy/compose.yaml down
```

Les données sont conservées dans le volume Docker. Pour supprimer également les données de test,
utiliser `down -v` uniquement après avoir vérifié que le volume ne contient rien à conserver.

## Sécurité et limites

- Le port est publié sur loopback uniquement ; ne pas le modifier pour exposer PostgreSQL au réseau.
- Ne pas utiliser cette base pour des données de production ou des données utilisateur.
- Le mot de passe n'est jamais stocké dans le dépôt ; `.env.example` contient uniquement un exemple.
- La base est dédiée aux tests : les tests de migration peuvent supprimer/recréer son schéma.
