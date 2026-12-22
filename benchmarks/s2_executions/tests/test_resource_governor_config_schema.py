"""Regression tests for SQLite governor configuration schema validation."""

import sqlite3
from pathlib import Path

import pytest
from benchmarks.s2_executions.resource_governor import SQLiteResourceGovernor


@pytest.mark.parametrize(
    "singleton_definition",
    [
        "singleton INTEGER",
        "singleton INTEGER PRIMARY KEY",
    ],
    ids=["missing-primary-key-and-check", "missing-singleton-check"],
)
def test_configuration_initialization_rejects_unsupported_schema_without_data_loss(
    tmp_path: Path,
    singleton_definition: str,
) -> None:
    database = tmp_path / "configuration-invalid-schema.db"
    setup = sqlite3.connect(database)
    setup.execute(
        "CREATE TABLE resource_governor_config ("
        f"{singleton_definition}, "
        "available_memory_bytes INTEGER NOT NULL, "
        "budget_bytes INTEGER NOT NULL, "
        "max_heavy INTEGER NOT NULL)"
    )
    setup.execute(
        "INSERT INTO resource_governor_config "
        "(singleton, available_memory_bytes, budget_bytes, max_heavy) "
        "VALUES (1, 10_000, 6_000, 2)"
    )
    setup.commit()
    before_sql = setup.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_governor_config'"
    ).fetchone()[0]
    before_rows = setup.execute(
        "SELECT singleton, available_memory_bytes, budget_bytes, max_heavy "
        "FROM resource_governor_config"
    ).fetchall()
    setup.close()

    with pytest.raises(RuntimeError, match="schéma de configuration"):
        SQLiteResourceGovernor(database, 10_000)

    verification = sqlite3.connect(database)
    try:
        after_sql = verification.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_governor_config'"
        ).fetchone()[0]
        after_rows = verification.execute(
            "SELECT singleton, available_memory_bytes, budget_bytes, max_heavy "
            "FROM resource_governor_config"
        ).fetchall()
        reservation_table = verification.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
        ).fetchone()
    finally:
        verification.close()

    assert after_sql == before_sql  # noqa: S101
    assert after_rows == before_rows  # noqa: S101
    assert reservation_table is None  # noqa: S101


def test_configuration_initialization_rejects_custom_trigger_without_data_loss(
    tmp_path: Path,
) -> None:
    database = tmp_path / "configuration-custom-trigger.db"
    setup = sqlite3.connect(database)
    setup.execute(
        "CREATE TABLE resource_governor_config ("
        "singleton INTEGER PRIMARY KEY CHECK (singleton = 1), "
        "available_memory_bytes INTEGER NOT NULL, "
        "budget_bytes INTEGER NOT NULL, "
        "max_heavy INTEGER NOT NULL)"
    )
    setup.execute(
        "CREATE TRIGGER mutate_governor_config AFTER INSERT "
        "ON resource_governor_config BEGIN "
        "UPDATE resource_governor_config SET budget_bytes = budget_bytes + 1 "
        "WHERE singleton = NEW.singleton; END"
    )
    setup.commit()
    before_schema = setup.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_governor_config'"
    ).fetchone()[0]
    before_trigger = setup.execute(
        "SELECT sql FROM sqlite_master WHERE type='trigger' AND name='mutate_governor_config'"
    ).fetchone()[0]
    setup.close()

    with pytest.raises(RuntimeError, match="schéma de configuration"):
        SQLiteResourceGovernor(database, 10_000)

    verification = sqlite3.connect(database)
    try:
        after_schema = verification.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_governor_config'"
        ).fetchone()[0]
        after_trigger = verification.execute(
            "SELECT sql FROM sqlite_master WHERE type='trigger' AND name='mutate_governor_config'"
        ).fetchone()[0]
        rows = verification.execute(
            "SELECT singleton, available_memory_bytes, budget_bytes, max_heavy "
            "FROM resource_governor_config"
        ).fetchall()
    finally:
        verification.close()

    assert after_schema == before_schema  # noqa: S101
    assert after_trigger == before_trigger  # noqa: S101
    assert rows == []  # noqa: S101


