"""Tests du modèle pur des réglages."""

from pathlib import Path

import pytest

from sensoriq.application.settings import Settings


def test_settings_uses_explicit_values_without_reading_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SENSORIQ_LOG_LEVEL", "ERROR")
    monkeypatch.setenv("SENSORIQ_LOG_FORMAT", "console")
    settings = Settings(data_root=Path("data"), log_level="DEBUG")

    assert settings.data_root == Path("data")
    assert settings.log_level == "DEBUG"
    assert settings.log_format == "json"
