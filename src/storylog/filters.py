"""Logging filters that turn events and bound contexts into plain structured records."""

from __future__ import annotations

import copy
import logging
from collections.abc import Mapping

from storylog._compat import FilterResult
from storylog.context import bound_contexts, current_context
from storylog.event import Event
from storylog.sampling import CaseSampler
from storylog.schema import record_keys
from storylog.structured import fields_of

__all__ = ["ContextFilter", "EventFilter"]


class EventFilter(logging.Filter):
    """Turn a record whose message is an Event into a plain structured record.

    The record it returns has the event name as its message and every event field
    as a record attribute, written under the dimension's alias when it has one.
    That is where JSON formatters and OpenTelemetry logging handlers look for
    structured data. Records with any other message pass through.

    With a ``sampler``, events of tiers the sampler drops for their case are
    dropped from this handler. ``sample_by`` and ``rates`` build that sampler from
    plain values, which is what a logging configuration file can hold::

        "filters": {"events": {"()": "storylog.EventFilter",
                               "sample_by": "correlation_id", "rates": {"detail": 0.1}}}

    Attach it to handlers rather than loggers: a handler filter also sees records
    that propagate from child loggers. The filter returns a modified copy, so other
    handlers, such as the pytest capture handler, still receive the original event
    object.
    """

    def __init__(
        self,
        *,
        sampler: CaseSampler | None = None,
        sample_by: str | None = None,
        rates: Mapping[str, float] | None = None,
        use_aliases: bool = True,
    ) -> None:
        super().__init__()
        if sample_by is not None or rates is not None:
            if sampler is not None or sample_by is None or rates is None:
                msg = "pass either sampler, or both sample_by and rates"
                raise ValueError(msg)
            sampler = CaseSampler(sample_by, rates=dict(rates))
        self.sampler = sampler
        self.use_aliases = use_aliases

    def filter(self, record: logging.LogRecord) -> FilterResult:
        event = record.msg
        if not isinstance(event, Event):
            return True
        if self.sampler is not None and not self.sampler.keep(event, current_context()):
            return False
        unpacked = copy.copy(record)
        unpacked.msg = event.name
        unpacked.args = None
        values = fields_of(event)
        if self.use_aliases:
            keys = record_keys(type(event))
            unpacked.__dict__.update((keys[name], value) for name, value in values.items())
        else:
            unpacked.__dict__.update(values)
        return unpacked


class ContextFilter(logging.Filter):
    """Add the fields of every bound LogContext to every record, events or not.

    Records from third-party libraries get the context too, which is the point of a
    correlation id. A key the record already has, such as an event field or an
    ``extra`` key, is left alone, so the more specific value wins in whichever order
    the two filters run. Fields that are None are left out.

    Install it on the handler that formats in the logging thread. With a QueueHandler,
    that is the QueueHandler: the listener thread does not see the caller's context.
    """

    def __init__(self, *, use_aliases: bool = True) -> None:
        super().__init__()
        self.use_aliases = use_aliases

    def filter(self, record: logging.LogRecord) -> FilterResult:
        missing: dict[str, object] = {}
        for context in bound_contexts():
            keys = record_keys(type(context)) if self.use_aliases else None
            for name, value in fields_of(context).items():
                key = keys[name] if keys is not None else name
                if value is not None and key not in record.__dict__:
                    missing[key] = value
        if not missing:
            return True
        enriched = copy.copy(record)
        enriched.__dict__.update(missing)
        return enriched
