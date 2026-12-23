"""Injectable worker launch boundary shared by platform backends."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from benchmarks.s2_executions.lifecycle import WorkerLifecycle


@dataclass(frozen=True, slots=True)
class WorkerLaunchSpec:
    """Validated Supervisor inputs needed to create one worker process."""

    worker_id: str
    worker_label: str
    command: tuple[str, ...]
    cwd: Path
    stats_path: Path
    log_path: Path
    os_limit_mb: int
    os_mechanism: str


class WorkerBackend(Protocol):
    """Backend-neutral worker creation interface consumed by Supervisor."""

    def launch(self, spec: WorkerLaunchSpec) -> WorkerLifecycle:
        """Start one worker and return its verified lifecycle handle."""
