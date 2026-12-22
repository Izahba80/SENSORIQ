"""Tests des journaux JSON et du filtrage des secrets."""

import json
from collections.abc import Generator
from datetime import datetime, timedelta
from io import StringIO

import pytest
import structlog

from sensoriq.adapters.logging import _redact, configure_logging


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
        "apiKey": "test-camel-key",
        "api-key": "test-hyphen-key",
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
    assert record["details"]["apiKey"] == redacted_value
    assert record["details"]["api-key"] == redacted_value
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


def test_inline_secrets_are_redacted_from_free_form_log_messages() -> None:
    stream = StringIO()
    configure_logging("INFO", "json", stream=stream)

    structlog.get_logger().error(
        "request failed token=secret-value Authorization:Bearer abc.def.ghi"
    )

    record = json.loads(stream.getvalue())
    assert "secret-value" not in record["event"]
    assert "abc.def.ghi" not in record["event"]
    assert "token=***" in record["event"]
    assert "Authorization:***" in record["event"]


def test_basic_authorization_header_is_fully_redacted() -> None:
    stream = StringIO()
    configure_logging("INFO", "json", stream=stream)

    structlog.get_logger().error("request failed Authorization: Basic dXNlcjpwYXNzd29yZA==")

    record = json.loads(stream.getvalue())
    assert "dXNlcjpwYXNzd29yZA==" not in record["event"]
    assert "Authorization: ***" in record["event"]


def test_digest_and_proxy_authorization_headers_are_fully_redacted() -> None:
    stream = StringIO()
    configure_logging("INFO", "json", stream=stream)

    logger = structlog.get_logger()
    logger.error(
        'request failed Authorization: Digest username="alice", realm="example", '
        'nonce="server-nonce", uri="/", response="digest-response-secret", '
        'qop=auth, nc=00000001, cnonce="digest-client-secret"'
    )
    logger.error(
        "proxy request failed Proxy-Authorization: NTLM "
        "TlRMTVNTUAABAAAAB4IIAAAAAAAAAAAAAAAAAAAAAAA="
    )

    records = [json.loads(line) for line in stream.getvalue().splitlines()]
    digest_event = records[0]["event"]
    proxy_event = records[1]["event"]
    assert "digest-response-secret" not in digest_event
    assert "digest-client-secret" not in digest_event
    assert "Authorization: ***" in digest_event
    assert "TlRMTVNTUAABAAAAB4IIAAAAAAAAAAAAAAAAAAAAAAA=" not in proxy_event
    assert "Proxy-Authorization: ***" in proxy_event


def test_quoted_inline_secrets_with_spaces_are_fully_redacted() -> None:
    stream = StringIO()
    configure_logging("INFO", "json", stream=stream)

    structlog.get_logger().error("request failed password=\"two words\" token='secret phrase'")

    record = json.loads(stream.getvalue())
    assert "two words" not in record["event"]
    assert "secret phrase" not in record["event"]
    assert "password=***" in record["event"]
    assert "token=***" in record["event"]


def test_json_text_secrets_with_quoted_keys_are_fully_redacted() -> None:
    stream = StringIO()
    configure_logging("INFO", "json", stream=stream)

    structlog.get_logger().error('request failed {"password": "secret phrase"}')

    record = json.loads(stream.getvalue())
    assert "secret phrase" not in record["event"]
    assert '"password": ***' in record["event"]


def test_tuple_values_are_recursively_redacted_without_mutating_input() -> None:
    stream = StringIO()
    configure_logging("INFO", "json", stream=stream)
    details = (
        {"accessToken": "tuple-secret-value"},
        {"value": "visible"},
    )

    structlog.get_logger().info("tuple_event", details=details)

    record = json.loads(stream.getvalue())
    assert record["details"][0]["accessToken"] == "***"
    assert record["details"][1]["value"] == "visible"
    assert details[0]["accessToken"] == "tuple-secret-value"


def test_console_logging_also_redacts_inline_secrets() -> None:
    stream = StringIO()
    configure_logging("INFO", "console", stream=stream)

    structlog.get_logger().warning("request failed password=console-secret-value")

    output = stream.getvalue()
    assert "console-secret-value" not in output
    assert "password=***" in output


