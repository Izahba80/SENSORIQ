"""Strict, generation-bound RPC envelope for the T-008 Supervisor daemon."""

from __future__ import annotations

import json
import math
import re
import uuid
from dataclasses import dataclass
from typing import TypeAlias

PROTOCOL_VERSION = 1
MAX_MESSAGE_BYTES = 64 * 1024
MAX_JSON_DEPTH = 16
MAX_JSON_ITEMS = 2048
_ID_RE = re.compile(r"[0-9a-f]{32}")
_ERROR_CODE_RE = re.compile(r"[a-z][a-z0-9_.-]{0,63}")

JsonScalar: TypeAlias = None | bool | int | float | str
JsonValue: TypeAlias = JsonScalar | list["JsonValue"] | dict[str, "JsonValue"]

_OPERATIONS = frozenset(
    {
        "ping",
        "status",
        "spawn_worker",
        "kill_worker",
        "wait_all",
        "list_workers",
        "stats",
        "shutdown",
    }
)
_OS_MECHANISMS = frozenset(
    {
        "none",
        "rlimit_as",
        "job_process_memory",
        "job_aggregate_memory",
    }
)


class SupervisorRpcProtocolError(ValueError):
    """An RPC frame is malformed, out of schema, or belongs to another generation."""


@dataclass(frozen=True, slots=True)
class SupervisorRpcRequest:
    """One command addressed to exactly one Supervisor generation."""

    generation_id: str
    request_id: str
    operation: str
    arguments: dict[str, JsonValue]


@dataclass(frozen=True, slots=True)
class SupervisorRpcError:
    """Sanitized error returned to an RPC client."""

    code: str
    message: str
    retryable: bool = False


@dataclass(frozen=True, slots=True)
class SupervisorRpcResponse:
    """One response correlated with the originating generation and request."""

    generation_id: str
    request_id: str
    result: JsonValue = None
    error: SupervisorRpcError | None = None


def new_request_id() -> str:
    """Create a random request identifier suitable for idempotency tracking."""
    return uuid.uuid4().hex


def _validate_identifier(value: object, field: str) -> str:
    if not isinstance(value, str) or not _ID_RE.fullmatch(value):
        raise SupervisorRpcProtocolError(f"identifiant {field} invalide")
    return value


def _validate_text(
    value: object,
    field: str,
    *,
    maximum: int,
    allow_empty: bool = False,
) -> str:
    if not isinstance(value, str) or len(value) > maximum:
        raise SupervisorRpcProtocolError(f"champ {field} invalide")
    if not allow_empty and not value:
        raise SupervisorRpcProtocolError(f"champ {field} vide")
    if any(ord(character) < 32 for character in value):
        raise SupervisorRpcProtocolError(f"champ {field} contient un caractère de contrôle")
    return value


def _validate_integer(
    value: object,
    field: str,
    *,
    minimum: int,
    maximum: int,
) -> int:
    if type(value) is not int or not minimum <= value <= maximum:
        raise SupervisorRpcProtocolError(
            f"champ {field} doit être un entier entre {minimum} et {maximum}"
        )
    return value


def _validate_number(
    value: object,
    field: str,
    *,
    minimum: float,
    maximum: float,
) -> int | float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise SupervisorRpcProtocolError(f"champ {field} doit être numérique")
    if value < minimum or value > maximum or (
        type(value) is float and not math.isfinite(value)
    ):
        raise SupervisorRpcProtocolError(f"champ {field} doit être fini et borné")
    return value


