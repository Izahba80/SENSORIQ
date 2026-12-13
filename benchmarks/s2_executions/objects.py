"""Magasin d'objets minimal du spike : promotion atomique de fichiers adressés par contenu.

Reproduit le cycle d'écriture de l'architecture v2.0 (§6.1) :
  scratch par tentative -> fsync -> SHA-256 -> renommage atomique dans objects/ -> transaction SQL.
Un objet n'est jamais modifié ni écrasé. Le résultat d'une exécution n'est donc PAS un fichier
partagé : c'est un pointeur (``execution.result_sha256``) que seule la tentative propriétaire
peut écrire, dans la même instruction qui change l'état.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

CHUNK = 1024 * 1024


def scratch_dir(root: Path, exec_id: str, attempt: int) -> Path:
    """Dossier temporaire PROPRE à une tentative : deux tentatives ne partagent aucun fichier."""
    return root / exec_id / f"attempt-{attempt}"


def object_path(objects_dir: Path, sha256: str) -> Path:
    return objects_dir / sha256[:2] / sha256[2:4] / sha256


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def promote_file(objects_dir: Path, source: Path) -> str:
    """fsync, SHA-256, puis renommage atomique dans ``objects/`` (même volume). Sans écrasement.

    Si l'objet existe déjà (même contenu), la source est simplement supprimée.
    La durabilité du répertoire (fsync du dossier parent) n'est pas exercée par le spike.
    """
    with source.open("r+b") as handle:
        os.fsync(handle.fileno())
    digest = sha256_of(source)
    destination = object_path(objects_dir, digest)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        source.unlink()
        return digest
    try:
        os.replace(source, destination)
    except (PermissionError, FileExistsError):
        # Windows : deux promotions simultanées du même contenu ; l'une des deux a gagné.
        if not destination.exists():
            raise
        source.unlink(missing_ok=True)
    return digest


def read_json(objects_dir: Path, sha256: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(object_path(objects_dir, sha256).read_text(encoding="utf-8"))
    return data


def count_objects(objects_dir: Path) -> int:
    if not objects_dir.exists():
        return 0
    return sum(1 for p in objects_dir.rglob("*") if p.is_file())
