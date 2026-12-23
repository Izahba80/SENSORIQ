"""Point d'entrée en ligne de commande."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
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
from sensoriq.execution.generation_state import (
    GenerationRecord,
    GenerationStateError,
    GenerationStateStore,
    default_generation_state_path,
)
from sensoriq.execution.supervisor_identity import SupervisorIdentity, new_generation_id
from sensoriq.execution.systemd_supervisor_launcher import SystemdSupervisorLauncher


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

    supervisor_parser = commands.add_parser(
        "supervisor",
        help="Gère explicitement le cycle de vie du daemon d'exécution Linux/systemd.",
    )
    supervisor_commands = supervisor_parser.add_subparsers(dest="supervisor_command")

    start_parser = supervisor_commands.add_parser(
        "start",
        help="Démarre une génération Supervisor ou se reconnecte à celle déjà active.",
    )
    start_parser.add_argument("--data-root", type=Path, help="Dossier de données configuré.")
    start_parser.add_argument("--db", type=Path, help="Base SQLite de la file d'exécution.")
    start_parser.add_argument("--workdir", type=Path, help="Dossier de travail des workers.")
    start_parser.add_argument("--runtime-dir", type=Path, help="Répertoire runtime privé.")
    start_parser.add_argument("--sample-ms", type=int, default=100)
    start_parser.add_argument("--mem-limit-mb", type=int)
    start_parser.add_argument("--watch-deaths", action="store_true")
    start_parser.add_argument("--synchronous", default="NORMAL")
    start_parser.add_argument("--memory-budget-bytes", type=int)
    start_parser.add_argument("--memory-max-heavy", type=int, default=2)
    start_parser.add_argument("--worker-backend", choices=("popen", "systemd"), default="popen")
    start_parser.add_argument("--systemd-worker-memory-max-bytes", type=int)
    start_parser.add_argument("--state-db", type=Path, help=argparse.SUPPRESS)
    start_parser.add_argument("--json", action="store_true", help="Sortie JSON.")

    status_parser = supervisor_commands.add_parser(
        "status",
        help="Affiche l'état de la génération enregistrée et vérifie son identité.",
    )
    status_parser.add_argument("--state-db", type=Path, help=argparse.SUPPRESS)
    status_parser.add_argument("--json", action="store_true", help="Sortie JSON.")

    stop_parser = supervisor_commands.add_parser(
        "stop",
        help="Arrête la génération enregistrée et vérifie la vidange de son cgroup.",
    )
    stop_parser.add_argument("--state-db", type=Path, help=argparse.SUPPRESS)
    stop_parser.add_argument("--json", action="store_true", help="Sortie JSON.")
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
        await server_task
        return "server.startup_failed"

    if bootstrap_url is not None and not webbrowser.open(bootstrap_url):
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

    if args.command == "supervisor":
        if args.supervisor_command == "start":
            return _supervisor_start(args)
        if args.supervisor_command == "status":
            return _supervisor_status(args)
        if args.supervisor_command == "stop":
            return _supervisor_stop(args)
        parser.print_help()
        return 0

    parser.print_help()
    return 0


def _print_supervisor_result(payload: dict[str, object], *, as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return
    print(f"Supervisor : {payload.get('phase', payload.get('state', 'inconnu'))}")
    for key, value in payload.items():
        if key not in {"phase", "state"}:
            print(f"  {key} : {value}")


def _print_supervisor_error(code: str, message: str, *, as_json: bool) -> int:
    _print_supervisor_result(
        {"state": "error", "code": code, "message": message},
        as_json=as_json,
    )
    return 2


def _supervisor_store(args: argparse.Namespace) -> GenerationStateStore:
    return GenerationStateStore(args.state_db or default_generation_state_path())


def _verify_persisted_supervisor_identity(
    record: GenerationRecord,
    identity: SupervisorIdentity,
) -> None:
    """Reject a daemon whose kernel/systemd identity differs from durable state."""
    if record.main_pid is None and record.control_group is None:
        if record.phase in {"starting", "stopping"}:
            return
        raise GenerationStateError("identité persistée absente pour une génération active")
    if record.main_pid is None or record.control_group is None:
        raise GenerationStateError("identité persistée du Supervisor incomplète")
    if record.phase == "starting":
        raise GenerationStateError(
            "une génération en démarrage ne doit pas avoir d'identité active"
        )
    if (
        record.main_pid != identity.main_pid
        or record.control_group != identity.control_group
    ):
        raise GenerationStateError(
            "l'identité systemd observée ne correspond pas à l'identité persistée"
        )


def _supervisor_start(args: argparse.Namespace) -> int:
    if not sys.platform.startswith("linux"):
        return _print_supervisor_error(
            "execution.systemd_linux_only",
            "La gestion du daemon Supervisor systemd nécessite Linux et systemd utilisateur.",
            as_json=args.json,
        )

    try:
        store = _supervisor_store(args)
        current = store.get()
        launcher = SystemdSupervisorLauncher()

        # Reconnect to a durable generation before consulting the current shell.
        # The runtime directory belongs to the stored generation, not the new shell.
        if current is not None and current.phase != "stopped":
            try:
                handle = launcher.connect(
                    current.generation_id,
                    runtime_dir=current.runtime_dir,
                )
                _verify_persisted_supervisor_identity(current, handle.identity)
                response = handle.call("status")
                if response.error is not None:
                    raise RuntimeError(f"status RPC refusé ({response.error.code})")
                if current.phase != "stopping":
                    store.mark_running(
                        current.generation_id,
                        main_pid=handle.identity.main_pid,
                        control_group=handle.identity.control_group,
                    )
                phase = "stopping" if current.phase == "stopping" else "running"
                _print_supervisor_result(
                    {
                        "phase": phase,
                        "generation_id": current.generation_id,
                        "already_running": True,
                        "supervisor": response.result,
                    },
                    as_json=args.json,
                )
                return 0 if phase == "running" else 2
            except Exception as error:
                return _print_supervisor_error(
                    "execution.generation_unresolved",
                    "La génération enregistrée n'est pas joignable; exécuter status/stop "
                    f"avant tout nouveau démarrage ({type(error).__name__}).",
                    as_json=args.json,
                )

        cli_overrides: dict[str, object] = {}
        if args.data_root is not None:
            cli_overrides["data_root"] = args.data_root
        try:
            loaded = load_settings(cli_overrides)
        except (SettingsInvalidValueError, SettingsLoadError) as error:
            _print_settings_error(error)
            return 2

        data_root = loaded.settings.data_root
        database = Path(args.db or data_root / "execution.db").expanduser().absolute()
        workdir = Path(args.workdir or data_root / "execution").expanduser().absolute()
        runtime_value = args.runtime_dir or os.environ.get("XDG_RUNTIME_DIR")
        if runtime_value is None or not str(runtime_value):
            return _print_supervisor_error(
                "execution.runtime_directory_required",
                "XDG_RUNTIME_DIR doit désigner le répertoire runtime privé de la session.",
                as_json=args.json,
            )
        runtime_dir = Path(runtime_value).expanduser().absolute()
        generation_id = new_generation_id()

        # Validate every local prerequisite before writing the durable starting state.
        launcher.validate_start_options(
            runtime_dir=runtime_dir,
            sample_ms=args.sample_ms,
            mem_limit_mb=args.mem_limit_mb,
            memory_budget_bytes=args.memory_budget_bytes,
            memory_max_heavy=args.memory_max_heavy,
            worker_backend_mode=args.worker_backend,
            systemd_worker_memory_max_bytes=args.systemd_worker_memory_max_bytes,
        )
        database.parent.mkdir(parents=True, exist_ok=True)
        workdir.mkdir(parents=True, exist_ok=True)

        store.reserve_start(
            generation_id,
            runtime_dir=runtime_dir,
            database_path=database,
            workdir=workdir,
        )
        handle = launcher.start(
            generation_id=generation_id,
            db=database,
            workdir=workdir,
            runtime_dir=runtime_dir,
            sample_ms=args.sample_ms,
            mem_limit_mb=args.mem_limit_mb,
            watch_deaths=args.watch_deaths,
            synchronous=args.synchronous,
            memory_budget_bytes=args.memory_budget_bytes,
            memory_max_heavy=args.memory_max_heavy,
            worker_backend_mode=args.worker_backend,
            systemd_worker_memory_max_bytes=args.systemd_worker_memory_max_bytes,
        )
        store.mark_running(
            generation_id,
            main_pid=handle.identity.main_pid,
            control_group=handle.identity.control_group,
        )
        _print_supervisor_result(
            {
                "phase": "running",
                "generation_id": generation_id,
                "unit_name": handle.unit_name,
                "main_pid": handle.identity.main_pid,
                "control_group": handle.identity.control_group,
                "database_path": str(database),
                "workdir": str(workdir),
            },
            as_json=args.json,
        )
        return 0
    except (GenerationStateError, OSError, ValueError, RuntimeError) as error:
        return _print_supervisor_error(
            "execution.supervisor_start_failed",
            f"Démarrage non confirmé ({type(error).__name__}): {error}",
            as_json=args.json,
        )



def _supervisor_status(args: argparse.Namespace) -> int:
    if not sys.platform.startswith("linux"):
        return _print_supervisor_error(
            "execution.systemd_linux_only",
            "La gestion du daemon Supervisor systemd nécessite Linux et systemd utilisateur.",
            as_json=args.json,
        )
    try:
        store = _supervisor_store(args)
        record = store.get()
        if record is None:
            _print_supervisor_result(
                {"phase": "stopped", "generation_id": None, "reachable": False},
                as_json=args.json,
            )
            return 0
        if record.phase == "stopped":
            _print_supervisor_result(
                {
                    "phase": "stopped",
                    "generation_id": record.generation_id,
                    "reachable": False,
                    "updated_at": record.updated_at,
                },
                as_json=args.json,
            )
            return 0

        launcher = SystemdSupervisorLauncher()
        handle = launcher.connect(record.generation_id, runtime_dir=record.runtime_dir)
        _verify_persisted_supervisor_identity(record, handle.identity)
        response = handle.call("status")
        if response.error is not None:
            raise RuntimeError(f"status RPC refusé ({response.error.code})")
        if record.phase != "stopping":
            store.mark_running(
                record.generation_id,
                main_pid=handle.identity.main_pid,
                control_group=handle.identity.control_group,
            )
        phase = "stopping" if record.phase == "stopping" else "running"
        _print_supervisor_result(
            {
                "phase": phase,
                "generation_id": record.generation_id,
                "reachable": True,
                "main_pid": handle.identity.main_pid,
                "control_group": handle.identity.control_group,
                "supervisor": response.result,
            },
            as_json=args.json,
        )
        return 0
    except (GenerationStateError, OSError, ValueError, RuntimeError) as error:
        return _print_supervisor_error(
            "execution.supervisor_status_unavailable",
            f"État du Supervisor non confirmé ({type(error).__name__}): {error}",
            as_json=args.json,
        )


def _supervisor_stop(args: argparse.Namespace) -> int:
    if not sys.platform.startswith("linux"):
        return _print_supervisor_error(
            "execution.systemd_linux_only",
            "La gestion du daemon Supervisor systemd nécessite Linux et systemd utilisateur.",
            as_json=args.json,
        )
    try:
        store = _supervisor_store(args)
        record = store.get()
        if record is None or record.phase == "stopped":
            _print_supervisor_result(
                {
                    "phase": "stopped",
                    "generation_id": None if record is None else record.generation_id,
                    "already_stopped": True,
                },
                as_json=args.json,
            )
            return 0

        store.mark_stopping(record.generation_id)
        launcher = SystemdSupervisorLauncher()
        try:
            handle = launcher.connect(
                record.generation_id,
                runtime_dir=record.runtime_dir,
            )
        except Exception:
            launcher.stop_generation(
                record.generation_id,
                expected_control_group=record.control_group,
            )
            stop_method = "systemd_verified_fallback"
        else:
            _verify_persisted_supervisor_identity(record, handle.identity)
            handle.stop()
            stop_method = "authenticated_rpc"

        store.mark_stopped(record.generation_id)
        _print_supervisor_result(
            {
                "phase": "stopped",
                "generation_id": record.generation_id,
                "stop_method": stop_method,
                "cgroup_empty_confirmed": True,
            },
            as_json=args.json,
        )
        return 0
    except (GenerationStateError, OSError, ValueError, RuntimeError) as error:
        return _print_supervisor_error(
            "execution.supervisor_stop_unconfirmed",
            (
                f"Arrêt non confirmé; l'état est conservé pour reprise "
                f"({type(error).__name__}): {error}"
            ),
            as_json=args.json,
        )
