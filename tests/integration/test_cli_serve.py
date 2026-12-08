"""Vérification de la composition locale et de la migration au démarrage."""

from __future__ import annotations

from pathlib import Path
from uuid import UUID

import pytest
from fastapi import FastAPI
from sqlalchemy import URL, inspect

from sensoriq.adapters.metadata_store import SQLAlchemyMetadataStore, make_engine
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
    server_calls: list[tuple[FastAPI, str | None, dict[str, object]]] = []

    def fake_run(app: FastAPI, bootstrap_url: str | None, **options: object) -> None:
        server_calls.append((app, bootstrap_url, options))

    monkeypatch.setattr("sensoriq.cli.main._run_server", fake_run)

    assert main(["serve", "--data-root", str(data_root)]) == 0

    app, bootstrap_url, server_options = server_calls[0]
    assert app.openapi_url == "/openapi.json"
    assert server_options["host"] == "127.0.0.1"
    assert server_options["port"] == 8000
    first_token = app.state.launch_token
    expected_bootstrap_url = (
        f"http://127.0.0.1:8000/#launch={first_token}" if app.state.web_available else None
    )
    assert bootstrap_url == expected_bootstrap_url
    local_owner_id = app.state.local_owner_id
    assert isinstance(first_token, str)
    assert isinstance(local_owner_id, UUID)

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

    store = SQLAlchemyMetadataStore.from_url(database_url)
    try:
        owner = store.get_user_by_username("local-owner")
        assert owner is not None
        assert owner.id == local_owner_id
    finally:
        store.close()

    assert main(["serve", "--data-root", str(data_root)]) == 0
    second_app, _, _ = server_calls[1]
    assert second_app.state.launch_token != first_token
    assert second_app.state.local_owner_id == local_owner_id
