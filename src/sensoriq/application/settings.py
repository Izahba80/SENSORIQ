"""Modèle typé des réglages de l'application, sans lecture de source externe."""

from __future__ import annotations

from pathlib import Path
from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]
LogFormat = Literal["json", "console"]


class SettingsInvalidValueError(ValueError):
    """Erreur de configuration stable, indépendante de la langue de l'interface."""

    code: ClassVar[str] = "settings.invalid_value"

    def __init__(self, parameters: dict[str, object]) -> None:
        self.parameters = parameters
        super().__init__(self.code)


class Settings(BaseModel):
    """Réglages validés ; leur chargement relève exclusivement des adaptateurs."""

    model_config = ConfigDict(extra="forbid")

    data_root: Path
    log_level: LogLevel = "INFO"
    log_format: LogFormat = "json"
    session_idle_timeout_seconds: int = Field(default=1800, gt=0, le=43200)
    session_absolute_timeout_seconds: int = Field(default=43200, gt=0, le=604800)
