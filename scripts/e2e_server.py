"""Serveur SensorIQ isolé pour les tests navigateur Playwright."""

from __future__ import annotations

import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import uvicorn
from alembic import command
from alembic.config import Config

from sensoriq.adapters.metadata_store import SQLAlchemyMetadataStore
from sensoriq.api.app import create_app
from sensoriq.domain.user import User

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    """Construit une application temporaire sans lancer la CLI utilisateur."""
    launch_token = os.environ.get("SENSORIQ_E2E_LAUNCH_TOKEN")
    if launch_token is None or len(launch_token) < 32:
        raise RuntimeError("SENSORIQ_E2E_LAUNCH_TOKEN must contain at least 32 characters")

    web_root = ROOT / "src" / "sensoriq" / "_web"
    if not (web_root / "index.html").is_file():
        raise RuntimeError("Production web bundle is missing; run npm run build first")

    with tempfile.TemporaryDirectory(prefix="sensoriq-playwright-") as temporary_directory:
        database_path = Path(temporary_directory) / "metadata.sqlite3"
        database_url = f"sqlite:///{database_path.as_posix()}"

        migration_config = Config(str(ROOT / "alembic.ini"))
        migration_config.attributes["database_url"] = database_url
        command.upgrade(migration_config, "head")

        store = SQLAlchemyMetadataStore.from_url(database_url)
        owner_id = uuid4()
        now = datetime.now(UTC)
        store.create_user(
            User(
                id=owner_id,
                username="local-owner",
                password_hash=None,
                state="active",
                locale="fr",
                created_at=now,
                updated_at=now,
            )
        )
        app = create_app(
            store,
            launch_token=launch_token,
            local_owner_id=owner_id,
            web_root=web_root,
            session_idle_timeout_seconds=120,
            session_absolute_timeout_seconds=600,
        )
        try:
            uvicorn.run(
                app,
                host="127.0.0.1",
                port=8000,
                log_level="warning",
                access_log=False,
            )
        finally:
            store.close()


if __name__ == "__main__":
    main()
