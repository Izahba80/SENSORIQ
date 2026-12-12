"""Chargement des réglages depuis les défauts, TOML, l'environnement et la CLI."""

from __future__ import annotations

import os
import sys
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, cast

from platformdirs import user_config_path, user_data_path
from pydantic import ValidationError
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
)

from sensoriq.application.settings import (
    LogFormat,
    LogLevel,
    Settings,
    SettingsInvalidValueError,
)

SettingName = Literal[
    "data_root",
    "log_level",
    "log_format",
    "session_idle_timeout_seconds",
    "session_absolute_timeout_seconds",
]
SettingSource = Literal["défaut", "fichier", "environnement", "ligne de commande"]

SETTING_NAMES: tuple[SettingName, ...] = (
    "data_root",
    "log_level",
    "log_format",
    "session_idle_timeout_seconds",
    "session_absolute_timeout_seconds",
)
ENVIRONMENT_NAMES: dict[str, SettingName] = {
    "SENSORIQ_DATA_ROOT": "data_root",
    "SENSORIQ_LOG_LEVEL": "log_level",
    "SENSORIQ_LOG_FORMAT": "log_format",
    "SENSORIQ_SESSION_IDLE_TIMEOUT_SECONDS": "session_idle_timeout_seconds",
    "SENSORIQ_SESSION_ABSOLUTE_TIMEOUT_SECONDS": "session_absolute_timeout_seconds",
}


class _EnvironmentOverrides(BaseSettings):
    """Validation des variables fournies explicitement par l'adaptateur."""

    model_config = SettingsConfigDict(extra="forbid")

    data_root: Path | None = None
    log_level: LogLevel | None = None
    log_format: LogFormat | None = None
    session_idle_timeout_seconds: int | None = None
    session_absolute_timeout_seconds: int | None = None

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        del cls, settings_cls, env_settings, dotenv_settings, file_secret_settings
        return (init_settings,)


@dataclass(frozen=True)
class LoadedSettings:
    """Réglages validés et provenance de chaque valeur."""

    settings: Settings
    sources: Mapping[SettingName, SettingSource]


class SettingsLoadError(Exception):
    """Erreur de lecture de configuration avec code stable et paramètres."""

    def __init__(self, code: str, parameters: dict[str, object]) -> None:
        self.code = code
        self.parameters = parameters
        super().__init__(code)


def default_data_root(platform: str | None = None) -> Path:
    """Résout le dossier de données sans le créer."""
    platform_name = platform or sys.platform
    is_windows = platform_name == "win32"
    app_name = "SensorIQ" if is_windows else "sensoriq"
    return user_data_path(
        appname=app_name,
        appauthor=False,
        roaming=is_windows,
    )


def default_config_path() -> Path:
    """Résout le fichier TOML du profil utilisateur sans le créer."""
    return (
        user_config_path(
            appname="SensorIQ",
            appauthor=False,
            roaming=True,
        )
        / "config.toml"
    )


def _read_config_file(path: Path) -> dict[str, object]:
    try:
        contents = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except tomllib.TOMLDecodeError as error:
        raise SettingsInvalidValueError(
            {
                "field": "configuration",
                "source": "fichier",
                "reason": "toml_decode_error",
            }
        ) from error
    except (OSError, UnicodeError) as error:
        raise SettingsLoadError(
            "settings.config_unreadable",
            {"path": str(path), "error_type": type(error).__name__},
        ) from error
    return contents


def _environment_overrides(
    environ: Mapping[str, str],
) -> dict[SettingName, object]:
    normalized = {name.upper(): value for name, value in environ.items()}
    unknown_names = sorted(
        name
        for name in normalized
        if name.startswith("SENSORIQ_") and name not in ENVIRONMENT_NAMES
    )
    if unknown_names:
        raise SettingsInvalidValueError(
            {
                "fields": [
                    {
                        "field": name.removeprefix("SENSORIQ_").lower(),
                        "source": "environnement",
                        "reason": "extra_forbidden",
                    }
                    for name in unknown_names
                ]
            }
        )
    raw_values = {
        setting: normalized[environment_name]
        for environment_name, setting in ENVIRONMENT_NAMES.items()
        if environment_name in normalized
    }
    try:
        parsed_values = _EnvironmentOverrides.model_validate(raw_values)
    except ValidationError as error:
        environment_sources: dict[SettingName, SettingSource] = dict.fromkeys(
            SETTING_NAMES, "environnement"
        )
        raise SettingsInvalidValueError(
            _validation_parameters(error, environment_sources)
        ) from error
    return {
        cast(SettingName, name): value
        for name, value in parsed_values.model_dump(exclude_unset=True).items()
    }


def _validation_parameters(
    error: ValidationError,
    sources: Mapping[SettingName, SettingSource],
) -> dict[str, object]:
    fields: list[dict[str, str]] = []
    for detail in error.errors():
        field_name = ".".join(str(part) for part in detail["loc"])
        source = sources.get(cast(SettingName, field_name), "fichier")
        fields.append(
            {
                "field": field_name,
                "source": source,
                "reason": detail["type"],
            }
        )
    return {"fields": fields}


def load_settings(
    cli_overrides: Mapping[str, object] | None = None,
    *,
    environ: Mapping[str, str] | None = None,
    config_path: Path | None = None,
) -> LoadedSettings:
    """Charge et valide les réglages selon la priorité documentée."""
    defaults: dict[SettingName, object] = {
        "data_root": default_data_root(),
        "log_level": "INFO",
        "log_format": "json",
        "session_idle_timeout_seconds": 1800,
        "session_absolute_timeout_seconds": 43200,
    }
    values: dict[str, object] = {
        "data_root": defaults["data_root"],
        "log_level": defaults["log_level"],
        "log_format": defaults["log_format"],
        "session_idle_timeout_seconds": defaults["session_idle_timeout_seconds"],
        "session_absolute_timeout_seconds": defaults["session_absolute_timeout_seconds"],
    }
    sources: dict[SettingName, SettingSource] = dict.fromkeys(SETTING_NAMES, "défaut")

    selected_config_path = config_path or default_config_path()
    file_values = _read_config_file(selected_config_path)
    for name, value in file_values.items():
        values[name] = value
        if name in SETTING_NAMES:
            sources[name] = "fichier"

    selected_environ = os.environ if environ is None else environ
    environment_values = _environment_overrides(selected_environ)
    for setting_name, value in environment_values.items():
        values[setting_name] = value
        sources[setting_name] = "environnement"

    selected_cli = cli_overrides or {}
    for cli_name, cli_value in selected_cli.items():
        if cli_name not in SETTING_NAMES:
            raise SettingsInvalidValueError(
                {
                    "fields": [
                        {
                            "field": cli_name,
                            "source": "ligne de commande",
                            "reason": "extra_forbidden",
                        }
                    ]
                }
            )
        setting_name = cli_name
        values[setting_name] = cli_value
        sources[setting_name] = "ligne de commande"

    try:
        settings = Settings.model_validate(values)
    except ValidationError as error:
        raise SettingsInvalidValueError(_validation_parameters(error, sources)) from error

    return LoadedSettings(settings=settings, sources=sources)
