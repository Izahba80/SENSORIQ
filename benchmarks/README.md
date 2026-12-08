# Bancs de performance

## Spike S1 : Parquet et DuckDB

Les dépendances DuckDB et psutil sont dans le groupe de développement. Après `uv sync --locked`,
un cas isolé se lance avec un dossier temporaire explicite :

```powershell
uv run python -m benchmarks.s1 --workspace "D:\SensorIQ\Data_Temp" --rows 1000000 `
  --columns 20 --missing-percent 5 --seed 20261208 --repeats 1
```

La matrice complète s'exécute avec `--matrix` : 18 combinaisons (1 M/10 M lignes, 5/20/100
colonnes, 0/5/30 % de valeurs manquantes) et le cas objectif 10 M × 10. Un rapport JSON est
enregistré après chaque cas terminé. Chaque cas utilise un dossier temporaire distinct, supprimé
à la fin ; les sorties de rapport doivent rester dans le dossier passé à `--workspace`.

La matrice complète exige au moins 20 Gio libres au démarrage et le banc s'arrête explicitement si
l'espace libre passe sous 5 Gio. Aucun fichier de données n'est écrit dans le dépôt. Les valeurs
manquantes affectent les colonnes de mesure, mais pas l'identifiant ni l'horodatage. L'auto-
installation et l'auto-chargement d'extensions DuckDB sont désactivés.

Le rapport S1 de référence est [`s1-windows-2026-12-08.json`](results/s1-windows-2026-12-08.json).
Les mesures sont propres au matériel et ne constituent pas une promesse de performance générale.