def _validate_arguments(operation: object, value: object) -> dict[str, JsonValue]:
    if not isinstance(operation, str) or operation not in _OPERATIONS:
        raise SupervisorRpcProtocolError("opération RPC inconnue")
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise SupervisorRpcProtocolError("arguments RPC doivent être un objet JSON")

    arguments = value
    if operation in {"ping", "status", "list_workers", "shutdown"}:
        if arguments:
            raise SupervisorRpcProtocolError(f"arguments inattendus pour {operation}")
        return {}

    if operation == "spawn_worker":
        required = {"worker_label"}
        optional = {
            "max_jobs",
            "idle_exit",
            "admission_timeout_s",
            "heartbeat_s",
            "cancel_poll_ms",
            "poll_ms",
            "preimport",
            "os_limit_mb",
            "os_mechanism",
            "die_with_parent",
        }
        if not required.issubset(arguments) or not set(arguments).issubset(required | optional):
            raise SupervisorRpcProtocolError("schéma spawn_worker invalide")
        normalized: dict[str, JsonValue] = {
            "worker_label": _validate_text(arguments["worker_label"], "worker_label", maximum=128)
        }
        if "max_jobs" in arguments:
            normalized["max_jobs"] = _validate_integer(
                arguments["max_jobs"], "max_jobs", minimum=0, maximum=1_000_000
            )
        if "idle_exit" in arguments:
            normalized["idle_exit"] = _validate_number(
                arguments["idle_exit"], "idle_exit", minimum=0, maximum=86_400
            )
        if "admission_timeout_s" in arguments:
            normalized["admission_timeout_s"] = _validate_number(
                arguments["admission_timeout_s"],
                "admission_timeout_s",
                minimum=0,
                maximum=86_400,
            )
        if "heartbeat_s" in arguments:
            normalized["heartbeat_s"] = _validate_number(
                arguments["heartbeat_s"], "heartbeat_s", minimum=0.001, maximum=3_600
            )
        for field in ("cancel_poll_ms", "poll_ms"):
            if field in arguments:
                normalized[field] = _validate_integer(
                    arguments[field], field, minimum=1, maximum=60_000
                )
        if "preimport" in arguments:
            normalized["preimport"] = _validate_text(
                arguments["preimport"], "preimport", maximum=512, allow_empty=True
            )
        if "os_limit_mb" in arguments:
            normalized["os_limit_mb"] = _validate_integer(
                arguments["os_limit_mb"], "os_limit_mb", minimum=0, maximum=1_000_000
            )
        if "os_mechanism" in arguments:
            mechanism = _validate_text(arguments["os_mechanism"], "os_mechanism", maximum=64)
            if mechanism not in _OS_MECHANISMS:
                raise SupervisorRpcProtocolError("os_mechanism non pris en charge")
            normalized["os_mechanism"] = mechanism
        if "die_with_parent" in arguments:
            if type(arguments["die_with_parent"]) is not bool:
                raise SupervisorRpcProtocolError("die_with_parent doit être booléen")
            normalized["die_with_parent"] = arguments["die_with_parent"]
        return normalized

    if operation == "kill_worker":
        required = {"worker_uuid"}
        optional = {"reason"}
        if not required.issubset(arguments) or not set(arguments).issubset(required | optional):
            raise SupervisorRpcProtocolError("schéma kill_worker invalide")
        kill_arguments: dict[str, JsonValue] = {
            "worker_uuid": _validate_identifier(arguments["worker_uuid"], "worker_uuid")
        }
        if "reason" in arguments:
            kill_arguments["reason"] = _validate_text(
                arguments["reason"], "reason", maximum=64
            )
        return kill_arguments

    if operation == "wait_all":
        if set(arguments) != {"timeout_s"}:
            raise SupervisorRpcProtocolError("schéma wait_all invalide")
        return {
            "timeout_s": _validate_number(
                arguments["timeout_s"], "timeout_s", minimum=0, maximum=86_400
            )
        }

    if operation == "stats":
        if set(arguments) != {"worker_uuid"}:
            raise SupervisorRpcProtocolError("schéma stats invalide")
        return {
            "worker_uuid": _validate_identifier(arguments["worker_uuid"], "worker_uuid")
        }

    raise SupervisorRpcProtocolError("opération RPC non prise en charge")


