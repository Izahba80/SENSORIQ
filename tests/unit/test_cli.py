"""Tests de la ligne de commande."""

import asyncio
import hashlib
import json
import webbrowser
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import pytest
import uvicorn
from alembic.config import Config
from alembic.util.exc import CommandError
from fastapi import FastAPI
from sqlalchemy.exc import SQLAlchemyError

import sensoriq
from sensoriq.adapters.settings_loader import SettingsLoadError
from sensoriq.cli.main import _serve_until_stopped, main


def test_version_flag_prints_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--version"])
    assert excinfo.value.code == 0
    assert capsys.readouterr().out.strip() == f"sensoriq {sensoriq.__version__}"


def test_without_arguments_prints_help(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([]) == 0
    assert "usage: sensoriq" in capsys.readouterr().out


def test_info_json_reports_resolved_settings_and_sources(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    config_path = tmp_path / "absent.toml"
    monkeypatch.setattr(
        "sensoriq.adapters.settings_loader.default_config_path",
        lambda: config_path,
    )

    assert main(["info", "--json", "--data-root", str(config_path.parent)]) == 0

    result = json.loads(capsys.readouterr().out)
    assert result["version"] == sensoriq.__version__
    assert result["data_root"] == str(config_path.parent)
    assert result["settings"]["data_root"]["source"] == "ligne de commande"
    assert result["settings"]["log_level"] == {
        "value": "INFO",
        "source": "défaut",
    }


def test_info_text_output_includes_settings_and_sources(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(
        "sensoriq.adapters.settings_loader.default_config_path",
        lambda: tmp_path / "absent.toml",
    )

    assert main(["info"]) == 0

    output = capsys.readouterr().out
    assert "Dossier de données :" in output
    assert "log_level : INFO (source : défaut)" in output


def test_invalid_info_option_returns_code_two_with_stable_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(
        "sensoriq.adapters.settings_loader.default_config_path",
        lambda: tmp_path / "absent.toml",
    )

    assert main(["info", "--log-level", "TRACE"]) == 2

    error = json.loads(capsys.readouterr().err)
    assert error["code"] == "settings.invalid_value"


def test_serve_migrates_metadata_and_binds_only_to_loopback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config_path = tmp_path / "absent.toml"
    monkeypatch.setattr(
        "sensoriq.adapters.settings_loader.default_config_path",
        lambda: config_path,
    )
    monkeypatch.setattr("sensoriq.cli.main.configure_logging", lambda *_args: None)
    migration_configs: list[Config] = []
    running_apps: list[FastAPI] = []
    bootstrap_urls: list[str | None] = []
    server_options: list[dict[str, object]] = []

    def fake_upgrade(config: Config, revision: str) -> None:
        assert revision == "head"
        migration_configs.append(config)

    def fake_run(app: FastAPI, bootstrap_url: str | None, **options: object) -> None:
        running_apps.append(app)
        bootstrap_urls.append(bootstrap_url)
        server_options.append(options)

    monkeypatch.setattr("sensoriq.cli.main.command.upgrade", fake_upgrade)
    monkeypatch.setattr("sensoriq.cli.main._run_server", fake_run)
    monkeypatch.setattr(
        "sensoriq.cli.main._ensure_local_owner",
        lambda _store: SimpleNamespace(id=UUID("00000000-0000-7000-8000-000000000001")),
    )

    assert main(["serve", "--data-root", str(tmp_path / "data")]) == 0

    assert str(migration_configs[0].attributes["database_url"]).endswith("meta.db")
    assert running_apps[0].openapi_url == "/openapi.json"
    if running_apps[0].state.web_available:
        assert bootstrap_urls[0] is not None
        bootstrap_token = bootstrap_urls[0].rsplit("=", 1)[1]
        assert (
            hashlib.sha256(bootstrap_token.encode("ascii")).hexdigest()
            == running_apps[0].state.local_session_manager._launch_token_digest
        )
    else:
        assert bootstrap_urls[0] is None
    assert server_options[0] == {
        "host": "127.0.0.1",
        "port": 8000,
    }


def test_serve_opens_browser_after_server_startup(monkeypatch: pytest.MonkeyPatch) -> None:
    server = uvicorn.Server(uvicorn.Config(FastAPI(), host="127.0.0.1", port=0))
    opened_urls: list[str] = []

    async def fake_serve() -> None:
        server.started = True
        while not server.should_exit:
            await asyncio.sleep(0.001)

    def fake_open(url: str) -> bool:
        assert server.started
        opened_urls.append(url)
        server.should_exit = True
        return True

    monkeypatch.setattr(server, "serve", fake_serve)
    monkeypatch.setattr("sensoriq.cli.main.webbrowser.open", fake_open)
    bootstrap_url = "http://127.0.0.1:8000/#launch=token-for-test"

    result = asyncio.run(_serve_until_stopped(server, bootstrap_url))

    assert result is None
    assert opened_urls == [bootstrap_url]


def test_serve_reports_startup_failure_when_server_exits_early(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server = uvicorn.Server(uvicorn.Config(FastAPI(), host="127.0.0.1", port=0))

    async def fake_serve() -> None:
        return None

    monkeypatch.setattr(server, "serve", fake_serve)

    result = asyncio.run(_serve_until_stopped(server, None))

    assert result == "server.startup_failed"


def test_serve_reports_startup_exception_with_stable_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server = uvicorn.Server(uvicorn.Config(FastAPI(), host="127.0.0.1", port=0))

    async def fake_serve() -> None:
        raise OSError("address already in use")

    monkeypatch.setattr(server, "serve", fake_serve)

    result = asyncio.run(_serve_until_stopped(server, None))

    assert result == "server.startup_failed"


def test_serve_reports_browser_open_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    server = uvicorn.Server(uvicorn.Config(FastAPI(), host="127.0.0.1", port=0))

    async def fake_serve() -> None:
        server.started = True
        while not server.should_exit:
            await asyncio.sleep(0.001)

    monkeypatch.setattr(server, "serve", fake_serve)
    monkeypatch.setattr("sensoriq.cli.main.webbrowser.open", lambda _url: False)

    result = asyncio.run(
        _serve_until_stopped(server, "http://127.0.0.1:8000/#launch=token-for-test")
    )

    assert result == "server.browser_open_failed"
    assert server.should_exit


def test_serve_reports_browser_open_exception(monkeypatch: pytest.MonkeyPatch) -> None:
    server = uvicorn.Server(uvicorn.Config(FastAPI(), host="127.0.0.1", port=0))

    async def fake_serve() -> None:
        server.started = True
        while not server.should_exit:
            await asyncio.sleep(0.001)

    def fail_to_open(_url: str) -> bool:
        raise webbrowser.Error("browser unavailable")

    monkeypatch.setattr(server, "serve", fake_serve)
    monkeypatch.setattr("sensoriq.cli.main.webbrowser.open", fail_to_open)

    result = asyncio.run(
        _serve_until_stopped(server, "http://127.0.0.1:8000/#launch=token-for-test")
    )

    assert result == "server.browser_open_failed"
    assert server.should_exit


def test_serve_reports_settings_load_error_without_starting_server(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def fail_to_load(_overrides: dict[str, object]) -> None:
        raise SettingsLoadError("settings.config_unreadable", {"error_type": "PermissionError"})

    monkeypatch.setattr("sensoriq.cli.main.load_settings", fail_to_load)

    assert main(["serve"]) == 2

    error = json.loads(capsys.readouterr().err)
    assert error == {
        "code": "settings.config_unreadable",
        "parameters": {"error_type": "PermissionError"},
    }


def test_serve_closes_store_when_local_owner_initialization_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(
        "sensoriq.adapters.settings_loader.default_config_path",
        lambda: tmp_path / "absent.toml",
    )
    monkeypatch.setattr("sensoriq.cli.main.configure_logging", lambda *_args: None)
    monkeypatch.setattr("sensoriq.cli.main.command.upgrade", lambda *_args: None)
    closed: list[bool] = []
    store = SimpleNamespace(close=lambda: closed.append(True))
    monkeypatch.setattr(
        "sensoriq.cli.main.SQLAlchemyMetadataStore.from_url",
        lambda *_args, **_kwargs: store,
    )

    def fail_to_initialize_owner(_store: object) -> None:
        raise SQLAlchemyError("sensitive database diagnostic")

    monkeypatch.setattr("sensoriq.cli.main._ensure_local_owner", fail_to_initialize_owner)

    assert main(["serve", "--data-root", str(tmp_path / "data")]) == 2

    assert closed == [True]
    error = json.loads(capsys.readouterr().err)
    assert error == {
        "code": "server.startup_failed",
        "parameters": {"error_type": "SQLAlchemyError"},
    }


def test_serve_closes_store_when_server_reports_startup_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(
        "sensoriq.adapters.settings_loader.default_config_path",
        lambda: tmp_path / "absent.toml",
    )
    monkeypatch.setattr("sensoriq.cli.main.configure_logging", lambda *_args: None)
    monkeypatch.setattr("sensoriq.cli.main.command.upgrade", lambda *_args: None)
    closed: list[bool] = []
    store = SimpleNamespace(close=lambda: closed.append(True))
    monkeypatch.setattr(
        "sensoriq.cli.main.SQLAlchemyMetadataStore.from_url",
        lambda *_args, **_kwargs: store,
    )
    monkeypatch.setattr(
        "sensoriq.cli.main._ensure_local_owner",
        lambda _store: SimpleNamespace(id=UUID("00000000-0000-7000-8000-000000000001")),
    )
    monkeypatch.setattr(
        "sensoriq.cli.main._run_server",
        lambda *_args, **_kwargs: "server.startup_failed",
    )

    assert main(["serve", "--data-root", str(tmp_path / "data")]) == 2

    assert closed == [True]
    error = json.loads(capsys.readouterr().err)
    assert error == {"code": "server.startup_failed", "parameters": {}}



def test_serve_reports_migration_failure_without_creating_metadata_store(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(
        "sensoriq.adapters.settings_loader.default_config_path",
        lambda: tmp_path / "absent.toml",
    )
    monkeypatch.setattr("sensoriq.cli.main.configure_logging", lambda *_args: None)

    def fail_migration(*_args: object) -> None:
        raise CommandError("sensitive migration diagnostic")

    def unexpected_store_creation(*_args: object, **_kwargs: object) -> None:
        pytest.fail("Le store ne doit pas être créé si la migration échoue.")

    monkeypatch.setattr("sensoriq.cli.main.command.upgrade", fail_migration)
    monkeypatch.setattr(
        "sensoriq.cli.main.SQLAlchemyMetadataStore.from_url",
        unexpected_store_creation,
    )

    assert main(["serve", "--data-root", str(tmp_path / "data")]) == 2

    error = json.loads(capsys.readouterr().err)
    assert error == {
        "code": "server.startup_failed",
        "parameters": {"error_type": "CommandError"},
    }
