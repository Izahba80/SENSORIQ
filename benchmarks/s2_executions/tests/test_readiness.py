"""Tests unitaires du codec readiness systemd."""

import json

import pytest
from benchmarks.s2_executions import readiness


def _message(**overrides: object) -> readiness.ReadinessMessage:
    values: dict[str, object] = {
        "instance_id": "attempt-123",
        "token": "test-token-value",
        "worker_pid": 4242,
        "worker_unit": "sensoriq-123.service",
    }
    values.update(overrides)
    return readiness.ReadinessMessage(**values)  # type: ignore[arg-type]


def _decode(payload: bytes) -> readiness.ReadinessMessage:
    return readiness.decode_message(
        payload,
        expected_instance_id="attempt-123",
        expected_token=_message().token,
        expected_worker_unit="sensoriq-123.service",
    )


def test_readiness_message_round_trip() -> None:
    message = _message()
    decoded = _decode(readiness.encode_message(message))
    if decoded != message:
        pytest.fail("le message décodé diffère du message initial")


@pytest.mark.parametrize(
    ("field", "value", "error"),
    [
        ("instance_id", "", "instance_id"),
        ("token", "", "token"),
        ("worker_pid", 1, "PID"),
        ("worker_pid", True, "PID"),
        ("worker_unit", "../bad.service", "unité"),
        ("worker_unit", "bad unit.service", "unité"),
        ("worker_unit", "legacy.scope", "unité"),
    ],
)
def test_encode_rejects_invalid_fields(field: str, value: object, error: str) -> None:
    with pytest.raises(readiness.ReadinessProtocolError, match=error):
        readiness.encode_message(_message(**{field: value}))


@pytest.mark.parametrize(
    ("field", "value", "error"),
    [
        ("instance_id", "other-attempt", "instance"),
        ("token", "wrong-token", "jeton"),
        ("worker_unit", "other.service", "unité"),
        ("worker_pid", 0, "PID"),
        ("version", 99, "version"),
    ],
)
def test_decode_rejects_untrusted_identity(field: str, value: object, error: str) -> None:
    payload = json.loads(readiness.encode_message(_message()))
    payload[field] = value
    with pytest.raises(readiness.ReadinessProtocolError, match=error):
        _decode(json.dumps(payload).encode())


@pytest.mark.parametrize(
    "payload",
    [
        b"",
        b"not-json",
        b"[]",
        b'{"version":1,"version":1}',
        b'{"version":true}',
        b" " * (readiness.MAX_MESSAGE_BYTES + 1),
    ],
)
def test_decode_rejects_malformed_or_oversized_payload(payload: bytes) -> None:
    with pytest.raises(readiness.ReadinessProtocolError):
        _decode(payload)


def test_decode_rejects_unknown_or_missing_fields() -> None:
    payload = json.loads(readiness.encode_message(_message()))
    del payload["token"]
    with pytest.raises(readiness.ReadinessProtocolError, match="schéma"):
        _decode(json.dumps(payload).encode())


def test_encode_rejects_oversized_message(monkeypatch: pytest.MonkeyPatch) -> None:
    message = _message()
    payload = readiness.encode_message(message)
    monkeypatch.setattr(readiness, "MAX_MESSAGE_BYTES", len(payload) - 1)
    with pytest.raises(readiness.ReadinessProtocolError, match="volumineux"):
        readiness.encode_message(message)
