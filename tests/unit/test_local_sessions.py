"""Tests déterministes du cycle de vie des sessions locales."""

from __future__ import annotations

import threading

from sensoriq.api.session_manager import LocalSessionManager


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def test_launch_token_is_consumed_once_and_session_token_is_distinct() -> None:
    clock = FakeClock()
    manager = LocalSessionManager("launch-secret-token", clock=clock)

    session_token = manager.exchange("launch-secret-token")

    assert session_token is not None
    assert session_token != "launch-secret-token"
    assert manager.authenticate(session_token)
    assert manager.exchange("launch-secret-token") is None


def test_concurrent_launch_exchange_creates_exactly_one_session() -> None:
    manager = LocalSessionManager("launch-secret-token")
    barrier = threading.Barrier(8)
    results: list[str | None] = []
    result_lock = threading.Lock()

    def exchange() -> None:
        barrier.wait()
        result = manager.exchange("launch-secret-token")
        with result_lock:
            results.append(result)

    threads = [threading.Thread(target=exchange) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert sum(result is not None for result in results) == 1


def test_idle_expiration_is_sliding_and_enforced_at_boundary() -> None:
    clock = FakeClock()
    manager = LocalSessionManager(
        "launch-secret-token",
        idle_timeout_seconds=30,
        absolute_timeout_seconds=120,
        clock=clock,
    )
    token = manager.exchange("launch-secret-token")
    assert token is not None

    clock.advance(20)
    assert manager.authenticate(token)
    clock.advance(29)
    assert manager.authenticate(token)
    clock.advance(30)

    assert not manager.authenticate(token)


def test_absolute_expiration_is_not_extended_by_activity() -> None:
    clock = FakeClock()
    manager = LocalSessionManager(
        "launch-secret-token",
        idle_timeout_seconds=30,
        absolute_timeout_seconds=60,
        clock=clock,
    )
    token = manager.exchange("launch-secret-token")
    assert token is not None

    clock.advance(20)
    assert manager.authenticate(token)
    clock.advance(20)
    assert manager.authenticate(token)
    clock.advance(20)

    assert not manager.authenticate(token)


def test_revocation_is_immediate_and_idempotent() -> None:
    manager = LocalSessionManager("launch-secret-token")
    token = manager.exchange("launch-secret-token")
    assert token is not None

    manager.revoke(token)
    manager.revoke(token)

    assert not manager.authenticate(token)


def test_invalid_session_timeout_values_are_rejected() -> None:
    for idle_timeout, absolute_timeout in ((0, 60), (30, 0)):
        try:
            LocalSessionManager(
                "launch-secret-token",
                idle_timeout_seconds=idle_timeout,
                absolute_timeout_seconds=absolute_timeout,
            )
        except ValueError as error:
            assert "positives" in str(error)
        else:
            raise AssertionError("Les durées non positives doivent être refusées.")
