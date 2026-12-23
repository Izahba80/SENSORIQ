"""Compatibility alias for the packaged SensorIQ execution runtime."""

import importlib
import sys

_module = importlib.import_module("sensoriq.execution.resource_governor")
sys.modules[__name__] = _module
