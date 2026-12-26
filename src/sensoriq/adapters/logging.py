"""Configuration des journaux structurés et filtrage récursif des secrets."""

from __future__ import annotations

import logging
import re
import sys
from collections.abc import Mapping
from typing import TextIO, cast
from uuid import uuid4

import structlog
from structlog.types import EventDict, Processor

from sensoriq.application.settings import LogFormat, LogLevel

SECRET_KEY_PARTS = (
    "password",
    "secret",
    "token",
    "api_key",
    "authorization",
    "cookie",
    "private_key",
    "access_key",
    "credential",
    "passwd",
    "passphrase",
    "connection_string",
    "database_url",
)
INLINE_SECRET_PATTERN = re.compile(
    r"""(?i)(?<![A-Za-z0-9_])(["']?)([A-Za-z0-9_-]*(?:password|secret|token|api[_-]?key|private[_-]?key|access[_-]?key|credential|authorization|cookie|passwd|passphrase)[A-Za-z0-9_-]*)\1(\s*[:=]\s*)("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[^\s,;}\]]+)"""
)
BEARER_PATTERN = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]+=*")
PEM_PRIVATE_KEY_PATTERN = re.compile(
    r"-----BEGIN ((?:ENCRYPTED |RSA |EC |OPENSSH |DSA )?PRIVATE KEY)-----"
    r".*?-----END \1-----",
    re.IGNORECASE | re.DOTALL,
)
URL_USERINFO_PATTERN = re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://)[^/\s@]+@")
HTTP_AUTH_HEADER_PATTERN = re.compile(
    r"(?im)(?<![A-Za-z0-9_-])((?:proxy-)?authorization\s*[:=]\s*)[^\r\n]*"
)
LOG_LEVELS = {
    "DEBUG": logging.DEBUG,
    "INFO": logging.INFO,
    "WARNING": logging.WARNING,
    "ERROR": logging.ERROR,
}


def _redact_text(value: str) -> str:
    value = PEM_PRIVATE_KEY_PATTERN.sub("***", value)
    value = URL_USERINFO_PATTERN.sub(r"\1***@", value)
    value = HTTP_AUTH_HEADER_PATTERN.sub(r"\1***", value)
    value = BEARER_PATTERN.sub("Bearer ***", value)
    return INLINE_SECRET_PATTERN.sub(r"\1\2\1\3***", value)


def _redact(value: object) -> object:
    if isinstance(value, BaseException):
        return _redact_text(str(value))
    if isinstance(value, str):
        return _redact_text(value)
    if isinstance(value, Mapping):
        redacted: dict[str, object] = {}
        for key, nested_value in value.items():
            field_name = str(key)
            normalized_field_name = re.sub(r"[^a-z0-9]", "", field_name.casefold())
            if any(
                re.sub(r"[^a-z0-9]", "", part) in normalized_field_name for part in SECRET_KEY_PARTS
            ):
                redacted[field_name] = "***"
            else:
                redacted[field_name] = _redact(nested_value)
        return redacted
    if isinstance(value, list):
        return [_redact(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_redact(item) for item in value)
    return value


def _filter_secrets(
    logger: object,
    method_name: str,
    event_dict: EventDict,
) -> EventDict:
    del logger, method_name
    redacted = _redact(event_dict)
    if not isinstance(redacted, dict):
        raise TypeError("Le filtre des secrets doit produire un objet de journal.")
    return cast(EventDict, redacted)


def _ensure_correlation_id(
    logger: object,
    method_name: str,
    event_dict: EventDict,
) -> EventDict:
    del logger, method_name
    if not event_dict.get("correlation_id"):
        correlation_id = structlog.contextvars.get_contextvars().get("correlation_id")
        if correlation_id is None:
            correlation_id = str(uuid4())
            structlog.contextvars.bind_contextvars(correlation_id=correlation_id)
        event_dict["correlation_id"] = correlation_id
    return event_dict


def configure_logging(
    log_level: LogLevel = "INFO",
    log_format: LogFormat = "json",
    *,
    stream: TextIO | None = None,
) -> None:
    """Configure une ligne par événement avec timestamp UTC et secrets filtrés."""
    renderer: Processor
    if log_format == "json":
        renderer = structlog.processors.JSONRenderer()
    else:
        renderer = structlog.dev.ConsoleRenderer()

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.TimeStamper(fmt="iso", utc=True, key="timestamp"),
            structlog.processors.add_log_level,
            _ensure_correlation_id,
            _filter_secrets,
            renderer,
        ],
        wrapper_class=structlog.make_filtering_bound_logger(LOG_LEVELS[log_level]),
        logger_factory=structlog.PrintLoggerFactory(
            file=stream if stream is not None else sys.stderr
        ),
        cache_logger_on_first_use=False,
    )