def test_configuration_initialization_rejects_defaulted_column_without_data_loss(
    tmp_path: Path,
) -> None:
    database = tmp_path / "config-default-column.db"
    setup = sqlite3.connect(database)
    setup.execute(
        "CREATE TABLE resource_reservation ("
        "lease_id TEXT NOT NULL PRIMARY KEY, "
        "estimated_bytes INTEGER NOT NULL CHECK (estimated_bytes >= 0), "
        "heavy INTEGER NOT NULL CHECK (heavy IN (0, 1)), owner_id TEXT)"
    )
    setup.execute(
        "CREATE TABLE resource_governor_config ("
        "singleton INTEGER PRIMARY KEY CHECK (singleton = 1), "
        "available_memory_bytes INTEGER NOT NULL DEFAULT 10000, "
        "budget_bytes INTEGER NOT NULL, max_heavy INTEGER NOT NULL)"
    )
    setup.commit()
    before = setup.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_governor_config'"
    ).fetchone()[0]
    setup.close()

    with pytest.raises(RuntimeError, match="schéma de configuration"):
        SQLiteResourceGovernor(database, 10_000)

    verification = sqlite3.connect(database)
    try:
        after = verification.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_governor_config'"
        ).fetchone()[0]
    finally:
        verification.close()
    assert after == before  # noqa: S101


def test_configuration_initialization_rejects_extra_check_without_data_loss(
    tmp_path: Path,
) -> None:
    database = tmp_path / "config-extra-check.db"
    setup = sqlite3.connect(database)
    setup.execute(
        "CREATE TABLE resource_reservation ("
        "lease_id TEXT NOT NULL PRIMARY KEY, "
        "estimated_bytes INTEGER NOT NULL CHECK (estimated_bytes >= 0), "
        "heavy INTEGER NOT NULL CHECK (heavy IN (0, 1)), owner_id TEXT)"
    )
    setup.execute(
        "CREATE TABLE resource_governor_config ("
        "singleton INTEGER PRIMARY KEY CHECK (singleton = 1), "
        "available_memory_bytes INTEGER NOT NULL, "
        "budget_bytes INTEGER NOT NULL CHECK (budget_bytes > 0), "
        "max_heavy INTEGER NOT NULL)"
    )
    setup.commit()
    before = setup.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_governor_config'"
    ).fetchone()[0]
    setup.close()

    with pytest.raises(RuntimeError, match="schéma de configuration"):
        SQLiteResourceGovernor(database, 10_000)

    verification = sqlite3.connect(database)
    try:
        after = verification.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_governor_config'"
        ).fetchone()[0]
    finally:
        verification.close()
    assert after == before  # noqa: S101


def test_configuration_initialization_rejects_foreign_key_without_data_loss(
    tmp_path: Path,
) -> None:
    database = tmp_path / "configuration-foreign-key.db"
    setup = sqlite3.connect(database)
    setup.execute("CREATE TABLE config_owner (id INTEGER PRIMARY KEY)")
    setup.execute(
        "CREATE TABLE resource_governor_config ("
        "singleton INTEGER PRIMARY KEY CHECK (singleton = 1), "
        "available_memory_bytes INTEGER NOT NULL REFERENCES config_owner(id), "
        "budget_bytes INTEGER NOT NULL, "
        "max_heavy INTEGER NOT NULL)"
    )
    setup.commit()
    before_schema = setup.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_governor_config'"
    ).fetchone()[0]
    before_foreign_keys = setup.execute(
        "PRAGMA foreign_key_list(resource_governor_config)"
    ).fetchall()
    setup.close()

    with pytest.raises(RuntimeError, match="schéma de configuration"):
        SQLiteResourceGovernor(database, 10_000)

    verification = sqlite3.connect(database)
    try:
        after_schema = verification.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_governor_config'"
        ).fetchone()[0]
        after_foreign_keys = verification.execute(
            "PRAGMA foreign_key_list(resource_governor_config)"
        ).fetchall()
    finally:
        verification.close()

    assert after_schema == before_schema  # noqa: S101
    assert after_foreign_keys == before_foreign_keys  # noqa: S101


def test_configuration_initialization_rejects_nondefault_collation_without_data_loss(
    tmp_path: Path,
) -> None:
    database = tmp_path / "configuration-collation.db"
    setup = sqlite3.connect(database)
    setup.execute(
        "CREATE TABLE resource_governor_config ("
        "singleton INTEGER COLLATE NOCASE PRIMARY KEY CHECK (singleton = 1), "
        "available_memory_bytes INTEGER NOT NULL, "
        "budget_bytes INTEGER NOT NULL, "
        "max_heavy INTEGER NOT NULL)"
    )
    setup.commit()
    before_schema = setup.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_governor_config'"
    ).fetchone()[0]
    setup.close()

    with pytest.raises(RuntimeError, match="schéma de configuration"):
        SQLiteResourceGovernor(database, 10_000)

    verification = sqlite3.connect(database)
    try:
        after_schema = verification.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_governor_config'"
        ).fetchone()[0]
    finally:
        verification.close()

    assert after_schema == before_schema  # noqa: S101
