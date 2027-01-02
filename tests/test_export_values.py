"""How the exports write each kind of value."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated

import pytest

from storylog import Dimension, Event, EventRegistry
from storylog.export import OcelDocument, to_ocel, to_xes
from storylog.parse import LoggedEvent

NOON = datetime(2026, 12, 20, 12, tzinfo=UTC)
JobId = Annotated[str, Dimension("job_id", object_type="job")]


class Measured(Event, name="test.measured"):
    job_id: JobId
    passed: Annotated[bool, Dimension("passed")] = True
    score: Annotated[float, Dimension("score")] = 0.5
    count: Annotated[int, Dimension("count")] = 2
    due: Annotated[datetime, Dimension("due")] = NOON
    price: Annotated[Decimal, Dimension("price")] = Decimal("1.50")
    note: Annotated[str | None, Dimension("note")] = None


class Unresolved(Event, name="test.unresolved"):
    """Its type hint names a class that doesn't exist, which the checks report."""

    job_id: "NotDefinedAnywhere"  # noqa: F821, UP037  # ty: ignore[unresolved-reference]


def ocel(event: Event, time: datetime = NOON) -> OcelDocument:
    logged = LoggedEvent(event=event, time=time, context={})
    return to_ocel([logged], EventRegistry([Measured]))


def test_xes_gives_each_value_its_type_and_leaves_out_none() -> None:
    logged = LoggedEvent(event=Measured(job_id="j-1"), time=NOON, context={})
    root = ET.fromstring(to_xes([logged], case=JobId))
    [event] = root.iter("{http://www.xes-standard.org/}event")
    written = {
        node.attrib["key"]: (node.tag.rpartition("}")[2], node.attrib["value"]) for node in event
    }
    assert written == {
        "concept:name": ("string", "test.measured"),
        "time:timestamp": ("date", "2026-12-20T12:00:00+00:00"),
        "job_id": ("string", "j-1"),
        "passed": ("boolean", "true"),
        "score": ("float", "0.5"),
        "count": ("int", "2"),
        "due": ("date", "2026-12-20T12:00:00+00:00"),
        "price": ("string", "1.50"),
    }


@pytest.mark.parametrize(
    "forbidden", ["\x00", "\x01", "\x0b", "\x1f", "\ud800", "\ufffe", "\uffff"]
)
def test_xes_replaces_only_characters_forbidden_in_xml(forbidden: str) -> None:
    note = f"a{forbidden}b\t\n\r<&\U0001f680"
    logged = LoggedEvent(event=Measured(job_id="j-1", note=note), time=NOON, context={})
    root = ET.fromstring(to_xes([logged], case=JobId))
    [event] = root.iter("{http://www.xes-standard.org/}event")
    written = {node.attrib["key"]: node.attrib["value"] for node in event}
    assert written["note"] == "a\ufffdb\t\n\r<&\U0001f680"


def test_ocel_gives_each_value_its_type_and_leaves_out_none() -> None:
    document = ocel(Measured(job_id="j-1"))
    [event_type] = document["eventTypes"]
    assert {item["name"]: item["type"] for item in event_type["attributes"]} == {
        "passed": "boolean",
        "score": "float",
        "count": "integer",
        "due": "time",
        "price": "string",
    }
    [event] = document["events"]
    assert {item["name"]: item["value"] for item in event["attributes"]} == {
        "passed": True,
        "score": 0.5,
        "count": 2,
        "due": "2026-12-20T12:00:00+00:00",
        "price": "1.50",
    }


def test_a_time_without_a_zone_is_taken_as_utc() -> None:
    [event] = ocel(Measured(job_id="j-1"), time=NOON.replace(tzinfo=None))["events"]
    assert event["time"] == "2026-12-20T12:00:00+00:00"


def test_an_event_with_a_broken_type_hint_is_still_exported() -> None:
    [event] = ocel(Unresolved(job_id="j-1"))["events"]
    assert event["attributes"] == [{"name": "job_id", "value": "j-1"}]
    assert event["relationships"] == [], "its dimension is unknown, so it relates to no object"


@pytest.mark.parametrize("passed", [True, False])
def test_xes_writes_booleans_in_lowercase(passed: bool) -> None:
    logged = LoggedEvent(event=Measured(job_id="j-1", passed=passed), time=NOON, context={})
    assert f'key="passed" value="{str(passed).lower()}"' in to_xes([logged], case=JobId)
