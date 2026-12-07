"""Vérification de la composition locale et de la migration au démarrage."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from sqlalchemy import URL, inspect

from sensoriq.adapters.metadata_store import make_engine
from sensoriq.cli.main import main

pytestmark = pytest.mark.integration


def test_serve_runs_migrations_before_starting_loopback_server(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config_path = tmp_path / "absent.toml"
    data_root = tmp_path / "data"
    monkeypatch.setattr(
        "sensoriq.adapters.settings_loader.default_config_path",
        lambda: config_path,
    )
    monkeypatch.delenv("SENSORIQ_TEST_POSTGRES_URL", raising=False)
    monkeypatch.setattr("sensoriq.cli.main.configure_logging", lambda *_args: None)
    server_calls: list[tuple[FastAPI, dict[str, object]]] = []

    def fake_run(app: FastAPI, **options: object) -> None:
        server_calls.append((app, options))

    monkeypatch.setattr("sensoriq.cli.main.uvicorn.run", fake_run)

    assert main(["serve", "--data-root", str(data_root)]) == 0

    app, server_options = server_calls[0]
    assert app.openapi_url == "/openapi.json"
    assert server_options["host"] == "127.0.0.1"
    assert server_options["port"] == 8000

    database_url = URL.create(
        "sqlite",
        database=str(data_root / "meta.db"),
    ).render_as_string(hide_password=False)
    engine = make_engine(database_url)
    try:
        assert {
            "alembic_version",
            "app_user",
            "workspace",
            "audit_event",
        }.issubset(inspect(engine).get_table_names())
    finally:
        engine.dispose()
