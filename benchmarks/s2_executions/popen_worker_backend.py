"""Popen/containment worker backend retained as the default implementation."""

from __future__ import annotations

from benchmarks.s2_executions import confine, lifecycle, platform_ops
from benchmarks.s2_executions.worker_backend import WorkerLaunchSpec


class PopenWorkerBackend:
    """Preserve the current suspended-spawn, containment and resume sequence."""

    def launch(self, spec: WorkerLaunchSpec) -> lifecycle.PopenWorkerLifecycle:
        # Process and aggregate limits remain distinct platform containment options.
        containment = platform_ops.Containment(
            process_memory_limit_mb=(
                spec.os_limit_mb if spec.os_mechanism == "job_process_memory" else None
            ),
            aggregate_memory_limit_mb=(
                spec.os_limit_mb if spec.os_mechanism == "job_aggregate_memory" else None
            ),
        )
        with spec.log_path.open("wb") as log:
            process = confine.launch_confined(
                lambda: platform_ops.spawn(list(spec.command), cwd=spec.cwd, stdout=log),
                containment,
                platform_ops.resume,
            )
        return lifecycle.PopenWorkerLifecycle(process, containment)
