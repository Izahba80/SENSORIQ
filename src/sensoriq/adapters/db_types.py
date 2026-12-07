"""Types SQL portables vers SQLite et PostgreSQL."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import cast
from uuid import UUID

from sqlalchemy import TIMESTAMP, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.engine import Dialect
from sqlalchemy.sql.type_api import TypeEngine
from sqlalchemy.types import TypeDecorator


class UUIDText(TypeDecorator[UUID]):
    """UUID natif PostgreSQL et texte UUID en SQLite."""

    impl = Text
    cache_ok = True

    def load_dialect_impl(self, dialect: Dialect) -> TypeEngine[UUID]:
        if dialect.name == "postgresql":
            return cast(TypeEngine[UUID], dialect.type_descriptor(PGUUID(as_uuid=True)))
        return cast(TypeEngine[UUID], dialect.type_descriptor(Text()))

    def process_bind_param(self, value: UUID | None, dialect: Dialect) -> object:
        if value is None:
            return None
        if dialect.name == "postgresql":
            return value
        return str(value)

    def process_result_value(self, value: object | None, dialect: Dialect) -> UUID | None:
        del dialect
        if value is None:
            return None
        if isinstance(value, UUID):
            return value
        return UUID(str(value))


class UTCDateTime(TypeDecorator[datetime]):
    """Horodatage UTC, normalisé même si le dialecte SQLite perd le fuseau."""

    impl = TIMESTAMP
    cache_ok = True

    def load_dialect_impl(self, dialect: Dialect) -> TypeEngine[datetime]:
        return cast(
            TypeEngine[datetime],
            dialect.type_descriptor(TIMESTAMP(timezone=dialect.name == "postgresql")),
        )

    def process_bind_param(
        self,
        value: datetime | None,
        dialect: Dialect,
    ) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Les horodatages doivent inclure un fuseau horaire.")
        normalized = value.astimezone(UTC)
        if dialect.name == "sqlite":
            return normalized.replace(tzinfo=None)
        return normalized

    def process_result_value(
        self,
        value: datetime | None,
        dialect: Dialect,
    ) -> datetime | None:
        del dialect
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)


class JSONDocument(TypeDecorator[dict[str, object] | None]):
    """Document JSON stocké en TEXT sous SQLite et JSONB sous PostgreSQL."""

    impl = Text
    cache_ok = True

    def load_dialect_impl(self, dialect: Dialect) -> TypeEngine[dict[str, object]]:
        if dialect.name == "postgresql":
            return cast(
                TypeEngine[dict[str, object]],
                dialect.type_descriptor(JSONB(none_as_null=True)),
            )
        return cast(TypeEngine[dict[str, object]], dialect.type_descriptor(Text()))

    def process_bind_param(
        self,
        value: dict[str, object] | None,
        dialect: Dialect,
    ) -> object | None:
        if value is None or dialect.name == "postgresql":
            return value
        return json.dumps(value, ensure_ascii=False, allow_nan=False)

    def process_result_value(
        self,
        value: object | None,
        dialect: Dialect,
    ) -> dict[str, object] | None:
        del dialect
        if value is None:
            return None
        if isinstance(value, dict):
            return cast(dict[str, object], value)
        if not isinstance(value, str):
            raise TypeError("Une colonne JSON doit contenir un objet.")
        parsed_value = json.loads(value)
        if not isinstance(parsed_value, dict):
            raise TypeError("Une colonne JSON doit contenir un objet.")
        return cast(dict[str, object], parsed_value)
