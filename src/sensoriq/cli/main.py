"""Point d'entrée en ligne de commande."""

from __future__ import annotations

import argparse
import json
import platform
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import TypedDict

from sensoriq import __version__
from sensoriq.adapters.settings_loader import (
    LoadedSettings,
    SettingsLoadError,
    SettingSource,
    load_settings,
)
from sensoriq.application.settings import SettingsInvalidValueError


class SettingInfo(TypedDict):
    value: str
    source: SettingSource


class InfoPayload(TypedDict):
    version: str
    python: str
    system: str
    data_root: str
    settings: dict[str, SettingInfo]


def build_parser() -> argparse.ArgumentParser:
    """Construit l'analyseur de la CLI."""
    parser = argparse.ArgumentParser(
        prog="sensoriq",
        description="SensorIQ Next : analyse de données scientifiques et instrumentales.",
    )
    parser.add_argument("--version", action="version", version=f"sensoriq {__version__}")
    commands = parser.add_subparsers(dest="command")
    info_parser = commands.add_parser("info", help="Affiche la configuration active.")
    info_parser.add_argument("--data-root", type=Path, help="Dossier de données.")
    info_parser.add_argument(
        "--log-level",
        help="Niveau de journalisation (DEBUG, INFO, WARNING, ERROR).",
    )
    info_parser.add_argument(
        "--json",
        action="store_true",
        help="Affiche les informations au format JSON.",
    )
    return parser


def _info_payload(loaded: LoadedSettings) -> InfoPayload:
    settings = loaded.settings
    return {
        "version": __version__,
        "python": platform.python_version(),
        "system": platform.system(),
        "data_root": str(settings.data_root),
        "settings": {
            "data_root": {
                "value": str(settings.data_root),
                "source": loaded.sources["data_root"],
            },
            "log_level": {
                "value": settings.log_level,
                "source": loaded.sources["log_level"],
            },
            "log_format": {
                "value": settings.log_format,
                "source": loaded.sources["log_format"],
            },
        },
    }


def _print_settings_error(error: SettingsInvalidValueError | SettingsLoadError) -> None:
    payload = {"code": error.code, "parameters": error.parameters}
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True), file=sys.stderr)


def _print_info(loaded: LoadedSettings, *, as_json: bool) -> None:
    payload = _info_payload(loaded)
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return

    print(f"SensorIQ {payload['version']}")
    print(f"Python : {payload['python']}")
    print(f"Système : {payload['system']}")
    print(f"Dossier de données : {payload['data_root']}")
    print("Réglages :")
    for name, details in payload["settings"].items():
        print(f"  {name} : {details['value']} (source : {details['source']})")


def main(argv: Sequence[str] | None = None) -> int:
    """Exécute la commande et renvoie le code de sortie."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "info":
        cli_overrides: dict[str, object] = {}
        if args.data_root is not None:
            cli_overrides["data_root"] = args.data_root
        if args.log_level is not None:
            cli_overrides["log_level"] = args.log_level
        try:
            loaded = load_settings(cli_overrides)
        except (SettingsInvalidValueError, SettingsLoadError) as error:
            _print_settings_error(error)
            return 2
        _print_info(loaded, as_json=args.json)
        return 0

    parser.print_help()
    return 0
