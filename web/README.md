# Interface web SensorIQ

L'interface React et TypeScript est compilée par Vite, puis servie comme fichiers statiques
par l'API FastAPI. Les dépendances sont verrouillées dans `package-lock.json`.

Depuis ce dossier :

```powershell
npm ci
npm run dev
npm run build
npm run lint
```

Le serveur de développement écoute uniquement sur `127.0.0.1:5173` et transmet les appels
`/api` à l'API locale. La génération du client TypeScript lit le schéma OpenAPI courant ;
aucun CDN ni service externe n'est utilisé à l'exécution.
