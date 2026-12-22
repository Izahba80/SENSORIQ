"""Security and schema tests for the Supervisor daemon RPC envelope."""

# ruff: noqa: S101

import json

import pytest

from benchmarks.s2_executions import supervisor_rpc as rpc

GENERATION_ID = "a" * 32
REQUEST_ID = "b" * 32
WORKER_UUID = "c" * 32


def _request(
    operation: str = "ping",
    arguments: dict[str, rpc.JsonValue] | None = None,
    **overrides: object,
) -> rpc.SupervisorRpcRequest:
    values: dict[str, object] = {
        "generation_id": GENERATION_ID,
        "request_id": REQUEST_ID,
        "operation": operation,
        "arguments": {} if arguments is None else arguments,
    }
    values.update(overrides)
    return rpc.SupervisorRpcRequest(**values)  # type: ignore[arg-type]


def _decode_request(payload: bytes) -> rpc.SupervisorRpcRequest:
    return rpc.decode_request(payload, expected_generation_id=GENERATION_ID)


def test_request_round_trip_and_canonical_encoding() -> None:
    request = _request("spawn_worker", {"worker_label": "pool-0", "max_jobs": 1})
    payload = rpc.encode_request(request)
    assert rpc.decode_request(payload, expected_generation_id=GENERATION_ID) == request
    assert payload == rpc.encode_request(request)


@pytest.mark.parametrize(
    ("operation", "arguments"),
    [
        ("not-an-operation", {}),
        ("ping", {"unexpected": True}),
        ("spawn_worker", {}),
        ("spawn_worker", {"worker_label": "pool", "unknown": 1}),
        ("spawn_worker", {"worker_label": "", "max_jobs": 1}),
        ("spawn_worker", {"worker_label": "pool", "max_jobs": True}),
        ("spawn_worker", {"worker_label": "pool", "heartbeat_s": 0}),
        ("spawn_worker", {"worker_label": "pool", "idle_exit": float("inf")}),
        ("spawn_worker", {"worker_label": "pool", "die_with_parent": 1}),
        ("spawn_worker", {"worker_label": "pool", "os_mechanism": "shell"}),
        ("kill_worker", {"worker_uuid": "../worker"}),
        ("wait_all", {"timeout_s": -1}),
        ("stats", {}),
        ("shutdown", {"force": True}),
    ],
)
def test_encode_rejects_invalid_operation_arguments(
    operation: str,
    arguments: dict[str, rpc.JsonValue],
) -> None:
    with pytest.raises(rpc.SupervisorRpcProtocolError):
        rpc.encode_request(_request(operation, arguments))


def test_decode_request_rejects_cross_generation() -> None:
    payload = json.loads(rpc.encode_request(_request()))
    payload["generation_id"] = "d" * 32
    with pytest.raises(rpc.SupervisorRpcProtocolError, match="autre génération"):
        _decode_request(json.dumps(payload).encode())


@pytest.mark.parametrize(
    "payload",
    [
        b"",
        b"not-json",
        b"[]",
        b'{"version":1,"version":1}',
        b'{"version":NaN}',
        b" " * (rpc.MAX_MESSAGE_BYTES + 1),
    ],
)
def test_decode_request_rejects_malformed_or_oversized_payload(payload: bytes) -> None:
    with pytest.raises(rpc.SupervisorRpcProtocolError):
        _decode_request(payload)


def test_decode_request_rejects_unknown_and_missing_fields() -> None:
    payload = json.loads(rpc.encode_request(_request()))
    del payload["request_id"]
    with pytest.raises(rpc.SupervisorRpcProtocolError, match="schéma"):
        _decode_request(json.dumps(payload).encode())


def test_decode_request_rejects_wrong_protocol_version() -> None:
    payload = json.loads(rpc.encode_request(_request()))
    payload["version"] = 2
    with pytest.raises(rpc.SupervisorRpcProtocolError, match="version"):
        _decode_request(json.dumps(payload).encode())


def test_request_rejects_invalid_ids_and_control_characters() -> None:
    with pytest.raises(rpc.SupervisorRpcProtocolError, match="generation_id"):
        rpc.encode_request(_request(generation_id="bad"))
    with pytest.raises(rpc.SupervisorRpcProtocolError, match="request_id"):
        rpc.encode_request(_request(request_id="bad"))
    with pytest.raises(rpc.SupervisorRpcProtocolError, match="contrôle"):
        rpc.encode_request(_request("spawn_worker", {"worker_label": "bad\nlabel"}))


