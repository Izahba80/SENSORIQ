"""Tests unitaires des middlewares ASGI de l'application."""

from __future__ import annotations

import asyncio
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
        value
        for name, value in response_start["headers"]
        if name.lower() == b"x-correlation-id"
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
