"""Failure-path tests for SQLite admission connection cleanup."""

import sqlite3

import pytest
from benchmarks.s2_executions import resource_governor


@pytest.mark.parametrize(
    ("failure_point", "error_type"),
    [
        ("begin", sqlite3.OperationalError),
        ("insert", sqlite3.IntegrityError),
        ("commit", sqlite3.OperationalError),
    ],
)
def test_acquire_closes_connection_and_rolls_back_failed_transaction(
    tmp_path, monkeypatch: pytest.MonkeyPatch, failure_point: str, error_type: type[Exception]
) -> None:
    database = tmp_path / f"acquire-{failure_point}.db"
    governor = resource_governor.SQLiteResourceGovernor(database, 10_000)
    original_connect = governor._connect

    class FailingConnection:
        def __init__(self, connection: sqlite3.Connection) -> None:
            self.connection = connection
            self.closed = False

        @property
        def in_transaction(self) -> bool:
            return self.connection.in_transaction

        def execute(self, statement: str, parameters: tuple = ()) -> sqlite3.Cursor:
            normalized = statement.strip().upper()
            should_fail = (
                (failure_point == "begin" and normalized == "BEGIN IMMEDIATE")
                or (
                    failure_point == "insert"
                    and normalized.startswith("INSERT INTO RESOURCE_RESERVATION")
                )
                or (failure_point == "commit" and normalized == "COMMIT")
            )
            if should_fail:
                raise error_type(f"injected {failure_point} failure")
            return self.connection.execute(statement, parameters)

        def close(self) -> None:
            self.closed = True
            self.connection.close()

    connections: list[FailingConnection] = []

    def connect(*, timeout: float) -> FailingConnection:
        connection = FailingConnection(original_connect(timeout=timeout))
        connections.append(connection)
        return connection

    monkeypatch.setattr(governor, "_connect", connect)

    with pytest.raises(error_type, match=f"injected {failure_point} failure"):
        governor.acquire(1_000)

    if len(connections) != 1:
        pytest.fail(f"expected one connection, got {len(connections)}")
    if not connections[0].closed:
        pytest.fail(f"connection remained open after {failure_point} failure")

    verification = sqlite3.connect(database)
    try:
        rows = verification.execute(
            "SELECT lease_id, estimated_bytes, heavy FROM resource_reservation"
        ).fetchall()
    finally:
        verification.close()

    if rows:
        pytest.fail(f"failed {failure_point} left reservation rows: {rows!r}")


