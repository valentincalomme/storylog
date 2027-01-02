from __future__ import annotations

import io
import json
import logging
from collections.abc import Iterator
from datetime import date, timedelta
from enum import Enum, IntEnum
from pathlib import Path
from typing import Annotated, Literal

import pytest

from storylog import (
    Dimension,
    Event,
    JsonFormatter,
    LogContext,
    TextFormatter,
    basic_config,
    bind_context,
    get_logger,
)
from storylog.formatters import FORMAT_VARIABLE, HANDLER_NAME
from storylog.parse import _text_record


class Shade(Enum):
    RED = "red"


class Rank(IntEnum):
    FIRST = 1


OrderId = Annotated[str, Dimension("order_id")]
Note = Annotated[str, Dimension("note")]
ItemCount = Annotated[int, Dimension("item_count")]
Express = Annotated[bool, Dimension("express")]
ShadeOf = Annotated[Shade, Dimension("shade")]
RankOf = Annotated[Rank, Dimension("rank")]
Coupon = Annotated[str | None, Dimension("coupon")]
TraceId = Annotated[str, Dimension("trace_id", alias="trace.id")]


class Placed(Event, name="test_formatters.placed"):
    order_id: OrderId
    note: Note
    item_count: ItemCount
    express: Express
    shade: ShadeOf
    rank: RankOf
    coupon: Coupon = None


class Request(LogContext):
    trace_id: TraceId


PLACED = Placed(
    order_id="o-1",
    note='a "quoted" note=x',
    item_count=2,
    express=True,
    shade=Shade.RED,
    rank=Rank.FIRST,
)
logger = get_logger("test_formatters")


@pytest.fixture(autouse=True)
def _restore_root() -> Iterator[None]:
    root = logging.getLogger()
    handlers, level = list(root.handlers), root.level
    yield
    for handler in root.handlers:
        if handler not in handlers:
            root.removeHandler(handler)
            handler.close()
    root.setLevel(level)


def written(log_format: str) -> str:
    stream = io.StringIO()
    basic_config(format="json" if log_format == "json" else "text", stream=stream)
    with bind_context(Request(trace_id="t-9")):
        logger.info(PLACED)
    return stream.getvalue()


def test_json_lines_hold_the_fields_and_the_context() -> None:
    record = json.loads(written("json"))
    assert list(record)[:4] == ["time", "level", "logger", "message"]
    assert record["time"].endswith("Z")
    assert {k: v for k, v in record.items() if k not in ("time",)} == {
        "level": "INFO",
        "logger": "test_formatters",
        "message": "test_formatters.placed",
        "order_id": "o-1",
        "note": 'a "quoted" note=x',
        "item_count": 2,
        "express": True,
        "shade": "red",
        "rank": 1,
        "coupon": None,
        "trace.id": "t-9",
    }


def test_text_lines_read_like_a_sentence() -> None:
    line = written("text").removesuffix("\n")
    stamp, rest = line.split(" ", 1)
    assert stamp.endswith("Z")
    assert rest == (
        'INFO    test_formatters.placed order_id=o-1 note="a \\"quoted\\" note=x" '
        "item_count=2 express=true shade=red rank=1 trace.id=t-9"
    )


def test_text_lines_parse_back_to_the_same_values() -> None:
    record = _text_record(written("text").removesuffix("\n"), "message", "time")
    assert record is not None
    assert record["message"] == "test_formatters.placed"
    assert record["note"] == 'a "quoted" note=x'
    assert record["item_count"] == "2"  # validation turns it back into an int
    assert "coupon" not in record  # None is left out


def test_a_traceback_continues_on_indented_lines() -> None:
    stream = io.StringIO()
    basic_config(format="text", stream=stream)
    try:
        raise ValueError("boom")
    except ValueError:
        logging.getLogger("lib").exception("first line\nsecond line")
    first, *rest = stream.getvalue().splitlines()
    assert first.endswith("ERROR   first line")
    assert rest[0] == "    second line"
    assert rest[1] == "    Traceback (most recent call last):"
    assert all(line.startswith("    ") for line in rest)


