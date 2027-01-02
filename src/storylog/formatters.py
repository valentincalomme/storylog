"""Formatters for storylog records, and a one-call logging setup.

Both formatters write one record per line: its time, level and message, then every
structured field the filters put on it (event fields and bound contexts), and any
other ``extra`` key. ``storylog report`` and ``storylog export`` read both back.

``JsonFormatter``, for machines::

    {"time": "2026-12-20T21:22:42.676Z", "level": "INFO", "logger": "shop",
     "message": "order.placed", "order_id": "o-1"}            (on one line)

``TextFormatter``, for people reading the file, with the fields as ``key=value`` pairs
(logfmt): a value is quoted when it has a space, a quote or an ``=``, and left out when
it is None. A traceback follows on indented lines::

    2026-12-20T21:22:42.676Z INFO    order.placed order_id=o-1 correlation_id=r-7

``basic_config`` sets up the root logger with the filters and one of the two, which
is all most applications need.
"""

from __future__ import annotations

import json
import logging
import math
import os
import re
import sys
from collections.abc import Iterable, Mapping
from datetime import UTC, date, datetime, time, timedelta
from enum import Enum
from pathlib import Path
from typing import Literal, TextIO, TypeAlias

from storylog.dimension import RESERVED_NAMES
from storylog.filters import ContextFilter, EventFilter

__all__ = [
    "FORMAT_VARIABLE",
    "Format",
    "JsonFormatter",
    "LogFormat",
    "TextFormatter",
    "basic_config",
]

Format: TypeAlias = Literal["json", "text"]
"""What the formatters write: JSON lines, or readable text."""

LogFormat: TypeAlias = Literal["auto", "json", "text"]
"""What a reader accepts: one of the two formats, or either, told apart line by line."""

FORMAT_VARIABLE = "STORYLOG_FORMAT"
"""The environment variable ``basic_config`` reads when no format is given."""

HANDLER_NAME = "storylog"

_BARE = re.compile(r'[^\s="\\]+')


class JsonFormatter(logging.Formatter):
    """One JSON object per line: time, level, logger, message, then every field.

    Args:
        message_key: The key of the message, the event name for events.
        time_key: The key of the time, ISO 8601 in UTC with milliseconds.
        exclude: Record keys to leave out, such as another library's noisy extras.

    The defaults are the keys ``storylog report`` reads unless told otherwise. Values
    JSON has no type for are written as text: an enum as its value, a date or time in
    ISO 8601, a duration in seconds, anything else with ``str``. Non-finite floats
    are written as ``null``.
    """

    def __init__(
        self, *, message_key: str = "message", time_key: str = "time", exclude: Iterable[str] = ()
    ) -> None:
        super().__init__()
        self.message_key = message_key
        self.time_key = time_key
        self.exclude = frozenset(exclude)

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            self.time_key: _timestamp(record),
            "level": record.levelname,
            "logger": record.name,
            self.message_key: record.getMessage(),
        }
        payload.update(_fields(record, self.exclude))
        if record.exc_info:
            payload["exc_info"] = self.formatException(record.exc_info)
        if record.stack_info:
            payload["stack_info"] = self.formatStack(record.stack_info)
        try:
            return json.dumps(payload, default=_plain, ensure_ascii=False, allow_nan=False)
        except ValueError as exc:
            if not str(exc).startswith("Out of range float values"):
                raise
            return json.dumps(
                _json_value(payload), default=_plain, ensure_ascii=False, allow_nan=False
            )


class TextFormatter(logging.Formatter):
    """One readable line per record: time, level, message, then ``key=value`` pairs.

    The line is easy to read in a terminal or a file, and still easy to parse: the
    pairs follow the logfmt convention, and lines that continue a record (a traceback,
    a multi-line message) are indented.

    Args:
        exclude: Record keys to leave out, such as another library's noisy extras.
    """

    def __init__(self, *, exclude: Iterable[str] = ()) -> None:
        super().__init__()
        self.exclude = frozenset(exclude)

    def format(self, record: logging.LogRecord) -> str:
        first, *more = record.getMessage().split("\n")
        line = f"{_timestamp(record)} {record.levelname:<7} {first}"
        pairs = " ".join(
            f"{key}={_text(value)}"
            for key, value in _fields(record, self.exclude)
            if value is not None
        )
        if pairs:
            line = f"{line} {pairs}"
        # The rest of a multi-line message, then any traceback, on indented lines.
        if record.exc_info:
            more += self.formatException(record.exc_info).split("\n")
        if record.stack_info:
            more += self.formatStack(record.stack_info).split("\n")
        return "\n    ".join([line, *more])


