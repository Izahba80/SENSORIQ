"""Vérifie la roue SensorIQ dans un environnement Python réellement isolé."""

from __future__ import annotations

import os
import pathlib
import subprocess
import tempfile
import venv


ROOT = pathlib.Path(__file__).resolve().parents[1]


def _run(command: list[str], *, cwd: pathlib.Path) -> None:
    # Commands use fixed arguments and paths created by this script, never user input.
    subprocess.run(command, cwd=cwd, check=True)  # noqa: S603


def main() -> int:
    wheels = sorted((ROOT / "dist").glob("sensoriq-*.whl"))
    if len(wheels) != 1:
        raise RuntimeError(
            f"Une seule roue SensorIQ est attendue dans dist/, trouvé : {len(wheels)}"
        )

    with tempfile.TemporaryDirectory(prefix="sensoriq-wheel-smoke-") as temporary:
        environment = pathlib.Path(temporary) / "venv"
        venv.EnvBuilder(with_pip=True).create(environment)
        scripts = environment / ("Scripts" if os.name == "nt" else "bin")
        python = scripts / ("python.exe" if os.name == "nt" else "python")
        executable = scripts / ("sensoriq.exe" if os.name == "nt" else "sensoriq")

        _run(
            [
                str(python),
                "-m",
                "pip",
                "install",
                "--disable-pip-version-check",
                str(wheels[0]),
            ],
            cwd=pathlib.Path(temporary),
        )
        _run([str(executable), "--version"], cwd=pathlib.Path(temporary))

        smoke = r"""
from importlib.resources import files
from pathlib import Path
from tempfile import TemporaryDirectory

from alembic import command
from alembic.config import Config
from sqlalchemy import URL, create_engine, inspect

migration_root = files("migrations")
assert migration_root.joinpath("versions", "0001_metadata.py").is_file()
assert files("sensoriq").joinpath("_web", "index.html").is_file()

with TemporaryDirectory(prefix="sensoriq-installed-migration-") as temporary:
    database = pathlib.Path(temporary) / "metadata.db"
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

print("Wheel smoke test passed: CLI, web bundle and Alembic migration.")
"""
        _run([str(python), "-c", smoke], cwd=pathlib.Path(temporary))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