def test_json_writes_non_finite_floats_as_null() -> None:
    def reject_constant(token: str) -> None:
        raise ValueError(token)

    record = logging.LogRecord("x", logging.INFO, "", 0, "NaN", None, None)
    samples = [1.5, float("inf"), (float("-inf"), "Infinity")]
    record.__dict__.update(ratio=float("nan"), stats={"samples": samples})

    payload = json.loads(JsonFormatter().format(record), parse_constant=reject_constant)
    assert payload["ratio"] is None
    assert payload["stats"] == {"samples": [1.5, None, [None, "Infinity"]]}
    assert payload["message"] == "NaN"
    assert samples[1] == float("inf")  # other handlers see the original record


def test_json_keeps_non_finite_keys_as_strings() -> None:
    class Limit(Enum):
        HIGH = float("inf")

    record = logging.LogRecord("x", logging.INFO, "", 0, "hello", None, None)
    record.__dict__.update(limits={float("-inf"): Limit.HIGH})
    assert json.loads(JsonFormatter().format(record))["limits"] == {"-Infinity": None}


def test_json_writes_other_values_as_text() -> None:
    formatter = JsonFormatter(message_key="event", time_key="timestamp")
    record = logging.LogRecord("x", logging.INFO, "", 0, "hello", None, None)
    record.__dict__.update(day=date(2026, 12, 20), wait=timedelta(seconds=1.5), path=Path("a"))
    payload = json.loads(formatter.format(record))
    assert (payload["event"], "timestamp" in payload) == ("hello", True)
    assert (payload["day"], payload["wait"], payload["path"]) == ("2026-12-20", 1.5, "a")


def test_basic_config_replaces_its_own_handler_only() -> None:
    other = logging.NullHandler()
    logging.getLogger().addHandler(other)
    first = basic_config(stream=io.StringIO())
    second = basic_config(stream=io.StringIO(), level="DEBUG")
    handlers = logging.getLogger().handlers
    assert second in handlers
    assert other in handlers
    assert first not in handlers
    assert [h.get_name() for h in handlers].count(HANDLER_NAME) == 1
    assert logging.getLogger().level == logging.DEBUG


def test_the_environment_picks_the_format(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(FORMAT_VARIABLE, "text")
    assert isinstance(basic_config(stream=io.StringIO()).formatter, TextFormatter)
    assert isinstance(basic_config(format="json").formatter, JsonFormatter)  # an argument wins
    monkeypatch.setenv(FORMAT_VARIABLE, "yaml")
    with pytest.raises(ValueError, match="STORYLOG_FORMAT must be 'json' or 'text'"):
        basic_config()


def test_basic_config_writes_to_a_file_and_samples(tmp_path: Path) -> None:
    log = tmp_path / "app.log"
    handler = basic_config(filename=log, sample_by="order_id", rates={"detail": 0.0})
    logger.info(PLACED)
    handler.flush()
    assert json.loads(log.read_text())["order_id"] == "o-1"  # a step: never sampled
    with pytest.raises(ValueError, match="stream or filename"):
        basic_config(filename=log, stream=io.StringIO())


@pytest.mark.parametrize(
    "formatter",
    [JsonFormatter(exclude=["color_message"]), TextFormatter(exclude=["color_message"])],
)
def test_noisy_extras_can_be_left_out(formatter: logging.Formatter) -> None:
    record = logging.LogRecord("uvicorn.error", logging.INFO, "", 0, "Started", None, None)
    record.__dict__.update(color_message="\x1b[36mStarted\x1b[0m", port=8000)
    line = formatter.format(record)
    assert "color_message" not in line
    assert "8000" in line


def test_a_requested_stack_is_written_in_both_formats() -> None:
    def write(log_format: Literal["json", "text"]) -> str:
        stream = io.StringIO()
        basic_config(format=log_format, stream=stream)
        logging.getLogger("lib").warning("where am I", stack_info=True)
        return stream.getvalue()

    assert json.loads(write("json"))["stack_info"].startswith("Stack (most recent call last):")
    assert write("text").splitlines()[1] == "    Stack (most recent call last):"


def test_text_writes_a_duration_in_seconds() -> None:
    record = logging.LogRecord("x", logging.INFO, "", 0, "hello", None, None)
    record.__dict__.update(wait=timedelta(seconds=1.5))
    assert TextFormatter().format(record).endswith("hello wait=1.5")
