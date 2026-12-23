"""Compatibility alias for the packaged SensorIQ execution runtime."""
from importlib import import_module as _import_module
import sys as _sys

_module = _import_module("sensoriq.execution.systemd_supervisor_launcher")
_sys.modules[__name__] = _module
