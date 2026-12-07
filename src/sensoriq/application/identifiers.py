"""Génération des identifiants applicatifs ordonnés temporellement."""

from uuid import UUID

from uuid6 import uuid7


def new_id() -> UUID:
    """Retourne un identifiant UUID version 7."""
    return uuid7()
