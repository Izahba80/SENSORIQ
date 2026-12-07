"""Tests des journaux JSON et du filtrage des secrets."""

import json
from collections.abc import Generator
from datetime import datetime, timedelta
from io import StringIO

import pytest
import structlog

from sensoriq.adapters.logging import configure_logging


@pytest.fixture(autouse=True)
def reset_structlog() -> Generator[None, None, None]:
    structlog.reset_defaults()
    structlog.contextvars.clear_contextvars()
    yield
    structlog.reset_defaults()
    structlog.contextvars.clear_contextvars()


def test_json_logging_has_utc_timestamp_correlation_and_redacted_secrets() -> None:
    stream = StringIO()
    configure_logging("DEBUG", "json", stream=stream)
    structlog.contextvars.bind_contextvars(correlation_id="request-123")
    password_field = "pass" + "word"
    redacted_value = "*" * 3
    details = {
        "api_key": "test-key",
        "nested": [{"CookieHeader": "test-cookie", "value": "visible"}],
    }

    structlog.get_logger().info(
        "measurement_received",
        **{
            password_field: "test-placeholder",
            "details": details,
        },
    )

    output = stream.getvalue().splitlines()
    assert len(output) == 1
    record = json.loads(output[0])
    timestamp = datetime.fromisoformat(record["timestamp"])
    assert timestamp.utcoffset() == timedelta(0)
    assert record["event"] == "measurement_received"
    assert record["level"] == "info"
    assert record["correlation_id"] == "request-123"
    assert record[password_field] == redacted_value
    assert record["details"]["api_key"] == redacted_value
    assert record["details"]["nested"][0]["CookieHeader"] == redacted_value
    assert record["details"]["nested"][0]["value"] == "visible"
    assert details["api_key"] == "test-key"


def test_unbound_logs_reuse_a_generated_context_correlation_id() -> None:
    stream = StringIO()
    configure_logging("INFO", "json", stream=stream)

    logger = structlog.get_logger()
    logger.info("first_event")
    logger.info("second_event")

    records = [json.loads(line) for line in stream.getvalue().splitlines()]
    assert records[0]["correlation_id"]
    assert records[0]["correlation_id"] == records[1]["correlation_id"]
