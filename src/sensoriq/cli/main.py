"""Point d'entrée en ligne de commande."""

from __future__ import annotations

import argparse
import asyncio
import json
import platform
import secrets
import sys
import webbrowser
from collections.abc import Sequence
from datetime import UTC, datetime
from importlib.resources import files
from pathlib import Path
from typing import TypedDict

import uvicorn
from alembic import command
from alembic.config import Config
from alembic.util.exc import CommandError
from fastapi import FastAPI
from sqlalchemy import URL
from sqlalchemy.exc import SQLAlchemyError

from sensoriq import __version__
from sensoriq.adapters.logging import configure_logging
from sensoriq.adapters.metadata_store import SQLAlchemyMetadataStore
from sensoriq.adapters.settings_loader import (
    LoadedSettings,
    SettingsLoadError,
    SettingSource,
    load_settings,
)
from sensoriq.api.app import create_app
from sensoriq.application.identifiers import new_id
from sensoriq.application.settings import SettingsInvalidValueError
from sensoriq.domain.user import User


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
    serve_parser = commands.add_parser("serve", help="Démarre l'API sur la machine locale.")
    serve_parser.add_argument("--data-root", type=Path, help="Dossier de données.")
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
            "session_idle_timeout_seconds": {
                "value": str(settings.session_idle_timeout_seconds),
                "source": loaded.sources["session_idle_timeout_seconds"],
            },
            "session_absolute_timeout_seconds": {
                "value": str(settings.session_absolute_timeout_seconds),
                "source": loaded.sources["session_absolute_timeout_seconds"],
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


def _ensure_local_owner(metadata_store: SQLAlchemyMetadataStore) -> User:
    owner = metadata_store.get_user_by_username("local-owner")
    if owner is not None:
        return owner

    now = datetime.now(UTC)
    owner = User(
        id=new_id(),
        username="local-owner",
        password_hash=None,
        state="active",
        locale="fr",
        created_at=now,
        updated_at=now,
    )
    metadata_store.create_user(owner)
    return owner


async def _serve_until_stopped(
    server: uvicorn.Server,
    bootstrap_url: str | None,
) -> str | None:
    server_task = asyncio.create_task(server.serve())
    while not server.started and not server_task.done():
        await asyncio.sleep(0.05)
    if server_task.done():
        try:
            await server_task
        except Exception:
            return "server.startup_failed"
        return "server.startup_failed"

    if bootstrap_url is not None:
        try:
            browser_opened = webbrowser.open(bootstrap_url)
        except Exception:
            server.should_exit = True
            await server_task
            return "server.browser_open_failed"
        if not browser_opened:
            server.should_exit = True
            await server_task
            return "server.browser_open_failed"

    await server_task
    return None


def _run_server(
    app: FastAPI,
    bootstrap_url: str | None,
    *,
    host: str,
    port: int,
) -> str | None:
    config = uvicorn.Config(app, host=host, port=port, log_config=None)
    return asyncio.run(_serve_until_stopped(uvicorn.Server(config), bootstrap_url))


def _serve(data_root: Path | None) -> int:
    cli_overrides: dict[str, object] = {}
    if data_root is not None:
        cli_overrides["data_root"] = data_root
    try:
        loaded = load_settings(cli_overrides)
    except (SettingsInvalidValueError, SettingsLoadError) as error:
        _print_settings_error(error)
        return 2

    configure_logging(loaded.settings.log_level, loaded.settings.log_format)
    database_path = loaded.settings.data_root / "meta.db"
    database_url = URL.create(
        "sqlite",
        database=str(database_path),
    ).render_as_string(hide_password=False)
    try:
        loaded.settings.data_root.mkdir(parents=True, exist_ok=True)
        migration_config = Config()
        script_location = str(files("migrations")).replace("%", "%%")
        migration_config.set_main_option("script_location", script_location)
        migration_config.attributes["database_url"] = database_url
        command.upgrade(migration_config, "head")
        metadata_store = SQLAlchemyMetadataStore.from_url(database_url)
    except (OSError, CommandError, SQLAlchemyError) as error:
        _print_settings_error(
            SettingsLoadError(
                "server.startup_failed",
                {"error_type": type(error).__name__},
            )
        )
        return 2

    try:
        local_owner = _ensure_local_owner(metadata_store)
        launch_token = secrets.token_urlsafe(32)
    except SQLAlchemyError as error:
        metadata_store.close()
        _print_settings_error(
            SettingsLoadError(
                "server.startup_failed",
                {"error_type": type(error).__name__},
            )
        )
        return 2

    app = create_app(
        metadata_store,
        launch_token=launch_token,
        local_owner_id=local_owner.id,
        session_idle_timeout_seconds=loaded.settings.session_idle_timeout_seconds,
        session_absolute_timeout_seconds=loaded.settings.session_absolute_timeout_seconds,
    )
    bootstrap_url = (
        f"http://127.0.0.1:8000/#launch={launch_token}" if app.state.web_available else None
    )
    try:
        startup_error = _run_server(
            app,
            bootstrap_url,
            host="127.0.0.1",
            port=8000,
        )
    finally:
        metadata_store.close()
    if startup_error is not None:
        _print_settings_error(SettingsLoadError(startup_error, {}))
        return 2
    return 0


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

    if args.command == "serve":
        return _serve(args.data_root)

    parser.print_help()
    return 0
