"""Write logged events as event logs for process mining tools.

Three shapes, none of which needs a dependency:

- ``to_rows``: one dict per event with PM4Py's standard column names
  (``case:concept:name``, ``concept:name``, ``time:timestamp``), ready for
  ``pandas.DataFrame`` and the PM4Py functions that take a data frame.
- ``to_xes``: an XES document (IEEE 1849), one trace per case.
- ``to_ocel``: an OCEL 2.0 JSON document, where every object dimension (order,
  customer, request) becomes an object and events relate to all of them at once.

Events are taken in the order given. Sort them by time first when they come from
several files or services.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Protocol, TypedDict

from storylog.dimension import Dimension, dimension_of
from storylog.event import Event
from storylog.registry import EventRegistry
from storylog.schema import FieldSpec, SchemaError, describe
from storylog.structured import fields_of

__all__ = ["OcelDocument", "Timed", "to_ocel", "to_rows", "to_xes"]

CASE = "case:concept:name"
ACTIVITY = "concept:name"
TIMESTAMP = "time:timestamp"

# ElementTree escapes markup but writes characters forbidden by XML 1.0 as-is.
_INVALID_XML_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


class OcelAttributeType(TypedDict):
    name: str
    type: str


class OcelType(TypedDict):
    name: str
    attributes: list[OcelAttributeType]


class OcelObject(TypedDict):
    id: str
    type: str


class OcelAttribute(TypedDict):
    name: str
    value: object


class OcelRelationship(TypedDict):
    objectId: str
    qualifier: str


class OcelEvent(TypedDict):
    id: str
    type: str
    time: str
    attributes: list[OcelAttribute]
    relationships: list[OcelRelationship]


class OcelDocument(TypedDict):
    """An OCEL 2.0 JSON document, as ``json.dumps`` writes it."""

    objectTypes: list[OcelType]
    eventTypes: list[OcelType]
    objects: list[OcelObject]
    events: list[OcelEvent]


class Timed(Protocol):
    """A logged event with its time and context, such as ``storylog.parse.LoggedEvent``."""

    @property
    def event(self) -> Event: ...

    @property
    def time(self) -> datetime | None: ...

    @property
    def context(self) -> dict[str, object]: ...


def to_rows(logged: Iterable[Timed], *, case: object) -> list[dict[str, object]]:
    """One row per event that has a case id, with fields and context as columns."""
    dimension = dimension_of(case)
    rows: list[dict[str, object]] = []
    for item in logged:
        case_id = _case_id(item, dimension)
        if case_id is None:
            continue
        rows.append(
            {
                CASE: case_id,
                ACTIVITY: item.event.name,
                TIMESTAMP: item.time,
                **item.context,
                **fields_of(item.event),
            }
        )
    return rows


def to_xes(logged: Iterable[Timed], *, case: object) -> str:
    """An XES document with one trace per case and typed attributes per event."""
    dimension = dimension_of(case)
    traces: dict[str, list[Timed]] = {}
    for item in logged:
        case_id = _case_id(item, dimension)
        if case_id is not None:
            traces.setdefault(case_id, []).append(item)

    root = ET.Element(
        "log", {"xes.version": "1.0", "xes.features": "", "xmlns": "http://www.xes-standard.org/"}
    )
    for name, prefix in (("Concept", "concept"), ("Time", "time")):
        ET.SubElement(
            root,
            "extension",
            {"name": name, "prefix": prefix, "uri": f"http://www.xes-standard.org/{prefix}.xesext"},
        )
    ET.SubElement(root, "classifier", {"name": "Activity", "keys": ACTIVITY})
    for case_id, items in traces.items():
        trace = ET.SubElement(root, "trace")
        _attribute(trace, ACTIVITY, case_id)
        for item in items:
            node = ET.SubElement(trace, "event")
            _attribute(node, ACTIVITY, item.event.name)
            _attribute(node, TIMESTAMP, _required_time(item))
            for key, value in {**item.context, **fields_of(item.event)}.items():
                if value is not None:
                    _attribute(node, key, value)
    return ET.tostring(root, encoding="unicode", xml_declaration=True)


def to_ocel(logged: Iterable[Timed], registry: EventRegistry) -> OcelDocument:
    """An OCEL 2.0 JSON document.

    Every value of an object dimension becomes an object with id ``<type>:<value>``,
    related to the event with the field name as qualifier. Other dimensions become
    event attributes. Context values count as well.
    """
    context_specs = {
        field.name: field for context in registry.contexts for field in describe(context).fields
    }
    event_types: dict[str, dict[str, str]] = {name: {} for name in registry}
    objects: dict[str, str] = {}
    events: list[OcelEvent] = []

    for number, item in enumerate(logged, start=1):
        specs = {**context_specs, **_specs(type(item.event))}
        values = {**item.context, **fields_of(item.event)}
        attributes: list[OcelAttribute] = []
        relationships: list[OcelRelationship] = []
        for key, value in values.items():
            if value is None:
                continue
            spec = specs.get(key)
            object_type = spec.dimension.object_type if spec and spec.dimension else None
            if object_type is not None:
                object_id = f"{object_type}:{value}"
                objects.setdefault(object_id, object_type)
                relationships.append({"objectId": object_id, "qualifier": key})
            else:
                attributes.append({"name": key, "value": _json_value(value)})
                event_types.setdefault(item.event.name, {})[key] = _ocel_type(
                    spec.annotation if spec else type(value)
                )
        events.append(
            {
                "id": f"e{number}",
                "type": item.event.name,
                "time": _iso(_required_time(item)),
                "attributes": attributes,
                "relationships": relationships,
            }
        )

    return {
        "objectTypes": [{"name": name, "attributes": []} for name in sorted(set(objects.values()))],
        "eventTypes": [
            {
                "name": name,
                "attributes": [{"name": a, "type": t} for a, t in sorted(attrs.items())],
            }
            for name, attrs in sorted(event_types.items())
        ],
        "objects": [
            {"id": object_id, "type": object_type} for object_id, object_type in objects.items()
        ],
        "events": events,
    }


def _case_id(item: Timed, dimension: Dimension) -> str | None:
    value = fields_of(item.event).get(dimension.name)
    if value is None:
        value = item.context.get(dimension.name)
    return None if value is None else str(value)


def _specs(event_type: type[Event]) -> dict[str, FieldSpec]:
    try:
        return {field.name: field for field in describe(event_type).fields}
    except SchemaError:
        return {}


def _required_time(item: Timed) -> datetime:
    if item.time is None:
        msg = f"{item.event.name} has no time; XES and OCEL need a timestamp on every event"
        raise ValueError(msg)
    return item.time


def _iso(moment: datetime) -> str:
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.isoformat()


def _attribute(parent: ET.Element, key: str, value: object) -> None:
    if isinstance(value, bool):
        tag, text = "boolean", "true" if value else "false"
    elif isinstance(value, int):
        tag, text = "int", str(value)
    elif isinstance(value, float):
        tag, text = "float", repr(value)
    elif isinstance(value, datetime):
        tag, text = "date", _iso(value)
    else:
        tag, text = "string", str(value)
    ET.SubElement(
        parent,
        tag,
        {
            "key": _INVALID_XML_CHARS.sub("\ufffd", key),
            "value": _INVALID_XML_CHARS.sub("\ufffd", text),
        },
    )


def _ocel_type(annotation: object) -> str:
    if annotation is bool:
        return "boolean"
    if annotation is int:
        return "integer"
    if annotation is float:
        return "float"
    if annotation is datetime:
        return "time"
    return "string"


def _json_value(value: object) -> object:
    if isinstance(value, datetime):
        return _iso(value)
    if isinstance(value, bool | int | float | str):
        return value
    return str(value)
