"""Compatibility alias for the packaged SensorIQ execution runtime."""
from sensoriq.execution.supervisor_daemon import main as _main

if __name__ == "__main__":
    raise SystemExit(_main())

from importlib import import_module as _import_module
import sys as _sys

_module = _import_module("sensoriq.execution.supervisor_daemon")
_sys.modules[__name__] = _module
