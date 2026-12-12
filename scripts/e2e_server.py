"""Serveur SensorIQ isolé pour les tests navigateur Playwright."""

from __future__ import annotations

import secrets
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from uuid import uuid4

import uvicorn
from alembic import command
from alembic.config import Config

from sensoriq.adapters.metadata_store import SQLAlchemyMetadataStore
from sensoriq.api.app import create_app
from sensoriq.api.session_manager import LocalSessionManager
from sensoriq.domain.user import User

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    """Construit une application temporaire sans lancer la CLI utilisateur."""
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
            launch_token=None,
            local_owner_id=owner_id,
            web_root=web_root,
            session_idle_timeout_seconds=120,
            session_absolute_timeout_seconds=600,
        )

        async def provide_launch_token(
            scenario: Literal["default", "idle-expiry", "absolute-expiry"] = "default",
        ) -> dict[str, str]:
            """Émet une session isolée pour un scénario Playwright local."""
            launch_token = secrets.token_urlsafe(32)
            short_timeout = 8
            long_timeout = 60
            idle_timeout, absolute_timeout = {
                "default": (120, 600),
                "idle-expiry": (short_timeout, long_timeout),
                "absolute-expiry": (long_timeout, short_timeout),
            }[scenario]
            # Le worker Playwright est séquentiel : chaque scénario reçoit un gestionnaire
            # neuf. Cette réinitialisation n'existe que dans le serveur E2E éphémère.
            app.state.local_session_manager = LocalSessionManager(
                launch_token,
                idle_timeout_seconds=idle_timeout,
                absolute_timeout_seconds=absolute_timeout,
            )
            return {"token": launch_token}

        # Cette route n'existe que dans le serveur E2E lié à l'interface loopback.
        app.add_api_route(
            "/__e2e/launch-token",
            provide_launch_token,
            methods=["GET"],
            include_in_schema=False,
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
