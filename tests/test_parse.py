from __future__ import annotations

import io
import json
import logging
import subprocess
import sys
from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
import stamina
from paymentsdk import Gateway
from pydantic import ValidationError
from shop.checkout import checkout
from shop.logging_setup import configure
from shop.telemetry.context import RequestContext
from shop.telemetry.events import OrderPlaced
from shop.telemetry.flows import AUTHORIZATION_ATTEMPTS, payment

from storylog import Event, EventRegistry, bind_context
from storylog.formatters import LogFormat
from storylog.parse import (
    EventParser,
    LoggedEvent,
    Mismatch,
    UnknownEventError,
    format_mismatches,
)
from storylog.testing import CapturedEvents


@pytest.fixture
def json_logs() -> Iterator[io.StringIO]:
    root = logging.getLogger()
    previous_level = root.level
    stream = io.StringIO()
    handler = configure(stream)
    with stamina.set_testing(True, attempts=AUTHORIZATION_ATTEMPTS):
        yield stream
    root.removeHandler(handler)
    root.setLevel(previous_level)
    stamina.instrumentation.set_on_retry_hooks(None)


@pytest.fixture(scope="module")
def parser() -> EventParser:
    return EventParser.from_package("shop.telemetry")


def run(correlation_id: str, outages: int = 0) -> None:
    with bind_context(RequestContext(correlation_id=correlation_id, trace_id="t" * 32)):
        checkout("c-1", ["book", "mug"], Gateway("adyen", limit_cents=10_000, outages=outages))


def test_json_logs_parse_back_into_the_logged_events(
    json_logs: io.StringIO, events: CapturedEvents, parser: EventParser
) -> None:
    run("req-1", outages=1)

    lines = json_logs.getvalue().splitlines()
    assert list(parser.iter_json(lines)) == events.of(Event)
    assert sum('"logger": "paymentsdk"' in line for line in lines) == 2


def test_logged_events_keep_time_and_context(json_logs: io.StringIO, parser: EventParser) -> None:
    run("req-1", outages=1)

    logged = list(parser.iter_logged(json_logs.getvalue().splitlines()))
    assert all(item.time is not None for item in logged)
    assert all(item.context["correlation_id"] == "req-1" for item in logged)
    assert all(item.context["trace_id"] == "t" * 32 for item in logged)
    assert payment.check(logged).ok


def test_aliases_are_written_and_read_back(json_logs: io.StringIO, parser: EventParser) -> None:
    run("req-1", outages=1)

    records = [json.loads(line) for line in json_logs.getvalue().splitlines()]
    failed = next(r for r in records if r["message"] == "payment.authorization.attempt_failed")
    assert failed["error.type"] == "ConnectionError"
    assert "error_type" not in failed
    assert {r["trace.id"] for r in records} == {"t" * 32}


def test_parse_ignores_keys_that_are_not_fields(parser: EventParser) -> None:
    record = {
        "message": "order.placed",
        "level": "INFO",
        "correlation_id": "req-1",
        "order_id": "o-1",
        "customer_id": "c-1",
        "item_count": "2",
    }
    assert parser.parse(record) == OrderPlaced(order_id="o-1", customer_id="c-1", item_count=2)


def test_parse_rejects_unknown_events(parser: EventParser) -> None:
    with pytest.raises(UnknownEventError):
        parser.parse({"message": "order.teleported"})


def test_parse_rejects_missing_fields(parser: EventParser) -> None:
    with pytest.raises(ValidationError, match="item_count"):
        parser.parse({"message": "order.placed", "order_id": "o-1", "customer_id": "c-1"})


def test_read_reports_lines_that_do_not_fit() -> None:
    registry = EventRegistry.from_package("shop.telemetry")
    parser = EventParser(registry)
    lines = [
        '{"message": "cart.submitted", "customer_id": "c-1", "item_count": 2, '
        '"time": "2026-12-20T10:00:00+00:00"}',
        "Traceback (most recent call last):",
        '{"message": "cart.submitted", "customer_id": "c-1"}',
        '{"message": "cart.abandoned", "customer_id": "c-1"}',
        '{"message": "authorizing 2500 cents"}',
        '{"message": "cart.submitted", "customer_id": "c-1", "item_count": 1, "time": "yesterday"}',
        "[1, 2]",
        "",
    ]
    read = list(parser.read(lines))
    assert [type(item).__name__ for item in read] == [
        "LoggedEvent",
        "Mismatch",
        "Mismatch",
        "Mismatch",
        "Mismatch",
        "Mismatch",
    ]
    mismatches = [item for item in read if isinstance(item, Mismatch)]
    assert [(m.line, m.name) for m in mismatches] == [
        (2, None),
        (3, "cart.submitted"),
        (4, "cart.abandoned"),
        (6, "cart.submitted"),
        (7, None),
    ]
    assert mismatches[0].reason == "not JSON or text"
    assert mismatches[1].reason == "item_count: Field required"
    assert mismatches[2].reason == "not in the taxonomy"
    assert mismatches[3].reason.startswith("time: ")
    assert str(mismatches[2]) == "line 4: cart.abandoned: not in the taxonomy"
    summary = format_mismatches(mismatches, top=2)
    assert summary.splitlines()[0] == "5 lines did not match the taxonomy:"
    assert summary.splitlines()[-1] == "  and 2 other kinds"
    assert format_mismatches([]) == ""


