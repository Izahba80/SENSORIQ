"""Bootstrap Linux : vérifie le scope systemd avant l'exécution du worker.

Le processus bootstrap est lancé comme commande du scope. Il ne démarre le worker
qu'après avoir confirmé son propre cgroup et, si demandé, la limite memory.max.
Après validation, execvpe conserve le PID et remplace le bootstrap par le worker.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path, PurePosixPath
from shutil import which
from collections.abc import Sequence


class ScopeVerificationError(RuntimeError):
    """Le bootstrap n'est pas dans le scope attendu ou ses limites sont incorrectes."""


def current_cgroup_path(proc_cgroup: Path = Path("/proc/self/cgroup")) -> str:
    """Retourne le chemin cgroup v2 du processus courant."""
    try:
        lines = proc_cgroup.read_text(encoding="utf-8").splitlines()
    except OSError as error:
        raise ScopeVerificationError(f"impossible de lire {proc_cgroup}: {error}") from error

    for line in lines:
        if line.startswith("0::"):
            path = line[3:]
            parsed = PurePosixPath(path)
            if not path.startswith("/") or ".." in parsed.parts:
                break
            return path
    raise ScopeVerificationError("aucune entrée cgroup v2 unifiée trouvée")


def _scope_properties(unit: str, systemctl: str) -> tuple[str, str]:
    if not unit.endswith(".scope") or any(char.isspace() for char in unit):
        raise ScopeVerificationError("nom de scope systemd invalide")

    try:
        result = subprocess.run(  # noqa: S603 - commande fixe, arguments contrôlés.
            [
                systemctl,
                "--user",
                "show",
                unit,
                "--property=ControlGroup",
                "--property=MemoryMax",
                "--value",
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=8,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise ScopeVerificationError(f"inspection systemd impossible: {error}") from error

    if result.returncode != 0:
        raise ScopeVerificationError(
            "systemd ne peut pas inspecter le scope: " + result.stderr.strip()
        )
    values = result.stdout.splitlines()
    if len(values) != 2 or not values[0].startswith("/"):
        raise ScopeVerificationError("propriétés ControlGroup/MemoryMax incomplètes")
    return values[0].strip(), values[1].strip()


def verify_scope(
    unit: str,
    expected_memory_limit_bytes: int | None,
    *,
    systemctl: str | None = None,
    proc_cgroup: Path = Path("/proc/self/cgroup"),
    cgroup_root: Path = Path("/sys/fs/cgroup"),
) -> Path:
    """Échoue fermé si le processus n'est pas dans le scope ou si la limite diffère."""
    executable = systemctl or which("systemctl")
    if executable is None:
        raise ScopeVerificationError("systemctl est introuvable")

    control_group, configured_memory = _scope_properties(unit, executable)
    own_group = current_cgroup_path(proc_cgroup)
    if own_group != control_group:
        raise ScopeVerificationError(
            f"processus hors du scope attendu: cgroup={own_group!r}, attendu={control_group!r}"
        )

    group_path = PurePosixPath(control_group)
    if ".." in group_path.parts:
        raise ScopeVerificationError("chemin ControlGroup systemd invalide")
    memory_file = cgroup_root.joinpath(*group_path.parts[1:]) / "memory.max"

    if expected_memory_limit_bytes is not None:
        if expected_memory_limit_bytes <= 0:
            raise ScopeVerificationError("la limite mémoire attendue doit être positive")
        if configured_memory != str(expected_memory_limit_bytes):
            raise ScopeVerificationError(
                f"MemoryMax systemd incorrect: {configured_memory!r}, "
                f"attendu {expected_memory_limit_bytes}"
            )
        try:
            actual_memory = memory_file.read_text(encoding="utf-8").strip()
        except OSError as error:
            raise ScopeVerificationError(f"lecture de {memory_file} impossible: {error}") from error
        if actual_memory != str(expected_memory_limit_bytes):
            raise ScopeVerificationError(
                f"memory.max incorrect: {actual_memory!r}, attendu {expected_memory_limit_bytes}"
            )
    return memory_file


def exec_worker(unit: str, expected_memory_limit_bytes: int | None, command: Sequence[str]) -> None:
    """Vérifie le confinement, puis remplace le bootstrap par le worker."""
    if not command:
        raise ScopeVerificationError("commande worker absente")
    verify_scope(unit, expected_memory_limit_bytes)
    os.execvpe(command[0], list(command), os.environ)  # noqa: S606 - exec remplace le bootstrap après vérification du scope.


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--unit", required=True)
    parser.add_argument("--memory-limit-bytes", type=int)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    command = list(args.command)
    if command and command[0] == "--":
        command.pop(0)
    try:
        exec_worker(args.unit, args.memory_limit_bytes, command)
    except ScopeVerificationError as error:
        print(f"systemd scope bootstrap: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
