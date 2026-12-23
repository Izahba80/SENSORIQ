"""Mécanismes de limitation mémoire : ce que chacun limite réellement (ADR-007, §4.6).

Aucun de ces mécanismes n'est « LA » limite mémoire d'un arbre de processus : leurs portées et
leurs unités de mesure diffèrent. Ce module est la référence unique, reprise dans le rapport.
Les constantes Win32 sont définies ici (valeurs documentées) pour pouvoir être testées sous Linux.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

MB = 1024 * 1024

JOB_OBJECT_LIMIT_PROCESS_MEMORY = 0x00000100  # limite PAR PROCESSUS (mémoire validée)
JOB_OBJECT_LIMIT_JOB_MEMORY = 0x00000200  # limite AGRÉGÉE du job (tous les processus)
JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION = 0x00000400  # pas de boîte de dialogue d'erreur
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000  # fermeture du job = mort des membres


@dataclass(frozen=True)
class JobLimits:
    """Réglages d'un Job Object Windows, calculés sans appeler l'API."""

    flags: int
    process_memory_bytes: int
    job_memory_bytes: int


def job_limits(
    process_memory_limit_mb: int | None = None, aggregate_memory_limit_mb: int | None = None
) -> JobLimits:
    """Limite par processus et limite agrégée sont deux réglages distincts et indépendants."""
    flags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE | JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION
    process_bytes = 0
    job_bytes = 0
    if process_memory_limit_mb:
        flags |= JOB_OBJECT_LIMIT_PROCESS_MEMORY
        process_bytes = process_memory_limit_mb * MB
    if aggregate_memory_limit_mb:
        flags |= JOB_OBJECT_LIMIT_JOB_MEMORY
        job_bytes = aggregate_memory_limit_mb * MB
    return JobLimits(flags, process_bytes, job_bytes)


# « bounds_process_tree » : la limite borne-t-elle la SOMME des processus d'un worker ?
MECHANISMS: dict[str, dict[str, Any]] = {
    "rlimit_as": {
        "platform": "posix",
        "scope": "per_process",
        "measures": "espace d'adressage virtuel (pas la mémoire résidente)",
        "enforcement": "noyau : l'allocation échoue (MemoryError)",
        "bounds_process_tree": False,
        "note": "chaque processus fils hérite de SA propre limite : la somme n'est pas bornée",
    },
    "job_process_memory": {
        "platform": "windows",
        "scope": "per_process",
        "measures": "mémoire validée (commit) de chaque processus du job",
        "enforcement": "noyau : l'allocation échoue",
        "bounds_process_tree": False,
        "api": "JOB_OBJECT_LIMIT_PROCESS_MEMORY",
        "note": "appliquée à chaque processus séparément, PAS à l'ensemble du job",
    },
    "job_aggregate_memory": {
        "platform": "windows",
        "scope": "aggregate_job_tree",
        "measures": "mémoire validée (commit) cumulée de tous les processus du job",
        "enforcement": "noyau : l'allocation qui dépasserait le cumul échoue",
        "bounds_process_tree": True,
        "api": "JOB_OBJECT_LIMIT_JOB_MEMORY",
        "note": "mécanisme supplémentaire, distinct de la limite par processus",
    },
    "rss_watchdog": {
        "platform": "all",
        "scope": "sampled_tree_sum",
        "measures": "mémoire résidente (working set) cumulée de l'arbre, échantillonnée",
        "enforcement": "superviseur : arrêt de l'arbre APRÈS détection (dépassement possible)",
        "bounds_process_tree": True,
        "note": "filet de sécurité, pas une barrière : un pic plus rapide que l'échantillon passe",
    },
    "duckdb_memory_limit": {
        "platform": "all",
        "scope": "per_duckdb_instance",
        "measures": "tampons gérés par DuckDB (pas le processus entier)",
        "enforcement": "DuckDB déborde sur disque ou échoue proprement",
        "bounds_process_tree": False,
    },
    "cgroup_v2_memory_max": {
        "platform": "linux",
        "scope": "aggregate_group",
        "measures": "mémoire du cgroup (résident + cache)",
        "enforcement": "noyau : arrêt OOM à l'intérieur du groupe",
        "bounds_process_tree": True,
        "status": "sondé seulement (disponibilité), non exercé par ce banc",
    },
}
