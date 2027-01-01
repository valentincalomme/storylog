"""Parse structured log records back into typed events. Needs ``storylog[pydantic]``."""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime

from storylog.event import Event
from storylog.formatters import LogFormat
from storylog.registry import EventRegistry
from storylog.schema import describe
from storylog.taxonomy import DEFAULT_NAME_PATTERN

try:
    from pydantic import TypeAdapter, ValidationError
except ImportError as error:
    msg = "storylog.parse needs pydantic; install storylog[pydantic]"
    raise ImportError(msg) from error

__all__ = [
    "EventParser",
    "LogFormat",
    "LoggedEvent",
    "Mismatch",
    "UnknownEventError",
    "format_mismatches",
]

# A line of storylog.TextFormatter: time, level, then the message and key=value pairs.
_TEXT_LINE = re.compile(r"(?P<time>\d{4}-\d\d-\d\dT\S+) +(?P<level>[A-Z]+) +(?P<rest>.*)")
_PAIR = re.compile(r' +(?P<key>[^\s="]+)=(?P<value>"(?:[^"\\]|\\.)*"|[^\s"]*)')


class UnknownEventError(LookupError):
    """The record's message is not a registered event name."""


@dataclass(frozen=True, slots=True)
class LoggedEvent:
    """An event read back from a log, with when it happened and the context it carried.

    ``context`` holds the values of the taxonomy's context dimensions found in the
    record, keyed by field name. It satisfies ``storylog.flows.Observation``, so
    parsed logs can be checked against flows and exported.
    """

    event: Event
    time: datetime | None
    context: dict[str, object]


@dataclass(frozen=True, slots=True)
class Mismatch:
    """A log line that looks like an event but does not fit the taxonomy.

    Attributes:
        line: The line number, counted from 1 across everything read.
        name: The record's message, when it has one.
        reason: Why it does not fit: not JSON, not in the taxonomy, or which fields
            are missing or of the wrong type.
    """

    line: int
    name: str | None
    reason: str

    def __str__(self) -> str:
        return f"line {self.line}: {self.name or '(no event name)'}: {self.reason}"


class EventParser:
    """Turn structured log records into events, using the registry as the schema.

    A field is read under its dimension alias or its name. Keys that are neither
    event fields nor context dimensions (level, logger, extras) are ignored. A missing
    field or a value of the wrong type raises ``pydantic.ValidationError``.

    ``read`` takes the lines of either formatter storylog ships: ``log_format="auto"``
    tells them apart line by line, ``"json"`` and ``"text"`` accept only one. Values
    read from text lines are strings, which validation converts to the field types.
    """

    def __init__(
        self,
        registry: EventRegistry,
        *,
        message_key: str = "message",
        time_key: str = "time",
        name_pattern: str = DEFAULT_NAME_PATTERN,
        log_format: LogFormat = "auto",
    ) -> None:
        self.registry = registry
        self._message_key = message_key
        self._time_key = time_key
        self._log_format = log_format
        self._name_pattern = re.compile(name_pattern)
        self._adapters: dict[str, TypeAdapter[Event]] = {
            name: TypeAdapter(event) for name, event in registry.items()
        }
        self._fields: dict[str, tuple[tuple[str, tuple[str, ...]], ...]] = {
            name: tuple(
                (field.name, _keys(field.name, field.dimension.alias if field.dimension else None))
                for field in registry.spec(name).fields
            )
            for name in registry
        }
        context_fields: dict[str, tuple[str, ...]] = {}
        for context in registry.contexts:
            for field in describe(context).fields:
                alias = field.dimension.alias if field.dimension else None
                context_fields[field.name] = _keys(field.name, alias)
        self._context_fields = context_fields

    @classmethod
    def from_package(
        cls,
        package: str,
        *,
        message_key: str = "message",
        time_key: str = "time",
        log_format: LogFormat = "auto",
    ) -> EventParser:
        """Build a parser for the taxonomy defined under ``package``."""
        return cls(
            EventRegistry.from_package(package),
            message_key=message_key,
            time_key=time_key,
            log_format=log_format,
        )

    def is_event(self, record: Mapping[str, object]) -> bool:
        """True when the record's message is a registered event name."""
        return record.get(self._message_key) in self._adapters

    def parse(self, record: Mapping[str, object]) -> Event:
        """The typed event a record describes."""
        name = record.get(self._message_key)
        if not isinstance(name, str) or name not in self._adapters:
            msg = f"{self._message_key}={name!r} is not a registered event"
            raise UnknownEventError(msg)
        values = {
            field: value
            for field, keys in self._fields[name]
            if (value := _first(record, keys)) is not _MISSING
        }
        return self._adapters[name].validate_python(values)

    def parse_logged(self, record: Mapping[str, object]) -> LoggedEvent:
        """The event, its time and its context values."""
        event = self.parse(record)
        context = {
            field: value
            for field, keys in self._context_fields.items()
            if (value := _first(record, keys)) is not _MISSING and value is not None
        }
        return LoggedEvent(event=event, time=_time(record.get(self._time_key)), context=context)

    def parse_json(self, line: str | bytes) -> Event:
        return self.parse(_load_object(line))

    def iter_json(self, lines: Iterable[str | bytes]) -> Iterator[Event]:
        """Parse JSON log lines, skipping records that are not events, such as lines
        from third-party libraries. Invalid events still raise."""
        for logged in self.iter_logged(lines):
            yield logged.event

    def iter_logged(self, lines: Iterable[str | bytes]) -> Iterator[LoggedEvent]:
        """Like ``iter_json``, keeping each event's time and context."""
        for line in lines:
            if line.strip():
                record = _load_object(line)
                if self.is_event(record):
                    yield self.parse_logged(record)

    def read(self, lines: Iterable[str | bytes]) -> Iterator[LoggedEvent | Mismatch]:
        """Read every line, and report the ones that do not fit instead of raising.

        Yields a LoggedEvent for each valid event, and a Mismatch for a line that is
        not a record in the expected format, an event whose fields do not validate,
        or a message that looks like an event name (it matches the name pattern) but
        is not in the taxonomy, such as an event that was renamed or removed. Other
        records, such as plain-string lines from libraries, and the indented lines
        that continue a text record, are skipped. This is what ``storylog report``
        and ``storylog export`` use, so one odd line does not stop a report.
        """
        for number, raw in enumerate(lines, start=1):
            line = raw.decode() if isinstance(raw, bytes) else raw
            if not line.strip():
                continue
            loaded = self._load(line.rstrip("\r\n"))
            if loaded is None:
                continue
            if isinstance(loaded, str):
                yield Mismatch(number, None, loaded)
                continue
            record = loaded
            name = record.get(self._message_key)
            if not isinstance(name, str):
                continue
            if name not in self._adapters:
                if self._name_pattern.fullmatch(name):
                    yield Mismatch(number, name, "not in the taxonomy")
                continue
            try:
                yield self.parse_logged(record)
            except ValidationError as error:
                yield Mismatch(number, name, _summary(error))
            except ValueError as error:
                yield Mismatch(number, name, f"{self._time_key}: {error}")

    def _load(self, line: str) -> dict[str, object] | str | None:
        """The record on a line, the reason it holds none, or None for a continuation."""
        log_format = self._log_format
        if log_format == "json" or (log_format == "auto" and line.lstrip().startswith("{")):
            try:
                loaded: object = json.loads(line)
            except ValueError:
                return "not JSON"
            if not isinstance(loaded, dict):
                return "not a JSON object"
            return loaded
        if line[:1].isspace():
            return None  # an indented line continues the text record above it
        record = _text_record(line, self._message_key, self._time_key)
        if record is None:
            return "not JSON or text" if log_format == "auto" else "not a text record"
        return record