def test_acquire_closes_connection_and_rolls_back_when_cancellation_callback_raises(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = tmp_path / "acquire-callback-error.db"
    governor = resource_governor.SQLiteResourceGovernor(database, 10_000)
    original_connect = governor._connect

    class TrackingConnection:
        def __init__(self, connection: sqlite3.Connection) -> None:
            self.connection = connection
            self.closed = False

        @property
        def in_transaction(self) -> bool:
            return self.connection.in_transaction

        def execute(self, statement: str, parameters: tuple = ()) -> sqlite3.Cursor:
            return self.connection.execute(statement, parameters)

        def close(self) -> None:
            self.closed = True
            self.connection.close()

    connections: list[TrackingConnection] = []

    def connect(*, timeout: float) -> TrackingConnection:
        connection = TrackingConnection(original_connect(timeout=timeout))
        connections.append(connection)
        return connection

    callback_calls = 0

    def cancelled() -> bool:
        nonlocal callback_calls
        callback_calls += 1
        if callback_calls == 2:
            raise RuntimeError("injected cancellation callback failure")
        return False

    monkeypatch.setattr(governor, "_connect", connect)

    with pytest.raises(RuntimeError, match="injected cancellation callback failure"):
        governor.acquire(1_000, cancelled=cancelled)

    if len(connections) != 1:
        pytest.fail(f"expected one connection, got {len(connections)}")
    if not connections[0].closed:
        pytest.fail("connection remained open after cancellation callback failure")

    verification = sqlite3.connect(database)
    try:
        rows = verification.execute(
            "SELECT lease_id, estimated_bytes, heavy FROM resource_reservation"
        ).fetchall()
    finally:
        verification.close()

    if rows:
        pytest.fail(f"callback failure left reservation rows: {rows!r}")


def test_acquire_removes_committed_reservation_when_connection_close_fails(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = tmp_path / "acquire-close-after-commit.db"
    governor = resource_governor.SQLiteResourceGovernor(database, 10_000)
    original_connect = governor._connect

    class CloseFailingConnection:
        def __init__(self, connection: sqlite3.Connection) -> None:
            self.connection = connection
            self.closed = False

        @property
        def in_transaction(self) -> bool:
            return self.connection.in_transaction

        def execute(self, statement: str, parameters: tuple = ()) -> sqlite3.Cursor:
            return self.connection.execute(statement, parameters)

        def close(self) -> None:
            self.connection.close()
            self.closed = True
            raise sqlite3.OperationalError("injected close failure after commit")

    first_connection: CloseFailingConnection | None = None
    connect_calls = 0

    def connect(*, timeout: float):
        nonlocal connect_calls, first_connection
        connect_calls += 1
        connection = original_connect(timeout=timeout)
        if connect_calls == 1:
            first_connection = CloseFailingConnection(connection)
            return first_connection
        return connection

    monkeypatch.setattr(governor, "_connect", connect)

    with pytest.raises(sqlite3.OperationalError, match="injected close failure after commit"):
        governor.acquire(1_000, heavy=True)

    if first_connection is None or not first_connection.closed:
        pytest.fail("admission connection was not closed")
    if connect_calls != 2:
        pytest.fail(f"expected admission and cleanup connections, got {connect_calls}")

    verification = original_connect(timeout=1.0)
    try:
        reserved, active_heavy = verification.execute(
            "SELECT COALESCE(SUM(estimated_bytes), 0), "
            "COALESCE(SUM(heavy), 0) FROM resource_reservation"
        ).fetchone()
    finally:
        verification.close()

    if reserved != 0 or active_heavy != 0:
        pytest.fail(
            "committed reservation remained after close failure: "
            f"reserved={reserved}, active_heavy={active_heavy}"
        )


@pytest.mark.parametrize("failure_point", ["insert", "cancel"])
def test_acquire_preserves_original_error_when_rollback_fails(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
    failure_point: str,
) -> None:
    database = tmp_path / f"acquire-rollback-{failure_point}.db"
    governor = resource_governor.SQLiteResourceGovernor(database, 10_000)
    original_connect = governor._connect

    class RollbackFailingConnection:
        def __init__(self, connection: sqlite3.Connection) -> None:
            self.connection = connection
            self.closed = False

        @property
        def in_transaction(self) -> bool:
            return self.connection.in_transaction

        def execute(self, statement: str, parameters: tuple = ()) -> sqlite3.Cursor:
            normalized = statement.strip().upper()
            if normalized == "ROLLBACK":
                raise sqlite3.OperationalError("injected admission rollback failure")
            if failure_point == "insert" and normalized.startswith(
                "INSERT INTO RESOURCE_RESERVATION"
            ):
                raise sqlite3.IntegrityError("injected admission insert failure")
            return self.connection.execute(statement, parameters)

        def close(self) -> None:
            self.connection.close()
            self.closed = True

    connections: list[RollbackFailingConnection] = []

    def connect(*, timeout: float) -> RollbackFailingConnection:
        connection = RollbackFailingConnection(original_connect(timeout=timeout))
        connections.append(connection)
        return connection

    callback_calls = 0

    def cancelled() -> bool:
        nonlocal callback_calls
        callback_calls += 1
        return failure_point == "cancel" and callback_calls == 2

    monkeypatch.setattr(governor, "_connect", connect)

    expected_error = (
        sqlite3.IntegrityError
        if failure_point == "insert"
        else resource_governor.AdmissionCancelledError
    )
    expected_message = (
        "injected admission insert failure" if failure_point == "insert" else "admission.cancelled"
    )
    with pytest.raises(expected_error, match=expected_message) as captured:
        governor.acquire(1_000, cancelled=cancelled if failure_point == "cancel" else None)

    if len(connections) != 1 or not connections[0].closed:
        pytest.fail("admission connection was not closed after rollback failure")
    if not any(
        "injected admission rollback failure" in note
        for note in getattr(captured.value, "__notes__", [])
    ):
        pytest.fail("rollback failure was not attached to the original admission error")

    verification = sqlite3.connect(database)
    try:
        rows = verification.execute(
            "SELECT lease_id, estimated_bytes, heavy FROM resource_reservation"
        ).fetchall()
    finally:
        verification.close()

    if rows:
        pytest.fail(f"failed admission left reservation rows: {rows!r}")


def test_acquire_cleans_up_when_commit_succeeds_but_reports_an_error(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = tmp_path / "acquire-ambiguous-commit.db"
    governor = resource_governor.SQLiteResourceGovernor(database, 10_000)
    original_connect = governor._connect

    class CommitThenFailingConnection:
        def __init__(self, connection: sqlite3.Connection) -> None:
            self.connection = connection
            self.closed = False

        @property
        def in_transaction(self) -> bool:
            return self.connection.in_transaction

        def execute(self, statement: str, parameters: tuple = ()) -> sqlite3.Cursor:
            cursor = self.connection.execute(statement, parameters)
            if statement.strip().upper() == "COMMIT":
                raise sqlite3.OperationalError("injected error after successful commit")
            return cursor

        def close(self) -> None:
            self.connection.close()
            self.closed = True

    connections: list[CommitThenFailingConnection] = []

    def connect(*, timeout: float) -> CommitThenFailingConnection:
        connection = CommitThenFailingConnection(original_connect(timeout=timeout))
        connections.append(connection)
        return connection

    monkeypatch.setattr(governor, "_connect", connect)

    with pytest.raises(sqlite3.OperationalError, match="after successful commit"):
        governor.acquire(1_000)

    if len(connections) != 2:
        pytest.fail(f"expected admission and cleanup connections, got {len(connections)}")
    if not all(connection.closed for connection in connections):
        pytest.fail("admission or cleanup connection remained open after ambiguous COMMIT")

    verification = sqlite3.connect(database)
    try:
        rows = verification.execute(
            "SELECT lease_id, estimated_bytes, heavy FROM resource_reservation"
        ).fetchall()
    finally:
        verification.close()

    if rows:
        pytest.fail(f"ambiguous COMMIT left an orphaned reservation: {rows!r}")



def test_acquire_cleans_up_when_lease_creation_fails_after_commit(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = tmp_path / "acquire-lease-creation-failure.db"
    governor = resource_governor.SQLiteResourceGovernor(database, 10_000)
    original_connect = governor._connect

    class TrackingConnection:
        def __init__(self, connection: sqlite3.Connection) -> None:
            self.connection = connection
            self.closed = False

        @property
        def in_transaction(self) -> bool:
            return self.connection.in_transaction

        def execute(self, statement: str, parameters: tuple = ()) -> sqlite3.Cursor:
            return self.connection.execute(statement, parameters)

        def close(self) -> None:
            self.connection.close()
            self.closed = True

    connections: list[TrackingConnection] = []

    def connect(*, timeout: float) -> TrackingConnection:
        connection = TrackingConnection(original_connect(timeout=timeout))
        connections.append(connection)
        return connection

    def fail_lease_creation(*args: object, **kwargs: object) -> None:
        raise RuntimeError("injected lease creation failure after commit")

    monkeypatch.setattr(governor, "_connect", connect)
    monkeypatch.setattr(resource_governor, "ResourceLease", fail_lease_creation)

    with pytest.raises(RuntimeError, match="lease creation failure after commit"):
        governor.acquire(1_000, heavy=True)

    if len(connections) != 2:
        pytest.fail(f"expected admission and cleanup connections, got {len(connections)}")
    if not all(connection.closed for connection in connections):
        pytest.fail("admission or cleanup connection remained open")

    verification = original_connect(timeout=1.0)
    try:
        reserved, active_heavy = verification.execute(
            "SELECT COALESCE(SUM(estimated_bytes), 0), "
            "COALESCE(SUM(heavy), 0) FROM resource_reservation"
        ).fetchone()
    finally:
        verification.close()

    if reserved != 0 or active_heavy != 0:
        pytest.fail(
            "committed reservation remained after lease creation failure: "
            f"reserved={reserved}, active_heavy={active_heavy}"
        )