def _validate_json_value(
    value: object,
    *,
    depth: int = 0,
    budget: list[int] | None = None,
) -> JsonValue:
    if budget is None:
        budget = [MAX_JSON_ITEMS]
    budget[0] -= 1
    if budget[0] < 0 or depth > MAX_JSON_DEPTH:
        raise SupervisorRpcProtocolError("résultat RPC trop complexe")
    if value is None or type(value) is bool:
        return value
    if type(value) is int:
        if not -(2**63) <= value <= 2**63 - 1:
            raise SupervisorRpcProtocolError("entier JSON hors limites")
        return value
    if type(value) is float:
        if not math.isfinite(value):
            raise SupervisorRpcProtocolError("nombre JSON non fini")
        return value
    if isinstance(value, str):
        if len(value) > 8_192 or any(ord(character) < 32 for character in value):
            raise SupervisorRpcProtocolError("chaîne de résultat RPC invalide")
        return value
    if type(value) is list:
        if len(value) > MAX_JSON_ITEMS:
            raise SupervisorRpcProtocolError("liste de résultat RPC trop volumineuse")
        return [
            _validate_json_value(item, depth=depth + 1, budget=budget)
            for item in value
        ]
    if type(value) is dict:
        if len(value) > MAX_JSON_ITEMS:
            raise SupervisorRpcProtocolError("objet de résultat RPC trop volumineux")
        normalized: dict[str, JsonValue] = {}
        for key, item in value.items():
            if not isinstance(key, str) or not key or len(key) > 256:
                raise SupervisorRpcProtocolError("clé de résultat RPC invalide")
            normalized[key] = _validate_json_value(item, depth=depth + 1, budget=budget)
        return normalized
    raise SupervisorRpcProtocolError(f"type de résultat RPC non autorisé : {type(value).__name__}")


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise SupervisorRpcProtocolError("clé JSON RPC dupliquée")
        result[key] = value
    return result


def _reject_constant(value: str) -> None:
    raise SupervisorRpcProtocolError(f"constante JSON non autorisée : {value}")