def test_text_logs_read_back_like_json_logs(events: CapturedEvents) -> None:
    root = logging.getLogger()
    written: dict[str, list[str]] = {}
    for log_format in ("json", "text"):
        stream = io.StringIO()
        handler = configure(stream, log_format="json" if log_format == "json" else "text")
        with stamina.set_testing(True, attempts=AUTHORIZATION_ATTEMPTS):
            run("req-1", outages=1)
        root.removeHandler(handler)
        stamina.instrumentation.set_on_retry_hooks(None)
        written[log_format] = stream.getvalue().splitlines()

    def read(lines: list[str], log_format: LogFormat) -> list[LoggedEvent]:
        parser = EventParser.from_package("shop.telemetry", log_format=log_format)
        items = list(parser.read(lines))
        assert not [item for item in items if isinstance(item, Mismatch)]
        return [item for item in items if isinstance(item, LoggedEvent)]

    from_json = read(written["json"], "auto")
    from_text = read(written["text"], "auto")
    logged = events.of(Event)  # both runs, JSON first
    assert [item.event for item in from_json] + [item.event for item in from_text] == logged

    def without_order(items: list[LoggedEvent]) -> list[dict[str, object]]:
        return [{k: v for k, v in i.context.items() if k != "order_id"} for i in items]

    assert without_order(from_text) == without_order(from_json)  # order ids are random
    assert all(item.time is not None for item in from_text)
    assert read(written["text"], "text") == from_text


def test_each_format_can_be_required() -> None:
    registry = EventRegistry.from_package("shop.telemetry")
    json_line = '{"message": "cart.submitted", "customer_id": "c-1", "item_count": 2}'
    text_line = "2026-12-20T10:00:00.000Z INFO    cart.submitted customer_id=c-1 item_count=2"
    as_json = list(EventParser(registry, log_format="json").read([json_line, text_line]))
    as_text = list(EventParser(registry, log_format="text").read([json_line, text_line]))
    assert [type(item).__name__ for item in as_json] == ["LoggedEvent", "Mismatch"]
    assert [type(item).__name__ for item in as_text] == ["Mismatch", "LoggedEvent"]
    assert (as_json[1].reason, as_text[0].reason) == ("not JSON", "not a text record")  # ty: ignore[missing-union-attribute]


PLACED = {"message": "order.placed", "order_id": "o-1", "customer_id": "c-1", "item_count": 2}


def test_one_json_line_can_be_parsed(parser: EventParser) -> None:
    event = OrderPlaced(order_id="o-1", customer_id="c-1", item_count=2)
    assert parser.parse_json(json.dumps(PLACED)) == event


def test_a_json_line_must_hold_an_object(parser: EventParser) -> None:
    with pytest.raises(TypeError, match="must be an object"):
        parser.parse_json("[1, 2]")


def test_empty_lines_are_skipped(parser: EventParser) -> None:
    lines = [json.dumps(PLACED), "", "  \n", json.dumps(PLACED)]
    assert len(list(parser.iter_json(lines))) == 2


def test_a_time_can_be_seconds_since_1970(parser: EventParser) -> None:
    logged = parser.parse_logged({**PLACED, "time": 1_798_000_000})
    assert logged.time == datetime.fromtimestamp(1_798_000_000, UTC)


def test_json_that_is_not_an_object_is_reported_when_json_is_required() -> None:
    parser = EventParser.from_package("shop.telemetry", log_format="json")
    assert list(parser.read(["[1, 2]"])) == [Mismatch(1, None, "not a JSON object")]


def test_a_traceback_belongs_to_the_line_above_it(parser: EventParser) -> None:
    lines = ["2026-12-20T10:00:00Z ERROR   boom", "    Traceback (most recent call last):"]
    assert list(parser.read(lines)) == []


def test_without_pydantic_the_error_says_what_to_install() -> None:
    script = "import sys; sys.modules['pydantic'] = None; import storylog.parse"
    command = [sys.executable, "-c", script]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    assert result.stderr.splitlines()[-1] == (
        "ImportError: storylog.parse needs pydantic; install storylog[pydantic]"
    )
