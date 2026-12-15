"""Codec strict du message de readiness systemd; aucun I/O de socket ici."""

from __future__ import annotations

import hmac
import json
import re
from dataclasses import dataclass

PROTOCOL_VERSION = 2
MAX_MESSAGE_BYTES = 4096
_WORKER_UNIT_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9:_.-]*\.service\Z")


class ReadinessProtocolError(ValueError):
    """Message de readiness absent, malformé ou non authentifié."""


@dataclass(frozen=True, slots=True)
class ReadinessMessage:
    """Identité publiée par le worker après son démarrage dans l'unité systemd."""

    instance_id: str
    token: str
    worker_pid: int
    worker_unit: str


def _validate_text(value: object, field: str, *, maximum: int = 256) -> str:
    if not isinstance(value, str) or not value or len(value) > maximum:
        raise ReadinessProtocolError(f"champ {field} invalide")
    if any(ord(character) < 32 for character in value):
        raise ReadinessProtocolError(f"champ {field} contient un caractère de contrôle")
    return value


def encode_message(message: ReadinessMessage) -> bytes:
    """Encode un message canonique et borné."""
    instance_id = _validate_text(message.instance_id, "instance_id")
    token = _validate_text(message.token, "token", maximum=512)
    worker_unit = _validate_text(message.worker_unit, "worker_unit")
    if not _WORKER_UNIT_RE.fullmatch(worker_unit):
        raise ReadinessProtocolError("nom d'unité worker invalide")
    if (
        isinstance(message.worker_pid, bool)
        or not isinstance(message.worker_pid, int)
        or message.worker_pid <= 1
    ):
        raise ReadinessProtocolError("PID worker invalide")
    payload = json.dumps(
        {
            "version": PROTOCOL_VERSION,
            "instance_id": instance_id,
            "token": token,
            "worker_pid": message.worker_pid,
            "worker_unit": worker_unit,
        },
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    if len(payload) > MAX_MESSAGE_BYTES:
        raise ReadinessProtocolError("message readiness trop volumineux")
    return payload


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ReadinessProtocolError("clé JSON dupliquée")
        result[key] = value
    return result


def decode_message(
    payload: bytes,
    *,
    expected_instance_id: str,
    expected_token: str,
    expected_worker_unit: str,
) -> ReadinessMessage:
    """Décode et authentifie le message contre les attentes de la tentative."""
    if not isinstance(payload, bytes) or not payload or len(payload) > MAX_MESSAGE_BYTES:
        raise ReadinessProtocolError("taille du message readiness invalide")
    try:
        raw = json.loads(payload.decode("utf-8"), object_pairs_hook=_unique_object)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ReadinessProtocolError("JSON readiness invalide") from error
    if not isinstance(raw, dict):
        raise ReadinessProtocolError("objet readiness attendu")
    required = {"version", "instance_id", "token", "worker_pid", "worker_unit"}
    if set(raw) != required:
        raise ReadinessProtocolError("schéma readiness inattendu")
    if type(raw["version"]) is not int or raw["version"] != PROTOCOL_VERSION:
        raise ReadinessProtocolError("version readiness non prise en charge")
    instance_id = _validate_text(raw["instance_id"], "instance_id")
    token = _validate_text(raw["token"], "token", maximum=512)
    worker_unit = _validate_text(raw["worker_unit"], "worker_unit")
    pid = raw["worker_pid"]
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 1:
        raise ReadinessProtocolError("PID worker invalide")
    if not _WORKER_UNIT_RE.fullmatch(worker_unit):
        raise ReadinessProtocolError("nom d'unité worker invalide")
    if not hmac.compare_digest(instance_id, expected_instance_id):
        raise ReadinessProtocolError("instance readiness inattendue")
    if not hmac.compare_digest(token, expected_token):
        raise ReadinessProtocolError("jeton readiness invalide")
    if not hmac.compare_digest(worker_unit, expected_worker_unit):
        raise ReadinessProtocolError("unité worker readiness inattendu")
    return ReadinessMessage(instance_id, token, pid, worker_unit)


def decode_message_from_peer(
    payload: bytes,
    *,
    peer_pid: int,
    expected_instance_id: str,
    expected_token: str,
    expected_worker_unit: str,
) -> ReadinessMessage:
    """Authentifie le protocole et lie le PID déclaré au PID noyau du pair."""
    if isinstance(peer_pid, bool) or not isinstance(peer_pid, int) or peer_pid <= 1:
        raise ReadinessProtocolError("PID du pair readiness invalide")
    message = decode_message(
        payload,
        expected_instance_id=expected_instance_id,
        expected_token=expected_token,
        expected_worker_unit=expected_worker_unit,
    )
    if message.worker_pid != peer_pid:
        raise ReadinessProtocolError("PID worker déclaré différent du PID réel du pair")
    return message
