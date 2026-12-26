"""Compatibility alias for the packaged SensorIQ execution runtime."""

import importlib
import sys

from sensoriq.execution.supervisor_daemon import main as _main

if __name__ == "__main__":
    raise SystemExit(_main())

_module = importlib.import_module("sensoriq.execution.supervisor_daemon")
sys.modules[__name__] = _module
