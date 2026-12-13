"""T-008 S2-04 : prise concurrente PostgreSQL avec FOR UPDATE SKIP LOCKED."""

from __future__ import annotations

import os
import threading
import time
from collections import Counter
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

pytestmark = pytest.mark.integration


def _postgres_url() -> str:
    value = os.environ.get("SENSORIQ_TEST_POSTGRES_URL")
    if value is None:
        pytest.skip("SENSORIQ_TEST_POSTGRES_URL n'est pas configurée.")
    url = make_url(value)
    if (
        url.get_backend_name() != "postgresql"
        or url.database != "sensoriq_test"
        or url.host not in ("localhost", "127.0.0.1", "::1")
    ):
        pytest.fail("Le test exige localhost et la base dédiée sensoriq_test.")
    return value


def test_postgresql_skip_locked_claims_each_task_once() -> None:
    """Un producteur et quatre workers se partagent 1 000 tâches en dix répétitions."""
    engine = create_engine(_postgres_url(), pool_pre_ping=True)
    table = f"s2_claim_{uuid4().hex}"
    producer_done = threading.Event()
    claimed: list[tuple[int, int, str]] = []
    failures: list[BaseException] = []
    claimed_lock = threading.Lock()
    repetitions = 10
    tasks_per_repetition = 100
    workers = 4

    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    f"""
                    CREATE TABLE {table} (
                        repetition INTEGER NOT NULL,
                        task_id INTEGER NOT NULL,
                        state TEXT NOT NULL DEFAULT 'queued',
                        worker_id TEXT,
                        PRIMARY KEY (repetition, task_id)
                    )
                    """
                )
            )
            connection.execute(
                text(f"CREATE INDEX ix_{table}_queue ON {table} (state, repetition, task_id)")
            )

        def produce() -> None:
            try:
                for repetition in range(repetitions):
                    for first in range(0, tasks_per_repetition, 10):
                        with engine.begin() as connection:
                            connection.execute(
                                text(  # noqa: S608
                                    f"""
                                    INSERT INTO {table} (repetition, task_id)
                                    SELECT :repetition, task_id
                                    FROM generate_series(
                                        CAST(:first AS INTEGER),
                                        CAST(:last AS INTEGER)
                                    ) AS series(task_id)
                                    """
                                ),
                                {
                                    "repetition": repetition,
                                    "first": first,
                                    "last": first + 9,
                                },
                            )
                        time.sleep(0.002)
            except BaseException as error:
                failures.append(error)
            finally:
                producer_done.set()

        def consume(worker_id: str) -> None:
            try:
                deadline = time.monotonic() + 90
                while time.monotonic() < deadline:
                    with engine.begin() as connection:
                        row = connection.execute(
                            text(  # noqa: S608
                                f"""
                                SELECT repetition, task_id
                                FROM {table}
                                WHERE state = 'queued'
                                ORDER BY repetition, task_id
                                LIMIT 1
                                FOR UPDATE SKIP LOCKED
                                """
                            )
                        ).first()
                        if row is not None:
                            repetition, task_id = row
                            connection.execute(
                                text(  # noqa: S608
                                    f"""
                                    UPDATE {table}
                                    SET state = 'succeeded', worker_id = :worker_id
                                    WHERE repetition = :repetition
                                      AND task_id = :task_id
                                      AND state = 'queued'
                                    """
                                ),
                                {
                                    "worker_id": worker_id,
                                    "repetition": repetition,
                                    "task_id": task_id,
                                },
                            )
                            with claimed_lock:
                                claimed.append((repetition, task_id, worker_id))
                    if row is None:
                        if producer_done.is_set():
                            with engine.connect() as connection:
                                remaining = connection.scalar(
                                    text(f"SELECT count(*) FROM {table} WHERE state = 'queued'")  # noqa: S608
                                )
                            if remaining == 0:
                                return
                        time.sleep(0.002)
                raise TimeoutError(f"{worker_id} n'a pas terminé dans le délai imparti")
            except BaseException as error:
                failures.append(error)

        producer = threading.Thread(target=produce, name="s2-postgres-producer")
        consumers = [
            threading.Thread(target=consume, args=(f"worker-{index}",)) for index in range(workers)
        ]
        for thread in consumers:
            thread.start()
        producer.start()
        producer.join(timeout=90)
        for thread in consumers:
            thread.join(timeout=90)

        assert not producer.is_alive(), "Le producteur PostgreSQL est resté bloqué."
        assert all(not thread.is_alive() for thread in consumers), (
            "Au moins un worker PostgreSQL est resté bloqué."
        )
        assert not failures, "; ".join(repr(error) for error in failures)

        expected = repetitions * tasks_per_repetition
        counts = Counter((repetition, task_id) for repetition, task_id, _ in claimed)
        assert len(claimed) == expected
        assert len(counts) == expected
        assert all(count == 1 for count in counts.values())
        with engine.connect() as connection:
            rows = connection.execute(
                text(f"SELECT state, count(*) AS count FROM {table} GROUP BY state")  # noqa: S608
            ).all()
        assert rows == [("succeeded", expected)]
    finally:
        with engine.begin() as connection:
            connection.execute(text(f"DROP TABLE IF EXISTS {table}"))
        engine.dispose()