def basic_config(
    *,
    format: Format | None = None,
    level: int | str = logging.INFO,
    stream: TextIO | None = None,
    filename: str | os.PathLike[str] | None = None,
    sample_by: str | None = None,
    rates: Mapping[str, float] | None = None,
) -> logging.Handler:
    """Log every record through storylog's filters and formatters. Call it once, at startup.

    Adds a handler to the root logger that writes to ``stream`` (standard error by
    default) or appends to ``filename``, with ``EventFilter`` and ``ContextFilter`` on
    it, and sets the root level. Calling it again replaces that handler; other
    handlers, such as pytest's, are left alone.

    Args:
        format: ``"json"`` or ``"text"``. When it is None, the ``STORYLOG_FORMAT``
            environment variable decides, and JSON is the default, so a deployment
            can switch formats without a code change.
        level: The root logger's level.
        stream: Where to write; not with ``filename``.
        filename: A file to append to; not with ``stream``.
        sample_by: The case dimension to sample details by, with ``rates``.
        rates: The share of cases that keep each granularity, such as
            ``{"detail": 0.1}``. See ``EventFilter``.

    Returns:
        The handler, to remove or adjust later.
    """
    if stream is not None and filename is not None:
        msg = "pass stream or filename, not both"
        raise ValueError(msg)
    chosen = _format(format)
    handler: logging.Handler = (
        logging.FileHandler(Path(filename), encoding="utf-8")
        if filename is not None
        else logging.StreamHandler(stream if stream is not None else sys.stderr)
    )
    handler.set_name(HANDLER_NAME)
    handler.addFilter(EventFilter(sample_by=sample_by, rates=rates))
    handler.addFilter(ContextFilter())
    handler.setFormatter(JsonFormatter() if chosen == "json" else TextFormatter())
    root = logging.getLogger()
    for previous in [h for h in root.handlers if h.get_name() == HANDLER_NAME]:
        root.removeHandler(previous)
        previous.close()
    root.addHandler(handler)
    root.setLevel(level)
    return handler


def _format(given: str | None) -> Format:
    chosen = given if given is not None else os.environ.get(FORMAT_VARIABLE, "json")
    match chosen.strip().lower():
        case "json":
            return "json"
        case "text":
            return "text"
        case _:
            source = "format" if given is not None else FORMAT_VARIABLE
            msg = f"{source} must be 'json' or 'text', not {chosen!r}"
            raise ValueError(msg)


def _timestamp(record: logging.LogRecord) -> str:
    moment = datetime.fromtimestamp(record.created, UTC)
    return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _fields(record: logging.LogRecord, exclude: frozenset[str]) -> list[tuple[str, object]]:
    """The record's own keys, in the order the filters added them."""
    return [
        (key, value)
        for key, value in vars(record).items()
        if key not in RESERVED_NAMES and key not in exclude
    ]


def _json_value(value: object) -> object:
    """The encoder handles floats itself, so its default hook never sees NaN or infinity."""
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, Enum):
        return _json_value(value.value)
    if isinstance(value, dict):
        return {_json_key(key): _json_value(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [_json_value(item) for item in value]
    return value


def _json_key(key: object) -> object:
    # Object keys are strings. Keep the spelling json.dumps uses for float keys.
    if isinstance(key, float) and not math.isfinite(key):
        return json.dumps(key)
    return key


def _plain(value: object) -> object:
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime | date | time):
        return value.isoformat()
    if isinstance(value, timedelta):
        return value.total_seconds()
    return str(value)


def _text(value: object) -> str:
    if isinstance(value, Enum):
        return _text(value.value)
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return repr(value)
    plain = value if isinstance(value, str) else _plain(value)
    if not isinstance(plain, str):
        return _text(plain)
    return plain if _BARE.fullmatch(plain) else json.dumps(plain, ensure_ascii=False)
