# T-008 (spike S2), révision 2 : installation et exécution

Cette livraison **remplace** la précédente. Elle est autonome : **aucun fichier suivi de ton dépôt n'est modifié** (vérifié, voir `benchmarks/s2_executions/reports/linux/zero-modification-check.txt`).

Contenu du zip :
- `benchmarks/s2_executions/` : le banc, ses 45 tests, son README, ses journaux Linux (`reports/linux/`) ;
- `INSTALL-T008.md` (ce fichier), `CHANGELOG-T008.md` (rapport des modifications), `VALIDATION-WINDOWS.md` (points restant à valider).

## 1. Nettoyer l'ancienne livraison (si tu l'avais installée)

Dans PowerShell, à la racine du dépôt :

```powershell
Remove-Item -Recurse -Force .\benchmarks\s2_executions -ErrorAction SilentlyContinue
Remove-Item .\tests\unit\test_s2_store.py, .\tests\unit\test_s2_workers.py -ErrorAction SilentlyContinue
```

Les modifications de `pyproject.toml` suggérées la première fois (`pythonpath`, `mypy_path`) ne sont **plus nécessaires** : tu peux les retirer.

## 2. Installer (aucune modification du dépôt)

Extraire dans un dossier temporaire, lire les trois documents, puis ne copier que le dossier du banc :

```powershell
Expand-Archive -Path "$HOME\Downloads\sensoriq-T008-spike-s2-v2.zip" -DestinationPath "$env:TEMP\s2" -Force
Copy-Item "$env:TEMP\s2\benchmarks\s2_executions" -Destination ".\benchmarks\" -Recurse -Force
```

(Si le dossier `benchmarks` n'existe pas : `New-Item -ItemType Directory benchmarks` avant la copie.)

## 3. Vérifier

`uv run --with ...` ajoute psutil dans un environnement **temporaire** : ni `pyproject.toml` ni `uv.lock` ne changent. (Si tu préfères l'installer durablement : `uv add --group dev psutil types-psutil`.)

```powershell
uv run --with psutil pytest benchmarks/s2_executions/tests
uv run ruff check benchmarks/s2_executions
uv run --with psutil --with types-psutil mypy --explicit-package-bases benchmarks/s2_executions
```

Résultats attendus :

| Où | Collecte | Résultat |
|---|---|---|
| Linux (référence, voir `reports/linux/`) | 45 tests | 43 réussis, 2 ignorés (les deux tests propres à Windows) |
| **Windows** | 45 tests | **45 réussis** (les deux tests Windows s'exécutent) |

Si un test échoue sous Windows, c'est précisément l'information recherchée : envoie-moi la sortie complète (`pytest -x -q` puis la trace).

Si `ruff` signale seulement des imports non triés (`I001`), `uv run ruff check --fix benchmarks/s2_executions` les corrige.

## 4. Lancer le spike

```powershell
uv run --with psutil --with numpy --with duckdb python -m benchmarks.s2_executions --quick --out s2-quick-windows.json
uv run --with psutil --with numpy --with duckdb python -m benchmarks.s2_executions --out s2-report-windows.json
```

- NumPy et DuckDB sont facultatifs : sans eux, les scénarios qui en dépendent sont marqués `skipped`.
- Le run complet dure quelques minutes ; machine au repos, 2 Go de RAM libres, 1 Go de disque.
- Si possible, refaire la même chose **sous WSL** (rapport `s2-report-wsl.json`) : ce n'est pas le même noyau, ni les mêmes mécanismes.
- Un `FAIL` n'est pas une erreur de ta part : il indique ce que je dois corriger.

## 5. Me renvoyer

`s2-quick-windows.json`, `s2-report-windows.json` (et `s2-report-wsl.json`), plus la sortie des tests si un échec est apparu. La liste de ce que ces rapports doivent confirmer est dans `VALIDATION-WINDOWS.md`.

## Mode autonome (hors de tout dépôt)

```bash
python -m venv .venv && . .venv/bin/activate          # Windows : .venv\Scripts\Activate.ps1
pip install -r benchmarks/s2_executions/requirements.txt
python -m pytest benchmarks/s2_executions/tests -q
python -m benchmarks.s2_executions --quick --out s2-quick.json
```

## Reproduire les résultats Linux

Voir `benchmarks/s2_executions/reports/linux/REPRODUCE-LINUX.md` (commandes exactes, environnement de référence, ce qui est reproductible et ce qui varie).
