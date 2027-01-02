"""Ambient dimensions: values bound for a block of code and added to every log record."""

from collections.abc import Generator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import TypeVar

from storylog.structured import Structured, fields_of

__all__ = ["LogContext", "bind_context", "bound_contexts", "current_context"]


class LogContext(Structured):
    """Dimensions that hold for a block of code, such as a request or a job.

    Declare one like an event, without a name. Each field must be a dimension::

        class RequestContext(LogContext):
            correlation_id: CorrelationId
            trace_id: TraceId | None = None

    Bind it, typically in middleware. Every record logged inside the block carries
    its fields once a ContextFilter is installed on the handler::

        with bind_context(RequestContext(correlation_id=correlation_id)):
            response = await call_next(request)

    Contexts are also how events find their case when the case id is not one of
    their own fields: a flow grouped by ``order_id`` reads it from a bound
    ``OrderContext`` when the event does not carry it.
    """

    __slots__ = ()


C = TypeVar("C", bound=LogContext)

_BOUND: ContextVar[tuple[LogContext, ...]] = ContextVar("storylog_bound_contexts", default=())


@contextmanager
def bind_context(context: C) -> Generator[C, None, None]:
    """Bind a context for the duration of a ``with`` block.

    Bindings nest: an inner binding adds to the outer ones and wins on shared fields.
    The binding follows contextvars rules, so asyncio tasks started inside the block
    see it and plain threads do not.
    """
    token = _BOUND.set((*_BOUND.get(), context))
    try:
        yield context
    finally:
        _BOUND.reset(token)


def bound_contexts() -> tuple[LogContext, ...]:
    """The contexts bound right now, outermost first."""
    return _BOUND.get()


def current_context() -> dict[str, object]:
    """The merged fields of every bound context, by field name. None values are left out."""
    merged: dict[str, object] = {}
    for context in _BOUND.get():
        merged.update(
            (key, value) for key, value in fields_of(context).items() if value is not None
        )
    return merged
