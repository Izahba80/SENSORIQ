"""Faux superviseur : lance deux workers longs puis attend d'être tué par le scénario."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from benchmarks.s2_executions import store
from benchmarks.s2_executions.supervisor import Supervisor


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="s2-stub-supervisor")
    p.add_argument("--db", required=True)
    p.add_argument("--workdir", required=True)
    p.add_argument("--pids-out", required=True)
    args = p.parse_args(argv)

    db = Path(args.db)
    store.init_db(db)
    conn = store.connect(db)
    child_pid_files = [Path(args.pids_out).with_name(f"stub-child-{i}.json") for i in range(2)]
    for pid_file in child_pid_files:
        store.enqueue(
            conn,
            "ignore_cancel",
            {"seconds": 600, "spawn_child": True, "pid_file": str(pid_file)},
        )
    sup = Supervisor(db, Path(args.workdir))
    handles = [sup.spawn(f"w-stub-{i}", idle_exit=0, heartbeat_s=0.25) for i in range(2)]
    Path(args.pids_out).write_text(
        json.dumps(
            {
                "workers": [h.lifecycle.pid for h in handles],
                "child_pid_files": [str(path) for path in child_pid_files],
            }
        ),
        encoding="utf-8",
    )
    time.sleep(600)  # le scénario nous tue bien avant
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
