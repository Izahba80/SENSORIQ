"""Démarrage confiné d'un worker : jamais de fenêtre sans confinement (ADR-007).

Protocole : créer le processus (suspendu quand la plateforme le permet) -> le rattacher au
conteneur -> CONFIRMER l'appartenance -> seulement alors le laisser s'exécuter. Au moindre
échec, le processus est arrêté avant d'avoir pu exécuter quoi que ce soit.
"""

from __future__ import annotations

import contextlib
import subprocess
from collections.abc import Callable
from typing import Protocol


class ConfinementError(RuntimeError):
    """Le processus n'a pas pu être placé dans son conteneur."""


class Container(Protocol):
    def attach(self, pid: int) -> None: ...
    def contains(self, pid: int) -> bool: ...
    def kill_tree(self) -> None: ...
    def close(self) -> None: ...


def launch_confined(
    spawn: Callable[[], subprocess.Popen[bytes]],
    container: Container,
    resume: Callable[[subprocess.Popen[bytes]], None],
) -> subprocess.Popen[bytes]:
    """Lance un processus et ne le libère qu'une fois son rattachement confirmé."""
    try:
        popen = spawn()
    except BaseException:
        # Le conteneur (ex. Job Object Windows) est créé avant spawn().
        # S'il n'y a aucun processus, le fermer suffit ; préserver l'erreur initiale.
        with contextlib.suppress(Exception):
            container.close()
        raise

    try:
        container.attach(popen.pid)
        if not container.contains(popen.pid):
            msg = f"le processus {popen.pid} n'est pas dans son conteneur après rattachement"
            raise ConfinementError(msg)
        resume(popen)
    except BaseException:
        _abort(popen, container)
        raise
    return popen


def _abort(popen: subprocess.Popen[bytes], container: Container) -> None:
    """Nettoyage au mieux ; ne masque jamais l'erreur d'origine."""
    with contextlib.suppress(Exception):
        container.kill_tree()
    with contextlib.suppress(Exception):
        popen.kill()
    with contextlib.suppress(Exception):
        popen.wait(timeout=5)
    with contextlib.suppress(Exception):
        container.close()
