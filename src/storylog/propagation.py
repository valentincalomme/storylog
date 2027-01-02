"""Carry bound contexts to other processes, in HTTP headers or message metadata.

Contexts bind through contextvars, so they follow work within one process. A call to
another service or a message on a queue starts over in a new process. To keep one case
id across both, the sender injects its bound contexts into the outgoing headers, and the
receiver extracts the context and binds it::

    # the API, when it publishes a job
    queue.publish(body, headers=inject())

    # the worker, for each message
    with bind_context(extract(message.headers, JobContext) or JobContext(job_id=new_id())):
        handle(message)

The values travel in the W3C ``baggage`` header, the one OpenTelemetry propagates, under
the keys they have in log records. Entries that other code put in the header stay.
Baggage goes wherever the headers go, so inject only into calls to your own services,
and never bind a secret in a context.

``traceparent`` reads the W3C trace context header, for a trace id in a request context.
"""

from __future__ import annotations

import dataclasses
import enum
import re
from collections.abc import Iterable, Mapping, MutableMapping
from dataclasses import dataclass
from typing import Literal, TypeVar, get_args, get_origin
from urllib.parse import quote, unquote

from storylog.context import LogContext, bound_contexts
from storylog.schema import describe, record_keys
from storylog.structured import fields_of

__all__ = ["BAGGAGE", "TRACEPARENT", "TraceParent", "extract", "inject", "traceparent"]

BAGGAGE = "baggage"
TRACEPARENT = "traceparent"

C = TypeVar("C", bound=LogContext)


def inject(
    carrier: MutableMapping[str, str] | None = None,
    *,
    contexts: Iterable[type[LogContext]] | None = None,
) -> MutableMapping[str, str]:
    """Write the bound contexts into the ``baggage`` header of ``carrier``, and return it.

    Args:
        carrier: Headers to add to, such as a dict for an HTTP client or a message's
            metadata. A new dict when left out.
        contexts: Only these context types. Every bound context when left out.

    An inner binding wins on shared keys, as in log records. None values are left out.
    Without bound values the carrier is returned unchanged.
    """
    carrier = {} if carrier is None else carrier
    wanted = tuple(contexts) if contexts is not None else None
    values: dict[str, str] = {}
    for context in bound_contexts():
        if wanted is not None and not isinstance(context, wanted):
            continue
        keys = record_keys(type(context))
        for name, value in fields_of(context).items():
            if value is not None:
                values[keys[name]] = _encode(value)
    if not values:
        return carrier
    found = _find(carrier, BAGGAGE)
    header_key, existing = found if found is not None else (BAGGAGE, "")
    kept = [member for member in _split(existing) if _member_key(member) not in values]
    ours = [f"{key}={quote(value, safe='')}" for key, value in values.items()]
    carrier[header_key] = ",".join([*kept, *ours])
    return carrier


def extract(carrier: Mapping[str, str], context: type[C]) -> C | None:
    """The ``context`` that the carrier's ``baggage`` header describes, or None.

    None when the header is missing, when a field without a default is missing, or
    when a value does not convert to its field's type, so a message from an older
    sender or a request from outside never fails because of its headers. Keys that
    belong to other contexts or to other code are ignored.

    Raises:
        TypeError: when a field's type cannot be read from text. Supported: str, int,
            float, bool, enums and Literal values.
    """
    found = _find(carrier, BAGGAGE)
    if found is None:
        return None
    values: dict[str, str] = {}
    for member in _split(found[1]):
        key, sep, rest = member.partition("=")
        if sep:
            values[key.strip()] = unquote(rest.split(";", 1)[0].strip())
    keys = record_keys(context)
    required = {
        field.name
        for field in dataclasses.fields(context)
        if field.default is dataclasses.MISSING and field.default_factory is dataclasses.MISSING
    }
    arguments: dict[str, object] = {}
    for field in describe(context).fields:
        raw = values.get(keys[field.name])
        if raw is None:
            if field.name in required:
                return None
            continue
        try:
            arguments[field.name] = _decode(raw, field.annotation)
        except ValueError:
            return None
    if not arguments:
        return None
    return context(**arguments)


@dataclass(frozen=True, slots=True)
class TraceParent:
    """The W3C ``traceparent`` header: the trace, the calling span, and whether it is sampled."""

    trace_id: str
    parent_id: str
    sampled: bool


_TRACEPARENT = re.compile(
    r"(?P<version>[0-9a-f]{2})-(?P<trace>[0-9a-f]{32})-(?P<parent>[0-9a-f]{16})-(?P<flags>[0-9a-f]{2})(?P<rest>-.*)?"
)


def traceparent(carrier: Mapping[str, str]) -> TraceParent | None:
    """The trace context of incoming headers, or None when it is missing or malformed."""
    found = _find(carrier, TRACEPARENT)
    if found is None:
        return None
    match = _TRACEPARENT.fullmatch(found[1].strip())
    if match is None or match["version"] == "ff" or (match["version"] == "00" and match["rest"]):
        return None
    if set(match["trace"]) == {"0"} or set(match["parent"]) == {"0"}:
        return None
    return TraceParent(
        trace_id=match["trace"],
        parent_id=match["parent"],
        sampled=bool(int(match["flags"], 16) & 1),
    )


def _find(carrier: Mapping[str, str], name: str) -> tuple[str, str] | None:
    if name in carrier:
        return name, carrier[name]
    for key, value in carrier.items():
        if key.lower() == name:
            return key, value
    return None


def _split(header: str) -> list[str]:
    return [member.strip() for member in header.split(",") if member.strip()]


def _member_key(member: str) -> str:
    return member.partition("=")[0].strip()


def _encode(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, enum.Enum):
        return str(value.value)
    return str(value)


def _decode(raw: str, annotation: object) -> object:
    if annotation is str:
        return raw
    if annotation is bool:
        if raw not in ("true", "false"):
            msg = f"{raw!r} is not true or false"
            raise ValueError(msg)
        return raw == "true"
    if annotation is int or annotation is float:
        return annotation(raw)
    if isinstance(annotation, type) and issubclass(annotation, enum.Enum):
        for member in annotation:
            if str(member.value) == raw:
                return member
        msg = f"{raw!r} is not a {annotation.__name__}"
        raise ValueError(msg)
    if get_origin(annotation) is Literal:
        for option in get_args(annotation):
            if _encode(option) == raw:
                return option
        msg = f"{raw!r} is not one of {get_args(annotation)}"
        raise ValueError(msg)
    msg = (
        f"cannot read a {annotation!r} from a header; "
        "use str, int, float, bool, an enum or a Literal"
    )
    raise TypeError(msg)