def test_spawn_worker_arguments_are_normalized_and_bounded() -> None:
    request = _request(
        "spawn_worker",
        {
            "worker_label": "pool-1",
            "max_jobs": 4,
            "idle_exit": 2,
            "admission_timeout_s": 30.5,
            "heartbeat_s": 0.5,
            "cancel_poll_ms": 100,
            "poll_ms": 20,
            "preimport": "",
            "os_limit_mb": 512,
            "os_mechanism": "none",
            "die_with_parent": False,
        },
    )
    decoded = _decode_request(rpc.encode_request(request))
    assert decoded.arguments == request.arguments


def test_response_round_trip_for_json_result() -> None:
    response = rpc.SupervisorRpcResponse(
        GENERATION_ID,
        REQUEST_ID,
        {"workers": [{"worker_uuid": WORKER_UUID, "alive": True}], "count": 1},
    )
    payload = rpc.encode_response(response)
    decoded = rpc.decode_response(
        payload,
        expected_generation_id=GENERATION_ID,
        expected_request_id=REQUEST_ID,
    )
    assert decoded == response


def test_response_round_trip_for_sanitized_error() -> None:
    response = rpc.SupervisorRpcResponse(
        GENERATION_ID,
        REQUEST_ID,
        error=rpc.SupervisorRpcError("worker.not_found", "Worker inconnu", retryable=False),
    )
    decoded = rpc.decode_response(
        rpc.encode_response(response),
        expected_generation_id=GENERATION_ID,
        expected_request_id=REQUEST_ID,
    )
    assert decoded == response


def test_response_rejects_wrong_generation_and_request_correlation() -> None:
    response = rpc.SupervisorRpcResponse(GENERATION_ID, REQUEST_ID, {"ok": True})
    payload = rpc.encode_response(response)
    with pytest.raises(rpc.SupervisorRpcProtocolError, match="autre génération"):
        rpc.decode_response(
            payload,
            expected_generation_id="d" * 32,
            expected_request_id=REQUEST_ID,
        )
    with pytest.raises(rpc.SupervisorRpcProtocolError, match="ne correspondant pas"):
        rpc.decode_response(
            payload,
            expected_generation_id=GENERATION_ID,
            expected_request_id="e" * 32,
        )


@pytest.mark.parametrize(
    "result",
    [
        float("nan"),
        float("inf"),
        2**80,
        {1: "non-string key"},  # type: ignore[dict-item]
        {"nested": object()},  # type: ignore[dict-item]
    ],
)
def test_response_rejects_non_json_results(result: object) -> None:
    response = rpc.SupervisorRpcResponse(
        GENERATION_ID,
        REQUEST_ID,
        result,  # type: ignore[arg-type]
    )
    with pytest.raises(rpc.SupervisorRpcProtocolError):
        rpc.encode_response(response)


def test_response_rejects_oversized_result() -> None:
    response = rpc.SupervisorRpcResponse(
        GENERATION_ID,
        REQUEST_ID,
        {"large": "x" * rpc.MAX_MESSAGE_BYTES},
    )
    with pytest.raises(rpc.SupervisorRpcProtocolError):
        rpc.encode_response(response)


def test_response_rejects_error_with_result_and_bad_error_code() -> None:
    raw = {
        "version": rpc.PROTOCOL_VERSION,
        "generation_id": GENERATION_ID,
        "request_id": REQUEST_ID,
        "result": {"unexpected": True},
        "error": {"code": "bad.code", "message": "Failure", "retryable": False},
    }
    with pytest.raises(rpc.SupervisorRpcProtocolError, match="ne peut pas contenir"):
        rpc.decode_response(
            json.dumps(raw).encode(),
            expected_generation_id=GENERATION_ID,
            expected_request_id=REQUEST_ID,
        )
    with pytest.raises(rpc.SupervisorRpcProtocolError, match="code d'erreur"):
        rpc.encode_response(
            rpc.SupervisorRpcResponse(
                GENERATION_ID,
                REQUEST_ID,
                error=rpc.SupervisorRpcError("../secret", "Failure"),
            )
        )


def test_new_request_id_is_canonical_uuid_hex() -> None:
    assert len(rpc.new_request_id()) == 32
    assert all(character in "0123456789abcdef" for character in rpc.new_request_id())
