"""Tests du chargement et de la priorité des réglages."""

from pathlib import Path
from typing import Literal

import pytest

from sensoriq.adapters import settings_loader
from sensoriq.adapters.settings_loader import (
    default_config_path,
    default_data_root,
    load_settings,
)
from sensoriq.application.settings import SettingsInvalidValueError


def test_settings_sources_follow_documented_priority(tmp_path: Path) -> None:
    config_path = tmp_path / "config.toml"
    config_path.write_text(
        'data_root = "from-file"\nlog_level = "WARNING"\nlog_format = "console"\n',
        encoding="utf-8",
    )

    loaded = load_settings(
        {"data_root": Path("from-cli"), "log_level": "ERROR"},
        environ={
            "SENSORIQ_DATA_ROOT": "from-environment",
            "SENSORIQ_LOG_LEVEL": "DEBUG",
            "SENSORIQ_SESSION_IDLE_TIMEOUT_SECONDS": "900",
        },
        config_path=config_path,
    )

    assert loaded.settings.data_root == Path("from-cli")
    assert loaded.settings.log_level == "ERROR"
    assert loaded.settings.log_format == "console"
    assert loaded.settings.session_idle_timeout_seconds == 900
    assert loaded.settings.session_absolute_timeout_seconds == 43200
    assert loaded.sources == {
        "data_root": "ligne de commande",
        "log_level": "ligne de commande",
        "log_format": "fichier",
        "session_idle_timeout_seconds": "environnement",
        "session_absolute_timeout_seconds": "défaut",
    }


def test_default_values_and_environment_source(tmp_path: Path) -> None:
    loaded = load_settings(
        environ={"SENSORIQ_LOG_LEVEL": "WARNING"},
        config_path=tmp_path / "absent.toml",
    )

    assert loaded.settings.log_level == "WARNING"
    assert loaded.settings.log_format == "json"
    assert loaded.settings.session_idle_timeout_seconds == 1800
    assert loaded.settings.session_absolute_timeout_seconds == 43200
    assert loaded.sources["log_level"] == "environnement"
    assert loaded.sources["log_format"] == "défaut"


def test_invalid_value_has_stable_code_and_parameters(tmp_path: Path) -> None:
    with pytest.raises(SettingsInvalidValueError) as exc_info:
        load_settings(
            {"log_level": "TRACE"},
            config_path=tmp_path / "absent.toml",
        )

    assert exc_info.value.code == "settings.invalid_value"
    assert exc_info.value.parameters == {
        "fields": [
            {
                "field": "log_level",
                "source": "ligne de commande",
                "reason": "literal_error",
            }
        ]
    }


def test_malformed_toml_has_stable_error(tmp_path: Path) -> None:
    config_path = tmp_path / "config.toml"
    config_path.write_text("log_level = [", encoding="utf-8")

    with pytest.raises(SettingsInvalidValueError) as exc_info:
        load_settings(config_path=config_path)

    assert exc_info.value.code == "settings.invalid_value"
    assert exc_info.value.parameters["source"] == "fichier"


def test_unknown_toml_key_is_not_silently_ignored(tmp_path: Path) -> None:
    config_path = tmp_path / "config.toml"
    config_path.write_text('loglevel = "ERROR"\n', encoding="utf-8")

    with pytest.raises(SettingsInvalidValueError) as exc_info:
        load_settings(config_path=config_path)

    assert exc_info.value.code == "settings.invalid_value"
    fields = exc_info.value.parameters["fields"]
    assert fields == [
        {
            "field": "loglevel",
            "source": "fichier",
            "reason": "extra_forbidden",
        }
    ]


def test_unknown_namespaced_environment_key_is_not_silently_ignored(
    tmp_path: Path,
) -> None:
    with pytest.raises(SettingsInvalidValueError) as exc_info:
        load_settings(
            environ={"SENSORIQ_LOGLEVEL": "ERROR"},
            config_path=tmp_path / "absent.toml",
        )

    assert exc_info.value.code == "settings.invalid_value"
    assert exc_info.value.parameters["fields"] == [
        {
            "field": "loglevel",
            "source": "environnement",
            "reason": "extra_forbidden",
        }
    ]


def test_platform_data_roots_are_resolved_without_host_os_dependency(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str | None, bool]] = []

    def fake_user_data_path(
        appname: str | None = None,
        *,
        appauthor: str | Literal[False] | None = None,
        roaming: bool = False,
    ) -> Path:
        del appauthor
        calls.append((appname, roaming))
        return Path("simulated") / str(appname)

    monkeypatch.setattr(settings_loader, "user_data_path", fake_user_data_path)

    assert default_data_root("win32") == Path("simulated") / "SensorIQ"
    assert default_data_root("linux") == Path("simulated") / "sensoriq"
    assert calls == [("SensorIQ", True), ("sensoriq", False)]


def test_default_config_path_uses_platformdirs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_user_config_path(
        appname: str | None = None,
        *,
        appauthor: str | Literal[False] | None = None,
        roaming: bool = False,
    ) -> Path:
        assert appname == "SensorIQ"
        assert appauthor is False
        assert roaming is True
        return Path("user-config")

    monkeypatch.setattr(settings_loader, "user_config_path", fake_user_config_path)

    assert default_config_path() == Path("user-config") / "config.toml"


def test_unreadable_config_file_has_stable_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config_path = tmp_path / "config.toml"

    def deny_read(_path: Path, *, encoding: str | None = None) -> str:
        del encoding
        raise PermissionError("access denied")

    monkeypatch.setattr(Path, "read_text", deny_read)

    with pytest.raises(settings_loader.SettingsLoadError) as exc_info:
        load_settings(config_path=config_path)

    assert exc_info.value.code == "settings.config_unreadable"
    assert exc_info.value.parameters == {
        "path": str(config_path),
        "error_type": "PermissionError",
    }


def test_invalid_environment_value_reports_environment_source(
    tmp_path: Path,
) -> None:
    with pytest.raises(SettingsInvalidValueError) as exc_info:
        load_settings(
            environ={"SENSORIQ_LOG_LEVEL": "TRACE"},
            config_path=tmp_path / "absent.toml",
        )

    assert exc_info.value.code == "settings.invalid_value"
    assert exc_info.value.parameters == {
        "fields": [
            {
                "field": "log_level",
                "source": "environnement",
                "reason": "literal_error",
            }
        ]
    }


def test_unknown_cli_override_is_not_silently_ignored(tmp_path: Path) -> None:
    with pytest.raises(SettingsInvalidValueError) as exc_info:
        load_settings(
            {"loglevel": "ERROR"},
            config_path=tmp_path / "absent.toml",
        )

    assert exc_info.value.code == "settings.invalid_value"
    assert exc_info.value.parameters == {
        "fields": [
            {
                "field": "loglevel",
                "source": "ligne de commande",
                "reason": "extra_forbidden",
            }
        ]
    }
