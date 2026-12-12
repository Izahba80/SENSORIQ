"""Serveur SensorIQ isolé pour les tests navigateur Playwright."""

from __future__ import annotations

import hashlib
import os
import secrets
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import uvicorn
from alembic import command
from alembic.config import Config
from fastapi import Request
from fastapi.responses import JSONResponse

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

        async def diagnose_launch_token(request: Request) -> JSONResponse:
            """Expose uniquement des booléens au harness E2E local."""
            payload = await request.json()
            provided_token = payload.get("token") if isinstance(payload, dict) else None
            server_digest = hashlib.sha256(launch_token.encode("ascii")).hexdigest()
            provided_digest = (
                hashlib.sha256(provided_token.encode("ascii")).hexdigest()
                if isinstance(provided_token, str) and provided_token.isascii()
                else ""
            )
            manager = app.state.local_session_manager
            manager_digest = manager._launch_token_digest or ""
            return JSONResponse(
                {
                    "provided_token_matches_server": secrets.compare_digest(
                        provided_digest, server_digest
                    ),
                    "manager_token_matches_server": secrets.compare_digest(
                        manager_digest, server_digest
                    ),
                    "token_already_consumed": manager._launch_token_consumed,
                }
            )

        # Route réservée à ce serveur éphémère de tests, jamais à l'application livrée.
        app.add_api_route(
            "/__e2e/diagnostics/launch-token",
            diagnose_launch_token,
            methods=["POST"],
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