def _decode_object(payload: bytes) -> dict[str, object]:
    if not isinstance(payload, bytes) or not payload or len(payload) > MAX_MESSAGE_BYTES:
        raise SupervisorRpcProtocolError("taille de message RPC invalide")
    try:
        raw = json.loads(
            payload.decode("utf-8"),
            object_pairs_hook=_unique_object,
            parse_constant=_reject_constant,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as error:
        raise SupervisorRpcProtocolError("JSON RPC invalide") from error
    if not isinstance(raw, dict):
        raise SupervisorRpcProtocolError("objet JSON RPC attendu")
    return raw


def encode_request(request: SupervisorRpcRequest) -> bytes:
    """Serialize and validate a generation-bound RPC request."""
    generation_id = _validate_identifier(request.generation_id, "generation_id")
    request_id = _validate_identifier(request.request_id, "request_id")
    arguments = _validate_arguments(request.operation, request.arguments)
    payload = json.dumps(
        {
            "version": PROTOCOL_VERSION,
            "generation_id": generation_id,
            "request_id": request_id,
            "operation": request.operation,
            "arguments": arguments,
        },
        separators=(",", ":"),
        sort_keys=True,
        allow_nan=False,
    ).encode("utf-8")
    if len(payload) > MAX_MESSAGE_BYTES:
        raise SupervisorRpcProtocolError("requête RPC trop volumineuse")
    return payload


def decode_request(
    payload: bytes,
    *,
    expected_generation_id: str,
) -> SupervisorRpcRequest:
    """Decode a request and reject messages addressed to another generation."""
    raw = _decode_object(payload)
    if set(raw) != {"version", "generation_id", "request_id", "operation", "arguments"}:
        raise SupervisorRpcProtocolError("schéma de requête RPC inattendu")
    if type(raw["version"]) is not int or raw["version"] != PROTOCOL_VERSION:
        raise SupervisorRpcProtocolError("version de protocole RPC non prise en charge")
    generation_id = _validate_identifier(raw["generation_id"], "generation_id")
    expected = _validate_identifier(expected_generation_id, "generation_id attendu")
    if generation_id != expected:
        raise SupervisorRpcProtocolError("requête RPC adressée à une autre génération")
    request_id = _validate_identifier(raw["request_id"], "request_id")
    operation = raw["operation"]
    arguments = _validate_arguments(operation, raw["arguments"])
    return SupervisorRpcRequest(generation_id, request_id, operation, arguments)


def _encode_error(error: SupervisorRpcError) -> dict[str, JsonValue]:
    if not isinstance(error, SupervisorRpcError):
        raise SupervisorRpcProtocolError("erreur RPC invalide")
    if not isinstance(error.code, str) or not _ERROR_CODE_RE.fullmatch(error.code):
        raise SupervisorRpcProtocolError("code d'erreur RPC invalide")
    message = _validate_text(error.message, "error.message", maximum=512)
    if type(error.retryable) is not bool:
        raise SupervisorRpcProtocolError("error.retryable doit être booléen")
    return {"code": error.code, "message": message, "retryable": error.retryable}


def encode_response(response: SupervisorRpcResponse) -> bytes:
    """Serialize a success or sanitized error response."""
    generation_id = _validate_identifier(response.generation_id, "generation_id")
    request_id = _validate_identifier(response.request_id, "request_id")
    if response.error is not None:
        result: JsonValue = None
        error = _encode_error(response.error)
    else:
        result = _validate_json_value(response.result)
        error = None
    payload = json.dumps(
        {
            "version": PROTOCOL_VERSION,
            "generation_id": generation_id,
            "request_id": request_id,
            "result": result,
            "error": error,
        },
        separators=(",", ":"),
        sort_keys=True,
        allow_nan=False,
    ).encode("utf-8")
    if len(payload) > MAX_MESSAGE_BYTES:
        raise SupervisorRpcProtocolError("réponse RPC trop volumineuse")
    return payload


def decode_response(
    payload: bytes,
    *,
    expected_generation_id: str,
    expected_request_id: str,
) -> SupervisorRpcResponse:
    """Decode a response and enforce generation and request correlation."""
    raw = _decode_object(payload)
    if set(raw) != {"version", "generation_id", "request_id", "result", "error"}:
        raise SupervisorRpcProtocolError("schéma de réponse RPC inattendu")
    if type(raw["version"]) is not int or raw["version"] != PROTOCOL_VERSION:
        raise SupervisorRpcProtocolError("version de protocole RPC non prise en charge")
    generation_id = _validate_identifier(raw["generation_id"], "generation_id")
    request_id = _validate_identifier(raw["request_id"], "request_id")
    if generation_id != _validate_identifier(expected_generation_id, "generation_id attendu"):
        raise SupervisorRpcProtocolError("réponse RPC issue d'une autre génération")
    if request_id != _validate_identifier(expected_request_id, "request_id attendu"):
        raise SupervisorRpcProtocolError("réponse RPC ne correspondant pas à la requête")

    raw_error = raw["error"]
    result: JsonValue = None
    error: SupervisorRpcError | None = None
    if raw_error is None:
        result = _validate_json_value(raw["result"])
    else:
        if raw["result"] is not None:
            raise SupervisorRpcProtocolError(
                "une réponse en erreur ne peut pas contenir de résultat"
            )
        if not isinstance(raw_error, dict) or set(raw_error) != {
            "code",
            "message",
            "retryable",
        }:
            raise SupervisorRpcProtocolError("schéma d'erreur RPC inattendu")
        code = raw_error["code"]
        if not isinstance(code, str) or not _ERROR_CODE_RE.fullmatch(code):
            raise SupervisorRpcProtocolError("code d'erreur RPC invalide")
        message = _validate_text(raw_error["message"], "error.message", maximum=512)
        retryable = raw_error["retryable"]
        if type(retryable) is not bool:
            raise SupervisorRpcProtocolError("error.retryable doit être booléen")
        error = SupervisorRpcError(code, message, retryable)
    return SupervisorRpcResponse(generation_id, request_id, result, error)
