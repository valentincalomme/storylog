from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterable
from typing import Any, TypeAlias

from shop.telemetry.context import OrderContext, RequestContext

from storylog import LogContext, current_context
from storylog.asgi import ContextMiddleware, IncomingRequest

Build: TypeAlias = Callable[[IncomingRequest], LogContext | Iterable[LogContext]]


def run(
    scope: dict[str, Any], contexts: Build
) -> tuple[list[dict[str, object]], list[IncomingRequest]]:
    seen: list[dict[str, object]] = []
    requests: list[IncomingRequest] = []

    async def app(scope: Any, receive: Any, send: Any) -> None:
        seen.append(current_context())

    def build(request: IncomingRequest) -> LogContext | Iterable[LogContext]:
        requests.append(request)
        return contexts(request)

    async def receive() -> dict[str, Any]:
        return {"type": "http.request"}

    async def send(message: Any) -> None:
        return None

    asyncio.run(ContextMiddleware(app, contexts=build)(scope, receive, send))
    return seen, requests


def http(headers: list[tuple[bytes, bytes]]) -> dict[str, Any]:
    return {"type": "http", "method": "POST", "path": "/orders", "headers": headers}


def test_binds_the_context_for_the_request() -> None:
    seen, [request] = run(
        http([(b"X-Correlation-Id", b"req-9"), (b"accept", b"a"), (b"Accept", b"b")]),
        lambda request: RequestContext(correlation_id=request.headers["x-correlation-id"]),
    )
    assert seen == [{"correlation_id": "req-9"}]
    assert request == IncomingRequest(
        kind="http",
        method="POST",
        path="/orders",
        headers={"x-correlation-id": "req-9", "accept": "a, b"},
    )
    assert current_context() == {}  # unbound after the request


def test_binds_several_contexts_in_order() -> None:
    seen, _ = run(
        http([]),
        lambda request: [RequestContext(correlation_id="req-1"), OrderContext(order_id="o-1")],
    )
    assert seen == [{"correlation_id": "req-1", "order_id": "o-1"}]


def test_lifespan_passes_through() -> None:
    def fail(request: IncomingRequest) -> RequestContext:
        raise AssertionError("not called for lifespan")

    seen, requests = run({"type": "lifespan"}, fail)
    assert seen == [{}]
    assert requests == []


def test_websocket_requests_get_contexts_too() -> None:
    seen, [request] = run(
        {"type": "websocket", "path": "/live", "headers": []},
        lambda request: RequestContext(correlation_id="ws-1"),
    )
    assert seen == [{"correlation_id": "ws-1"}]
    assert (request.kind, request.method) == ("websocket", "GET")
