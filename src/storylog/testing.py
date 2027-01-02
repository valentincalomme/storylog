"""Capture logged events in tests, with or without pytest."""

from __future__ import annotations

import logging
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import TypeVar

from storylog.context import current_context
from storylog.event import Event
from storylog.flows import Flow, FlowReport

__all__ = ["CapturedEvent", "CapturedEvents", "capture_events"]

E = TypeVar("E", bound=Event)


@dataclass(frozen=True, slots=True)
class CapturedEvent:
    """One logged event with the level, logger and bound context of the call."""

    event: Event
    level: int
    logger: str
    context: dict[str, object]


class CapturedEvents:
    """The events logged while capturing, in order."""

    def __init__(self) -> None:
        self.captured: list[CapturedEvent] = []

    def of(self, event_type: type[E]) -> list[E]:
        """Events of one type, in order. ``of(Event)`` returns every event."""
        return [c.event for c in self.captured if isinstance(c.event, event_type)]

    def names(self) -> list[str]:
        """Every captured event name, in order."""
        return [c.event.name for c in self.captured]

    def level_mismatches(self) -> list[CapturedEvent]:
        """Events logged at a level other than the one their class declares."""
        return [c for c in self.captured if c.level != c.event.level]

    def report(self, flow: Flow) -> FlowReport:
        """Check the captured events against a flow, case by case."""
        return flow.check(self.captured)

    def trace(self, flow: Flow, case: object) -> list[str]:
        """The event names of one case of a flow, in order."""
        return [event.name for event in self.report(flow).traces.get(str(case), ())]

    def assert_conforms(self, flow: Flow) -> FlowReport:
        """Fail unless at least one case of the flow was captured and every case conforms."""
        report = self.report(flow)
        if report.cases == 0:
            msg = f"no case of flow {flow.name!r} was captured (grouped by {flow.case.name!r})"
            raise AssertionError(msg)
        if not report.ok:
            raise AssertionError(report.format())
        return report

    def clear(self) -> None:
        self.captured.clear()

    def __len__(self) -> int:
        return len(self.captured)


class _CaptureHandler(logging.Handler):
    def __init__(self, sink: CapturedEvents) -> None:
        super().__init__(logging.NOTSET)
        self._sink = sink

    def emit(self, record: logging.LogRecord) -> None:
        # Handlers run in the caller's context, so the bound context is the call's.
        if isinstance(record.msg, Event):
            self._sink.captured.append(
                CapturedEvent(record.msg, record.levelno, record.name, current_context())
            )


@contextmanager
def capture_events(
    level: int = logging.DEBUG,
    logger: str | None = None,
) -> Generator[CapturedEvents, None, None]:
    """Capture events that reach ``logger`` (the root logger by default).

    The logger level is lowered to ``level`` while capturing and restored after.
    Events from loggers with ``propagate = False`` never reach the root logger.
    Sampling on other handlers does not affect what is captured.
    """
    target = logging.getLogger(logger)
    captured = CapturedEvents()
    handler = _CaptureHandler(captured)
    previous_level = target.level
    target.addHandler(handler)
    target.setLevel(level)
    try:
        yield captured
    finally:
        target.removeHandler(handler)
        target.setLevel(previous_level)
