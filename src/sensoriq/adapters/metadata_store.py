"""Adaptateur SQLAlchemy du port MetadataStore."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import cast
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    Engine,
    ForeignKey,
    Index,
    Text,
    UniqueConstraint,
    create_engine,
    event,
    select,
)
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from sensoriq.adapters.db_types import JSONDocument, UTCDateTime, UUIDText
from sensoriq.application.metadata_store import (
    MetadataStore,
    WorkspaceNameConflictError,
    WorkspaceOwnerNotFoundError,
)
from sensoriq.domain.audit_event import AuditEvent
from sensoriq.domain.user import User, UserState
from sensoriq.domain.workspace import Workspace, WorkspaceState


class Base(DeclarativeBase):
    """Base des tables de métadonnées."""


class UserRow(Base):
    """Mapping SQLAlchemy de app_user."""

    __tablename__ = "app_user"
    __table_args__ = (
        CheckConstraint(
            "state IN ('active', 'disabled', 'locked')",
            name="ck_app_user_state",
        ),
    )

    id: Mapped[UUID] = mapped_column(UUIDText(), primary_key=True)
    username: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    password_hash: Mapped[str | None] = mapped_column(Text)
    state: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="active",
        server_default="active",
    )
    locale: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="fr",
        server_default="fr",
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)


class WorkspaceRow(Base):
    """Mapping SQLAlchemy de workspace."""

    __tablename__ = "workspace"
    __table_args__ = (
        UniqueConstraint("owner_id", "name", name="uq_workspace_owner_name"),
        CheckConstraint(
            "state IN ('active', 'archived', 'deleting')",
            name="ck_workspace_state",
        ),
    )

    id: Mapped[UUID] = mapped_column(UUIDText(), primary_key=True)
    owner_id: Mapped[UUID] = mapped_column(
        UUIDText(),
        ForeignKey("app_user.id"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    state: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="active",
        server_default="active",
    )
    retention_policy: Mapped[dict[str, object]] = mapped_column(
        JSONDocument(),
        nullable=False,
    )
    settings: Mapped[dict[str, object]] = mapped_column(JSONDocument(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)


class AuditEventRow(Base):
    """Mapping SQLAlchemy de audit_event."""

    __tablename__ = "audit_event"
    __table_args__ = (
        CheckConstraint(
            "outcome IN ('success', 'denied', 'error')",
            name="ck_audit_event_outcome",
        ),
        Index("ix_audit_ws_ts", "workspace_id", "ts"),
    )

    id: Mapped[UUID] = mapped_column(UUIDText(), primary_key=True)
    ts: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    actor: Mapped[str] = mapped_column(Text, nullable=False)
    workspace_id: Mapped[UUID | None] = mapped_column(UUIDText())
    action: Mapped[str] = mapped_column(Text, nullable=False)
    resource_kind: Mapped[str | None] = mapped_column(Text)
    resource_id: Mapped[str | None] = mapped_column(Text)
    outcome: Mapped[str] = mapped_column(Text, nullable=False)
    context: Mapped[dict[str, object] | None] = mapped_column(JSONDocument())


def make_engine(database_url: str, *, echo: bool = False) -> Engine:
    """Crée un moteur avec les garde-fous de connexion SQLite."""
    url = make_url(database_url)
    connect_args: dict[str, object] = {}
    if url.get_backend_name() == "sqlite":
        connect_args["timeout"] = 5.0
    engine = create_engine(
        url,
        echo=echo,
        pool_pre_ping=True,
        connect_args=connect_args,
    )

    if url.get_backend_name() == "sqlite":
        is_file_database = url.database not in (None, "", ":memory:")

        @event.listens_for(engine, "connect")
        def configure_sqlite(dbapi_connection: object, connection_record: object) -> None:
            del connection_record
            cursor = cast(sqlite3.Connection, dbapi_connection).cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA busy_timeout=5000")
            if is_file_database:
                cursor.execute("PRAGMA journal_mode=WAL")
            cursor.close()

    return engine


class SQLAlchemyMetadataStore(MetadataStore):
    """Implémentation SQLAlchemy, utilisable avec SQLite ou PostgreSQL."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine
        self._sessions = sessionmaker(engine, expire_on_commit=False)

    @classmethod
    def from_url(cls, database_url: str, *, echo: bool = False) -> SQLAlchemyMetadataStore:
        return cls(make_engine(database_url, echo=echo))

    def close(self) -> None:
        """Libère les connexions du moteur."""
        self._engine.dispose()

    @contextmanager
    def _read_session(self) -> Iterator[Session]:
        with self._sessions() as session:
            yield session

    @contextmanager
    def _write_session(self) -> Iterator[Session]:
        with self._sessions.begin() as session:
            if self._engine.dialect.name == "sqlite":
                session.connection().exec_driver_sql("BEGIN IMMEDIATE")
            yield session

    def create_user(self, user: User) -> None:
        with self._write_session() as session:
            session.add(
                UserRow(
                    id=user.id,
                    username=user.username,
                    password_hash=user.password_hash,
                    state=user.state,
                    locale=user.locale,
                    created_at=user.created_at,
                    updated_at=user.updated_at,
                )
            )

    def get_user_by_username(self, username: str) -> User | None:
        with self._read_session() as session:
            row = session.scalar(select(UserRow).where(UserRow.username == username))
            return None if row is None else _to_user(row)

    def create_workspace(self, workspace: Workspace) -> None:
        try:
            with self._write_session() as session:
                session.add(
                    WorkspaceRow(
                        id=workspace.id,
                        owner_id=workspace.owner_id,
                        name=workspace.name,
                        description=workspace.description,
                        state=workspace.state,
                        retention_policy=workspace.retention_policy,
                        settings=workspace.settings,
                        created_at=workspace.created_at,
                        updated_at=workspace.updated_at,
                    )
                )
                session.flush()
        except DBAPIError as error:
            constraint_name = getattr(getattr(error.orig, "diag", None), "constraint_name", None)
            message = str(error.orig)
            if (
                constraint_name == "uq_workspace_owner_name"
                or "uq_workspace_owner_name" in message
                or "UNIQUE constraint failed: workspace.owner_id, workspace.name" in message
            ):
                raise WorkspaceNameConflictError from error
            if (
                constraint_name == "workspace_owner_id_fkey"
                or "workspace_owner_id_fkey" in message
                or "FOREIGN KEY constraint failed" in message
            ):
                raise WorkspaceOwnerNotFoundError from error
            raise

    def create_workspace_with_audit_event(
        self,
        workspace: Workspace,
        event: AuditEvent,
    ) -> None:
        """Crée un espace et son événement d'audit dans la même transaction."""
        try:
            with self._write_session() as session:
                session.add(
                    WorkspaceRow(
                        id=workspace.id,
                        owner_id=workspace.owner_id,
                        name=workspace.name,
                        description=workspace.description,
                        state=workspace.state,
                        retention_policy=workspace.retention_policy,
                        settings=workspace.settings,
                        created_at=workspace.created_at,
                        updated_at=workspace.updated_at,
                    )
                )
                session.add(
                    AuditEventRow(
                        id=event.id,
                        ts=event.ts,
                        actor=event.actor,
                        workspace_id=event.workspace_id,
                        action=event.action,
                        resource_kind=event.resource_kind,
                        resource_id=event.resource_id,
                        outcome=event.outcome,
                        context=event.context,
                    )
                )
                session.flush()
        except DBAPIError as error:
            constraint_name = getattr(getattr(error.orig, "diag", None), "constraint_name", None)
            message = str(error.orig)
            if (
                constraint_name == "uq_workspace_owner_name"
                or "uq_workspace_owner_name" in message
                or "UNIQUE constraint failed: workspace.owner_id, workspace.name" in message
            ):
                raise WorkspaceNameConflictError from error
            if (
                constraint_name == "workspace_owner_id_fkey"
                or "workspace_owner_id_fkey" in message
                or "FOREIGN KEY constraint failed" in message
            ):
                raise WorkspaceOwnerNotFoundError from error
            raise

    def list_workspaces(
        self,
        owner_id: UUID,
        *,
        limit: int | None = None,
        offset: int = 0,
    ) -> tuple[Workspace, ...]:
        """Liste les espaces du propriétaire avec un ordre stable et une pagination facultative."""
        statement = (
            select(WorkspaceRow)
            .where(WorkspaceRow.owner_id == owner_id)
            .order_by(WorkspaceRow.created_at, WorkspaceRow.id)
            .offset(offset)
        )
        if limit is not None:
            statement = statement.limit(limit)
        with self._read_session() as session:
            rows = session.scalars(statement)
            return tuple(_to_workspace(row) for row in rows)

    def append_audit_event(self, event: AuditEvent) -> None:
        with self._write_session() as session:
            session.add(
                AuditEventRow(
                    id=event.id,
                    ts=event.ts,
                    actor=event.actor,
                    workspace_id=event.workspace_id,
                    action=event.action,
                    resource_kind=event.resource_kind,
                    resource_id=event.resource_id,
                    outcome=event.outcome,
                    context=event.context,
                )
            )


def _to_user(row: UserRow) -> User:
    return User(
        id=row.id,
        username=row.username,
        password_hash=row.password_hash,
        state=cast(UserState, row.state),
        locale=row.locale,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _to_workspace(row: WorkspaceRow) -> Workspace:
    return Workspace(
        id=row.id,
        owner_id=row.owner_id,
        name=row.name,
        description=row.description,
        state=cast(WorkspaceState, row.state),
        retention_policy=row.retention_policy,
        settings=row.settings,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )
