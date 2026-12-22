"""Tests unitaires du codec readiness systemd v3."""

# ruff: noqa: S101, S105

import json

import pytest
from benchmarks.s2_executions import readiness
from benchmarks.s2_executions.supervisor_identity import worker_unit_name

GENERATION_ID = "a" * 32
WORKER_UUID = "b" * 32
WORKER_UNIT = worker_unit_name(GENERATION_ID, WORKER_UUID)
SAMPLE_TOKEN = "test-token-value"


def _message(**overrides: object) -> readiness.ReadinessMessage:
    values: dict[str, object] = {
        "generation_id": GENERATION_ID,
        "worker_uuid": WORKER_UUID,
        "instance_id": "attempt-123",
        "token": SAMPLE_TOKEN,
        "worker_pid": 4242,
        "worker_unit": WORKER_UNIT,
    }
    values.update(overrides)
    if "worker_unit" not in overrides and (
        "generation_id" in overrides or "worker_uuid" in overrides
    ):
        try:
            values["worker_unit"] = worker_unit_name(
                str(values["generation_id"]),
                str(values["worker_uuid"]),
            )
        except ValueError:
            # Keep the valid baseline unit so encode_message rejects the bad ID itself.
            pass
    return readiness.ReadinessMessage(**values)  # type: ignore[arg-type]


def _decode(payload: bytes) -> readiness.ReadinessMessage:
    return readiness.decode_message(
        payload,
        expected_generation_id=GENERATION_ID,
        expected_worker_uuid=WORKER_UUID,
        expected_instance_id="attempt-123",
        expected_token=SAMPLE_TOKEN,
        expected_worker_unit=WORKER_UNIT,
    )


def test_readiness_message_round_trip() -> None:
    message = _message()
    decoded = _decode(readiness.encode_message(message))
    assert decoded == message


@pytest.mark.parametrize(
    ("field", "value", "error"),
    [
        ("generation_id", "bad-generation", "generation_id"),
        ("worker_uuid", "../worker", "worker_uuid"),
        ("instance_id", "", "instance_id"),
        ("token", "", "token"),
        ("worker_pid", 1, "PID"),
        ("worker_pid", True, "PID"),
        ("worker_unit", "../bad.service", "nom d'unité"),
        ("worker_unit", "bad unit.service", "nom d'unité"),
        ("worker_unit", "legacy.scope", "nom d'unité"),
    ],
)
def test_encode_rejects_invalid_fields(field: str, value: object, error: str) -> None:
    with pytest.raises(readiness.ReadinessProtocolError, match=error):
        readiness.encode_message(_message(**{field: value}))


@pytest.mark.parametrize(
    ("field", "value", "error"),
    [
        ("generation_id", "c" * 32, "génération"),
        ("worker_uuid", "d" * 32, "UUID worker"),
        ("instance_id", "other-attempt", "instance"),
        ("token", "wrong-token", "jeton"),
        ("worker_unit", "other.service", "unité"),
        ("worker_pid", 0, "PID"),
        ("version", 2, "version"),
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
        b'{"version":3,"version":3}',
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


def test_encode_rejects_worker_unit_not_bound_to_generation() -> None:
    with pytest.raises(readiness.ReadinessProtocolError, match="incohérent"):
        readiness.encode_message(_message(worker_unit="sensoriq-other.service"))


def test_encode_rejects_oversized_message(monkeypatch: pytest.MonkeyPatch) -> None:
    message = _message()
    payload = readiness.encode_message(message)
    monkeypatch.setattr(readiness, "MAX_MESSAGE_BYTES", len(payload) - 1)
    with pytest.raises(readiness.ReadinessProtocolError, match="volumineux"):
        readiness.encode_message(message)