def test_prefixed_and_header_secret_names_are_redacted_from_free_form_messages() -> None:
    stream = StringIO()
    configure_logging("INFO", "json", stream=stream)

    structlog.get_logger().error(
        "request failed client_secret=client-value access_token=access-value "
        "refresh_token=refresh-value x-api-key=header-value X-Auth-Token=auth-value"
    )

    record = json.loads(stream.getvalue())
    event = record["event"]
    for secret in (
        "client-value",
        "access-value",
        "refresh-value",
        "header-value",
        "auth-value",
    ):
        assert secret not in event
    assert "client_secret=***" in event
    assert "access_token=***" in event
    assert "refresh_token=***" in event
    assert "x-api-key=***" in event
    assert "X-Auth-Token=***" in event


def test_private_access_and_credential_fields_are_redacted_everywhere() -> None:
    stream = StringIO()
    configure_logging("INFO", "json", stream=stream)

    structlog.get_logger().error(
        "authentication failed private_key=private-value access-key=access-value "
        "credential=credential-value passwd=passwd-value passphrase=phrase-value",
        details={
            "private_key": "structured-private-value",
            "accessKey": "structured-access-value",
            "credential_payload": "structured-credential-value",
            "passwd": "structured-passwd-value",
            "passphrase": "structured-phrase-value",
            "status": "visible",
        },
    )

    record = json.loads(stream.getvalue())
    event = record["event"]
    for secret in (
        "private-value",
        "access-value",
        "credential-value",
        "passwd-value",
        "phrase-value",
    ):
        assert secret not in event
    assert "private_key=***" in event
    assert "access-key=***" in event
    assert "credential=***" in event
    assert "passwd=***" in event
    assert "passphrase=***" in event
    assert record["details"] == {
        "private_key": "***",
        "accessKey": "***",
        "credential_payload": "***",
        "passwd": "***",
        "passphrase": "***",
        "status": "visible",
    }


def test_pem_private_key_blocks_are_redacted_from_multiline_messages() -> None:
    stream = StringIO()
    configure_logging("INFO", "json", stream=stream)

    structlog.get_logger().error(
        "configuration failed; key material:\n"
        "-----BEGIN PRIVATE KEY-----\n"
        "private-key-payload-placeholder\n"
        "-----END PRIVATE KEY-----\n"
        "encrypted key:\n"
        "-----BEGIN ENCRYPTED PRIVATE KEY-----\n"
        "encrypted-key-payload-placeholder\n"
        "-----END ENCRYPTED PRIVATE KEY-----\n"
        "startup context remains visible"
    )

    record = json.loads(stream.getvalue())
    event = record["event"]
    assert "private-key-payload-placeholder" not in event
    assert "encrypted-key-payload-placeholder" not in event
    assert "BEGIN PRIVATE KEY" not in event
    assert "BEGIN ENCRYPTED PRIVATE KEY" not in event
    assert "***" in event
    assert "startup context remains visible" in event


def test_database_urls_and_exception_messages_are_redacted() -> None:
    stream = StringIO()
    configure_logging("INFO", "json", stream=stream)
    database_url = "postgresql://sensor_user:db-secret@db.internal:5432/sensoriq"
    error = RuntimeError(
        f"connection failed for {database_url}; access_token=exception-token"
    )

    structlog.get_logger().error(
        f"unable to open {database_url}",
        connection_string=database_url,
        database_url=database_url,
        exception=error,
    )

    record = json.loads(stream.getvalue())
    serialized = json.dumps(record)
    assert "sensor_user" not in serialized
    assert "db-secret" not in serialized
    assert "exception-token" not in serialized
    assert record["event"] == (
        "unable to open postgresql://***@db.internal:5432/sensoriq"
    )
    assert record["connection_string"] == "***"
    assert record["database_url"] == "***"
    assert record["exception"] == (
        "connection failed for postgresql://***@db.internal:5432/sensoriq; access_token=***"
    )
    assert _redact(error) == (
        "connection failed for postgresql://***@db.internal:5432/sensoriq; access_token=***"
    )