def _text_record(line: str, message_key: str, time_key: str) -> dict[str, object] | None:
    """The record of a line that storylog.TextFormatter wrote, or None."""
    match = _TEXT_LINE.fullmatch(line)
    if match is None:
        return None
    rest = match["rest"]
    message, _, _ = rest.partition(" ")
    pairs: dict[str, object] = {}
    position = len(message)
    while position < len(rest):
        pair = _PAIR.match(rest, position)
        if pair is None:
            # Not an event name and pairs: a plain message, kept whole.
            message, pairs = rest, {}
            break
        value = pair["value"]
        pairs[pair["key"]] = json.loads(value) if value.startswith('"') else value
        position = pair.end()
    return {time_key: match["time"], "level": match["level"], message_key: message, **pairs}


def format_mismatches(mismatches: Iterable[Mismatch], *, top: int = 5) -> str:
    """A summary of lines that did not fit, grouped by event name and reason."""
    counts = Counter((m.name or "(no event name)", m.reason) for m in mismatches)
    total = counts.total()
    if not total:
        return ""
    lines = [f"{total} {'line' if total == 1 else 'lines'} did not match the taxonomy:"]
    lines += [
        f"  {count:>6}  {name}: {reason}" for (name, reason), count in counts.most_common(top)
    ]
    if len(counts) > top:
        lines.append(f"  and {len(counts) - top} other kinds")
    return "\n".join(lines)


def _summary(error: ValidationError) -> str:
    problems = [
        f"{'.'.join(map(str, problem['loc'])) or 'event'}: {problem['msg']}"
        for problem in error.errors(include_url=False)
    ]
    shown = "; ".join(problems[:2])
    return shown if len(problems) <= 2 else f"{shown}; and {len(problems) - 2} more"


_MISSING = object()


def _keys(name: str, alias: str | None) -> tuple[str, ...]:
    return (alias, name) if alias else (name,)


def _first(record: Mapping[str, object], keys: tuple[str, ...]) -> object:
    for key in keys:
        if key in record:
            return record[key]
    return _MISSING


def _time(value: object) -> datetime | None:
    if isinstance(value, str):
        return datetime.fromisoformat(value)
    if isinstance(value, int | float) and not isinstance(value, bool):
        return datetime.fromtimestamp(value, UTC)
    return None


def _load_object(line: str | bytes) -> dict[str, object]:
    record = json.loads(line)
    if not isinstance(record, dict):
        msg = "a JSON log line must be an object"
        raise TypeError(msg)
    return record
