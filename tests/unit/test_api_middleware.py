"""Tests unitaires des middlewares ASGI de l'application."""

from __future__ import annotations

import asyncio
import json
from uuid import UUID

from starlette.types import Message, Receive, Scope, Send

from sensoriq.api.app import RequestBodyLimitMiddleware, RequestCorrelationMiddleware


def _websocket_scope() -> Scope:
    return {
        "type": "websocket",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "scheme": "ws",
        "path": "/socket",
        "raw_path": b"/socket",
        "query_string": b"",
        "headers": [],
        "server": ("localhost", 8000),
        "client": ("127.0.0.1", 12345),
        "root_path": "",
        "subprotocols": [],
    }


def test_correlation_middleware_replaces_conflicting_response_ids() -> None:
    async def exercise() -> tuple[list[Message], Scope]:
        sent: list[Message] = []
        scope: Scope = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": "/",
            "raw_path": b"/",
            "query_string": b"",
            "headers": [],
            "server": ("localhost", 8000),
            "client": ("127.0.0.1", 12345),
            "root_path": "",
        }

        async def receive() -> Message:
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message: Message) -> None:
            sent.append(message)

        async def downstream(
            inner_scope: Scope,
            inner_receive: Receive,
            inner_send: Send,
        ) -> None:
            assert inner_scope is scope
            await inner_send(
                {
                    "type": "http.response.start",
                    "status": 200,
                    "headers": [
                        (b"x-correlation-id", b"stale-id"),
                        (b"content-type", b"text/plain"),
                        (b"X-Correlation-ID", b"duplicate-id"),
                    ],
                }
            )
            await inner_send({"type": "http.response.body", "body": b"ok"})

        await RequestCorrelationMiddleware(downstream)(scope, receive, send)
        return sent, scope

    messages, scope = asyncio.run(exercise())
    response_start = next(
        message for message in messages if message["type"] == "http.response.start"
    )
    correlation_headers = [
        value for name, value in response_start["headers"] if name.lower() == b"x-correlation-id"
    ]

    assert len(correlation_headers) == 1
    correlation_id = correlation_headers[0].decode("ascii")
    assert str(UUID(correlation_id)) == correlation_id
    assert scope["state"]["correlation_id"] == correlation_id


def test_correlation_middleware_passes_websocket_scopes_through() -> None:
    async def exercise() -> tuple[list[Message], Scope]:
        scope = _websocket_scope()
        sent: list[Message] = []

        async def receive() -> Message:
            return {"type": "websocket.connect"}

        async def send(message: Message) -> None:
            sent.append(message)

        async def downstream(
            inner_scope: Scope,
            inner_receive: Receive,
            inner_send: Send,
        ) -> None:
            assert inner_scope is scope
            assert await inner_receive() == {"type": "websocket.connect"}
            await inner_send({"type": "websocket.accept"})

        await RequestCorrelationMiddleware(downstream)(scope, receive, send)
        return sent, scope

    messages, scope = asyncio.run(exercise())
    assert messages == [{"type": "websocket.accept"}]
    assert "state" not in scope


def test_body_limit_middleware_passes_websocket_scopes_through() -> None:
    async def exercise() -> list[Message]:
        scope = _websocket_scope()
        sent: list[Message] = []

        async def receive() -> Message:
            return {"type": "websocket.connect"}

        async def send(message: Message) -> None:
            sent.append(message)

        async def downstream(
            inner_scope: Scope,
            inner_receive: Receive,
            inner_send: Send,
        ) -> None:
            assert inner_scope is scope
            assert await inner_receive() == {"type": "websocket.connect"}
            await inner_send({"type": "websocket.accept"})

        await RequestBodyLimitMiddleware(
            downstream,
            max_body_bytes=3,
        )(scope, receive, send)
        return sent

    assert asyncio.run(exercise()) == [{"type": "websocket.accept"}]


def test_body_limit_validates_malformed_and_duplicate_content_lengths() -> None:
    async def exercise(
        content_length_values: tuple[bytes, ...],
    ) -> tuple[int, str | None, bool, bool]:
        sent: list[Message] = []
        receive_called = False
        downstream_called = False

        async def receive() -> Message:
            nonlocal receive_called
            receive_called = True
            return {"type": "http.request", "body": b"abc", "more_body": False}

        async def send(message: Message) -> None:
            sent.append(message)

        async def downstream(
            scope: Scope,
            inner_receive: Receive,
            inner_send: Send,
        ) -> None:
            nonlocal downstream_called
            downstream_called = True
            await inner_receive()
            await inner_send({"type": "http.response.start", "status": 204, "headers": []})
            await inner_send({"type": "http.response.body", "body": b""})

        scope: Scope = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/api/v1/workspaces",
            "raw_path": b"/api/v1/workspaces",
            "query_string": b"",
            "headers": [
                (b"host", b"localhost"),
                *((b"content-length", value) for value in content_length_values),
            ],
            "server": ("localhost", 8000),
            "client": ("127.0.0.1", 12345),
            "root_path": "",
        }
        await RequestBodyLimitMiddleware(downstream, max_body_bytes=3)(
            scope,
            receive,
            send,
        )
        response_start = next(
            message for message in sent if message["type"] == "http.response.start"
        )
        response_body = next(
            message.get("body", b"")
            for message in sent
            if message["type"] == "http.response.body"
        )
        code = json.loads(response_body)["code"] if response_body else None
        return response_start["status"], code, downstream_called, receive_called

    async def run() -> tuple[
        tuple[int, str | None, bool, bool],
        tuple[int, str | None, bool, bool],
        tuple[int, str | None, bool, bool],
        tuple[int, str | None, bool, bool],
        tuple[int, str | None, bool, bool],
    ]:
        malformed = await exercise((b"3x",))
        conflicting = await exercise((b"3", b"4"))
        identical_duplicates = await exercise((b"3", b"3"))
        identical_combined = await exercise((b"3, 3",))
        oversized = await exercise((b"9" * 5000,))
        return (
            malformed,
            conflicting,
            identical_duplicates,
            identical_combined,
            oversized,
        )

    malformed, conflicting, identical_duplicates, identical_combined, oversized = (
        asyncio.run(run())
    )
    assert malformed == (400, "request.content_length_invalid", False, False)
    assert conflicting == (400, "request.content_length_invalid", False, False)
    assert identical_duplicates == (204, None, True, True)
    assert identical_combined == (204, None, True, True)
    assert oversized == (413, "request.body_too_large", False, False)
