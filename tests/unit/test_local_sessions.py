"""Tests déterministes du cycle de vie des sessions locales."""

from __future__ import annotations

import threading

import pytest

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
    launch_value = "bootstrap-value-for-test"
    manager = LocalSessionManager(launch_value, clock=clock)

    session_token = manager.exchange("bootstrap-value-for-test")

    assert session_token is not None
    assert session_token != launch_value
    assert manager.authenticate(session_token)
    assert manager.exchange(launch_value) is None


def test_concurrent_launch_exchange_creates_exactly_one_session() -> None:
    manager = LocalSessionManager("bootstrap-value-for-test")
    barrier = threading.Barrier(8)
    results: list[str | None] = []
    result_lock = threading.Lock()

    def exchange() -> None:
        barrier.wait()
        result = manager.exchange("bootstrap-value-for-test")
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
        "bootstrap-value-for-test",
        idle_timeout_seconds=30,
        absolute_timeout_seconds=120,
        clock=clock,
    )
    token = manager.exchange("bootstrap-value-for-test")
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
        "bootstrap-value-for-test",
        idle_timeout_seconds=30,
        absolute_timeout_seconds=60,
        clock=clock,
    )
    token = manager.exchange("bootstrap-value-for-test")
    assert token is not None

    clock.advance(20)
    assert manager.authenticate(token)
    clock.advance(20)
    assert manager.authenticate(token)
    clock.advance(20)

    assert not manager.authenticate(token)


def test_revocation_is_immediate_and_idempotent() -> None:
    manager = LocalSessionManager("bootstrap-value-for-test")
    token = manager.exchange("bootstrap-value-for-test")
    assert token is not None

    manager.revoke(token)
    manager.revoke(token)

    assert not manager.authenticate(token)


def test_invalid_session_timeout_values_are_rejected() -> None:
    for idle_timeout, absolute_timeout in ((0, 60), (30, 0)):
        with pytest.raises(ValueError, match="positives"):
            LocalSessionManager(
                "bootstrap-value-for-test",
                idle_timeout_seconds=idle_timeout,
                absolute_timeout_seconds=absolute_timeout,
            )


def test_session_status_exposes_deadlines_without_refreshing_idle_timeout() -> None:
    clock = FakeClock()
    manager = LocalSessionManager(
        "bootstrap-value-for-test",
        idle_timeout_seconds=30,
        absolute_timeout_seconds=90,
        clock=clock,
    )
    token = manager.exchange("bootstrap-value-for-test")
    assert token is not None

    initial = manager.status(token)
    assert initial is not None
    assert initial.idle_remaining_seconds == 30
    assert initial.absolute_remaining_seconds == 90

    clock.advance(10)
    observed = manager.status(token)
    assert observed is not None
    assert observed.session_id == initial.session_id
    assert observed.idle_remaining_seconds == 20
    assert observed.absolute_remaining_seconds == 80

    assert manager.authenticate(token)
    refreshed = manager.status(token)
    assert refreshed is not None
    assert refreshed.session_id == initial.session_id
    assert refreshed.idle_remaining_seconds == 30
    assert refreshed.absolute_remaining_seconds == 80


def test_exchange_rejects_missing_mismatched_and_non_ascii_launch_tokens() -> None:
    missing = LocalSessionManager(None)
    assert missing.exchange("bootstrap-value-for-test") is None

    manager = LocalSessionManager("bootstrap-value-for-test")
    assert manager.exchange("different-bootstrap-value") is None
    assert manager.exchange("bootstrap-é") is None
    assert manager.exchange("bootstrap-value-for-test") is not None


def test_unknown_and_non_ascii_session_tokens_are_rejected() -> None:
    manager = LocalSessionManager("bootstrap-value-for-test")
    token = manager.exchange("bootstrap-value-for-test")
    assert token is not None

    assert not manager.authenticate("unknown-session-token")
    assert manager.status("unknown-session-token") is None
    assert not manager.authenticate("session-é")
    assert manager.status("session-é") is None
    manager.revoke("session-é")
    assert manager.authenticate(token)


@pytest.mark.parametrize(
    ("idle_timeout", "absolute_timeout"),
    [(30, 120), (120, 30)],
)
def test_status_expires_idle_or_absolute_deadline(
    idle_timeout: int,
    absolute_timeout: int,
) -> None:
    clock = FakeClock()
    manager = LocalSessionManager(
        "bootstrap-value-for-test",
        idle_timeout_seconds=idle_timeout,
        absolute_timeout_seconds=absolute_timeout,
        clock=clock,
    )
    token = manager.exchange("bootstrap-value-for-test")
    assert token is not None

    clock.advance(30)
    assert manager.status(token) is None
    assert not manager.authenticate(token)
