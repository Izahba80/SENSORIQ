"""Magasin d'objets minimal du spike : promotion atomique de fichiers adressés par contenu.

Reproduit le cycle d'écriture de l'architecture v2.0 (§6.1) :
  scratch par tentative -> fsync -> SHA-256 -> création atomique dans objects/ -> transaction SQL.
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
    """Construit un chemin uniquement depuis une empreinte SHA-256 canonique."""
    if (
        not isinstance(sha256, str)
        or len(sha256) != 64
        or any(character not in "0123456789abcdef" for character in sha256)
    ):
        raise ValueError(
            "sha256 doit être une empreinte SHA-256 hexadécimale minuscule de 64 caractères"
        )
    return objects_dir / sha256[:2] / sha256[2:4] / sha256


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def promote_file(objects_dir: Path, source: Path) -> str:
    """fsync, SHA-256, puis création atomique sans écrasement dans ``objects/``.

    Un lien physique crée le nom de destination de façon atomique et échoue si ce nom
    existe déjà. Les deux chemins doivent être sur le même système de fichiers.
    Si l'objet existe déjà, son contenu est vérifié avant de supprimer la source.
    La durabilité du répertoire (fsync du dossier parent) n'est pas exercée par le spike.
    """
    with source.open("r+b") as handle:
        os.fsync(handle.fileno())
    digest = sha256_of(source)
    destination = object_path(objects_dir, digest)
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        # Contrairement à os.replace(), os.link() ne remplace jamais une destination existante.
        os.link(source, destination)
    except FileExistsError:
        if not destination.is_file() or sha256_of(destination) != digest:
            raise RuntimeError(
                f"Objet existant invalide pour le SHA-256 attendu : {destination}"
            ) from None
    else:
        # La destination est désormais publiée ; supprimer le nom temporaire.
        source.unlink()
    if source.exists():
        # Chemin de déduplication : la destination existait déjà et a été vérifiée.
        source.unlink()
    return digest


def read_json(objects_dir: Path, sha256: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(object_path(objects_dir, sha256).read_text(encoding="utf-8"))
    return data


def count_objects(objects_dir: Path) -> int:
    if not objects_dir.exists():
        return 0
    return sum(1 for p in objects_dir.rglob("*") if p.is_file())
