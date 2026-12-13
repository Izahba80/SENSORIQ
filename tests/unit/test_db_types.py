"""Tests des conversions de types SQL portables SQLite/PostgreSQL."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta, timezone
from typing import cast
from uuid import uuid4

import pytest
from sqlalchemy import Text, create_engine
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.engine import Dialect

from sensoriq.adapters.db_types import JSONDocument, UTCDateTime, UUIDText


def _sqlite_dialect() -> Dialect:
    """Obtient le dialecte SQLite via l'API SQLAlchemy typée, sans connexion."""
    engine = create_engine("sqlite://")
    try:
        return engine.dialect
    finally:
        engine.dispose()


def _postgresql_dialect() -> Dialect:
    """Obtient un dialecte PostgreSQL avec une fabrique explicitement typée."""
    dialect_factory = cast(Callable[[], Dialect], postgresql.dialect)
    return dialect_factory()


def test_uuid_text_handles_sqlite_postgresql_and_null_values() -> None:
    sqlite_dialect = _sqlite_dialect()
    postgres_dialect = _postgresql_dialect()
    column_type = UUIDText()
    identifier = uuid4()

    assert isinstance(column_type.load_dialect_impl(sqlite_dialect), Text)
    assert isinstance(column_type.load_dialect_impl(postgres_dialect), PGUUID)
    assert column_type.process_bind_param(None, sqlite_dialect) is None
    assert column_type.process_bind_param(None, postgres_dialect) is None
    assert column_type.process_bind_param(identifier, sqlite_dialect) == str(identifier)
    assert column_type.process_bind_param(identifier, postgres_dialect) == identifier
    assert column_type.process_result_value(None, sqlite_dialect) is None
    assert column_type.process_result_value(identifier, sqlite_dialect) == identifier
    assert column_type.process_result_value(str(identifier), sqlite_dialect) == identifier


def test_utc_datetime_normalizes_offsets_and_rejects_naive_values() -> None:
    sqlite_dialect = _sqlite_dialect()
    postgres_dialect = _postgresql_dialect()
    column_type = UTCDateTime()
    local_time = datetime(2026, 12, 13, 12, 0, tzinfo=timezone(timedelta(hours=-5)))
    expected_utc = datetime(2026, 12, 13, 17, 0, tzinfo=UTC)

    assert column_type.process_bind_param(None, sqlite_dialect) is None
    assert column_type.process_bind_param(None, postgres_dialect) is None
    assert column_type.process_bind_param(local_time, sqlite_dialect) == expected_utc.replace(
        tzinfo=None
    )
    assert column_type.process_bind_param(local_time, postgres_dialect) == expected_utc
    with pytest.raises(ValueError, match="fuseau horaire"):
        column_type.process_bind_param(datetime(2026, 12, 13, 12, 0), sqlite_dialect)

    assert column_type.process_result_value(None, sqlite_dialect) is None
    assert column_type.process_result_value(expected_utc.replace(tzinfo=None), sqlite_dialect) == (
        expected_utc
    )
    offset_result = datetime(2026, 12, 13, 19, 0, tzinfo=timezone(timedelta(hours=2)))
    assert column_type.process_result_value(offset_result, postgres_dialect) == expected_utc


def test_json_document_supports_sqlite_text_and_postgresql_jsonb() -> None:
    sqlite_dialect = _sqlite_dialect()
    postgres_dialect = _postgresql_dialect()
    column_type = JSONDocument()
    document: dict[str, object] = {"station": "N'Djamena", "quality": {"valid": True}}

    assert isinstance(column_type.load_dialect_impl(sqlite_dialect), Text)
    assert isinstance(column_type.load_dialect_impl(postgres_dialect), JSONB)
    assert column_type.process_bind_param(None, sqlite_dialect) is None
    assert column_type.process_bind_param(None, postgres_dialect) is None
    assert column_type.process_bind_param(document, postgres_dialect) is document

    encoded = column_type.process_bind_param(document, sqlite_dialect)
    assert isinstance(encoded, str)
    assert column_type.process_result_value(encoded, sqlite_dialect) == document
    assert column_type.process_result_value(document, postgres_dialect) is document
    assert column_type.process_result_value(None, sqlite_dialect) is None


def test_json_document_rejects_non_object_values_and_non_finite_numbers() -> None:
    column_type = JSONDocument()
    sqlite_dialect = _sqlite_dialect()

    with pytest.raises(TypeError, match="objet"):
        column_type.process_result_value(b'{"value": 1}', sqlite_dialect)
    with pytest.raises(TypeError, match="objet"):
        column_type.process_result_value("[1, 2]", sqlite_dialect)
    with pytest.raises(ValueError, match="Out of range float values are not JSON compliant"):
        column_type.process_bind_param({"value": float("nan")}, sqlite_dialect)
