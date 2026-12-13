"""Vérifie la roue et la distribution source SensorIQ dans un environnement isolé."""

import os
import subprocess
import tarfile
import tempfile
import venv

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _run(command: list[str], *, cwd: str) -> None:
    # Commands use fixed arguments and paths created by this script, never user input.
    subprocess.run(command, cwd=cwd, check=True)  # noqa: S603


def main() -> int:
    distribution_dir = os.path.join(ROOT, "dist")
    wheels = sorted(
        os.path.join(distribution_dir, name)
        for name in os.listdir(distribution_dir)
        if name.startswith("sensoriq-") and name.endswith(".whl")
    )
    if len(wheels) != 1:
        raise RuntimeError(
            f"Une seule roue SensorIQ est attendue dans dist/, trouvé : {len(wheels)}"
        )

    sdists = sorted(
        os.path.join(distribution_dir, name)
        for name in os.listdir(distribution_dir)
        if name.startswith("sensoriq-") and name.endswith(".tar.gz")
    )
    if len(sdists) != 1:
        raise RuntimeError(
            f"Une seule distribution source SensorIQ est attendue "
            f"dans dist/, trouvé : {len(sdists)}"
        )

    with tarfile.open(sdists[0], mode="r:gz") as archive:
        source_files = {
            member.name.rstrip("/") for member in archive.getmembers() if member.isfile()
        }
    required_source_files = (
        "pyproject.toml",
        "src/sensoriq/_web/index.html",
        "migrations/versions/0001_metadata.py",
    )
    missing_source_files = [
        suffix
        for suffix in required_source_files
        if not any(path.endswith(suffix) for path in source_files)
    ]
    source_assets = [path for path in source_files if "/src/sensoriq/_web/assets/" in path]
    if missing_source_files or not any(path.endswith(".js") for path in source_assets):
        raise RuntimeError(
            "La distribution source est incomplète : "
            f"fichiers manquants={missing_source_files}, "
            f"bundle JavaScript présent={any(path.endswith('.js') for path in source_assets)}"
        )
    if not any(path.endswith(".css") for path in source_assets):
        raise RuntimeError("La distribution source ne contient aucun bundle CSS.")

    with tempfile.TemporaryDirectory(prefix="sensoriq-wheel-smoke-") as temporary:
        environment = os.path.join(temporary, "venv")
        venv.EnvBuilder(with_pip=True).create(environment)
        scripts = os.path.join(environment, "Scripts" if os.name == "nt" else "bin")
        python = os.path.join(scripts, "python.exe" if os.name == "nt" else "python")
        executable = os.path.join(scripts, "sensoriq.exe" if os.name == "nt" else "sensoriq")

        _run(
            [
                python,
                "-m",
                "pip",
                "install",
                "--disable-pip-version-check",
                wheels[0],
            ],
            cwd=temporary,
        )
        _run([executable, "--version"], cwd=temporary)

        smoke = r"""
from importlib.resources import files
from pathlib import Path
from tempfile import TemporaryDirectory

from alembic import command
from alembic.config import Config
from sqlalchemy import URL, create_engine, inspect

from sensoriq.adapters.metadata_store import SQLAlchemyMetadataStore
from sensoriq.api.app import create_app

migration_root = files("migrations")
assert migration_root.joinpath("versions", "0001_metadata.py").is_file()
assert files("sensoriq").joinpath("_web", "index.html").is_file()

with TemporaryDirectory(prefix="sensoriq-installed-migration-") as temporary:
    database = Path(temporary) / "metadata.db"
    database_url = URL.create("sqlite", database=str(database)).render_as_string(
        hide_password=False
    )
    config = Config()
    config.set_main_option("script_location", str(migration_root))
    config.attributes["database_url"] = database_url
    command.upgrade(config, "head")

    engine = create_engine(database_url)
    try:
        with engine.connect() as connection:
            tables = inspect(connection).get_table_names()
        assert {"app_user", "workspace", "audit_event", "alembic_version"} <= set(tables)
    finally:
        engine.dispose()

    store = SQLAlchemyMetadataStore.from_url(database_url)
    try:
        app = create_app(store)
        assert app.state.web_available
        route_paths = {getattr(route, "path", None) for route in app.routes}
        assert "/" in route_paths
        assert "/assets" in route_paths

        assets_root = files("sensoriq").joinpath("_web", "assets")
        assert assets_root.is_dir()
        asset_names = {
            asset.name for asset in assets_root.iterdir() if asset.is_file()
        }
        assert any(name.endswith(".js") for name in asset_names)
        assert any(name.endswith(".css") for name in asset_names)
    finally:
        store.close()

print(
    "Package smoke test passed: source archive, wheel, CLI, web assets, "
    "app routes and Alembic migration."
)
"""
        _run([python, "-c", smoke], cwd=temporary)

        # Reuse installed runtime dependencies while exercising pip's isolated sdist build.
        _run([python, "-m", "pip", "uninstall", "--yes", "sensoriq"], cwd=temporary)
        _run(
            [
                python,
                "-m",
                "pip",
                "install",
                "--disable-pip-version-check",
                "--no-deps",
                sdists[0],
            ],
            cwd=temporary,
        )
        _run([executable, "--version"], cwd=temporary)
        _run([python, "-c", smoke], cwd=temporary)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
