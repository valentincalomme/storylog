"""Bind contexts for every request of an ASGI app, such as FastAPI or Starlette.

``ContextMiddleware`` calls your function once per HTTP or WebSocket request, binds the
contexts it returns, and runs the request inside them. Every event logged while the
request is handled, background tasks included, then carries them::

    def request_context(request: IncomingRequest) -> RequestContext:
        parent = traceparent(request.headers)
        return extract(request.headers, RequestContext) or RequestContext(
            correlation_id=request.headers.get("x-correlation-id") or uuid4().hex,
            trace_id=parent.trace_id if parent else None,
        )

    app = FastAPI()
    app.add_middleware(ContextMiddleware, contexts=request_context)

It is plain ASGI, so storylog depends on no web framework, and the whole request runs
in the task that bound the contexts. Lifespan events pass through.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterable, Mapping, MutableMapping
from contextlib import ExitStack
from dataclasses import dataclass
from typing import Any, TypeAlias

from storylog.context import LogContext, bind_context

__all__ = ["ASGIApp", "ContextMiddleware", "IncomingRequest", "Message", "Receive", "Scope", "Send"]

Scope: TypeAlias = MutableMapping[str, Any]
Message: TypeAlias = MutableMapping[str, Any]
Receive: TypeAlias = Callable[[], Awaitable[Message]]
Send: TypeAlias = Callable[[Message], Awaitable[None]]
ASGIApp: TypeAlias = Callable[[Scope, Receive, Send], Awaitable[None]]


@dataclass(frozen=True, slots=True)
class IncomingRequest:
    """What ContextMiddleware passes to your function.

    Attributes:
        kind: ``"http"`` or ``"websocket"``.
        method: The HTTP method; ``"GET"`` for a WebSocket handshake.
        path: The request path, without the query string.
        headers: Header values by lowercase name. Repeated headers are joined with ", ".
    """

    kind: str
    method: str
    path: str
    headers: Mapping[str, str]


class ContextMiddleware:
    """Bind the contexts ``contexts(request)`` returns, for the whole request.

    Args:
        app: The ASGI app to wrap. Frameworks pass it when you call ``add_middleware``.
        contexts: Builds the request's contexts: one LogContext, or several, bound in
            order so later ones win on shared fields. Keep it fast and make it total:
            it runs before every request, and an exception in it fails the request.
    """

    def __init__(
        self,
        app: ASGIApp,
        *,
        contexts: Callable[[IncomingRequest], LogContext | Iterable[LogContext]],
    ) -> None:
        self.app = app
        self.contexts = contexts

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        kind = scope.get("type")
        if kind not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        produced = self.contexts(_request(scope))
        contexts = (produced,) if isinstance(produced, LogContext) else tuple(produced)
        with ExitStack() as stack:
            for context in contexts:
                stack.enter_context(bind_context(context))
            await self.app(scope, receive, send)


def _request(scope: Scope) -> IncomingRequest:
    headers: dict[str, str] = {}
    raw_headers: Iterable[tuple[bytes, bytes]] = scope.get("headers") or ()
    for raw_name, raw_value in raw_headers:
        name = raw_name.decode("latin-1").lower()
        value = raw_value.decode("latin-1")
        headers[name] = f"{headers[name]}, {value}" if name in headers else value
    return IncomingRequest(
        kind=str(scope["type"]),
        method=str(scope.get("method", "GET")),
        path=str(scope.get("path", "")),
        headers=headers,
    )
