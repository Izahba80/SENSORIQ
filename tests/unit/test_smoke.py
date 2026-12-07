"""Vérifications de base : version et sous-paquets d'architecture."""

import importlib
import re

import pytest

import sensoriq

LAYERS = ("sdk", "domain", "application", "adapters", "modules", "api", "cli")


def test_version_is_semver() -> None:
    assert re.fullmatch(r"\d+\.\d+\.\d+", sensoriq.__version__)


@pytest.mark.parametrize("layer", LAYERS)
def test_layer_is_importable_and_documented(layer: str) -> None:
    module = importlib.import_module(f"sensoriq.{layer}")
    assert module.__doc__, f"sensoriq.{layer} doit décrire sa responsabilité"
