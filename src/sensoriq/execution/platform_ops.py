"""Façade : implémentation POSIX ou Windows du confinement des workers."""

from __future__ import annotations

import sys

if sys.platform == "win32":
    from sensoriq.execution._win import (
        START_MODE,
        Containment,
        apply_address_space_limit,
        cgroup_probe,
        die_with_parent,
        popen_kwargs,
        resume,
        spawn,
        suppress_crash_dialogs,
    )
else:
    from sensoriq.execution._posix import (
        START_MODE,
        Containment,
        apply_address_space_limit,
        cgroup_probe,
        die_with_parent,
        popen_kwargs,
        resume,
        spawn,
        suppress_crash_dialogs,
    )

__all__ = [
    "START_MODE",
    "Containment",
    "apply_address_space_limit",
    "cgroup_probe",
    "die_with_parent",
    "popen_kwargs",
    "resume",
    "spawn",
    "suppress_crash_dialogs",
]
