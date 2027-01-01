from typing import Annotated

import pytest
from shop.telemetry.context import OrderContext, RequestContext
from shop.telemetry.events import OrderPlaced, PaymentRefunded

from storylog import Dimension, Event, EventRegistry, TaxonomyError
from storylog.event import is_abstract
from storylog.flows import Flow, init
from storylog.registry import collect_contexts, collect_events, collect_flows
from storylog.schema import SchemaError, describe, record_keys
from storylog.taxonomy import source_location, validate_flows, validate_taxonomy

NoteText = Annotated[str, Dimension("note_text")]
RetryCount = Annotated[int | None, Dimension("retry_count")]


def test_collects_events_from_a_package() -> None:
    names = [event.name for event in collect_events("shop.telemetry.events")]
    assert names == [
        "cart.submitted",
        "order.placed",
        "payment.authorization.attempt_failed",
        "payment.authorization.exhausted",
        "payment.authorized",
        "payment.declined",
        "payment.refunded",
    ]


def test_collects_contexts_and_flows_from_a_package() -> None:
    assert collect_contexts("shop.telemetry") == (OrderContext, RequestContext)
    assert [flow.name for flow in collect_flows("shop.telemetry")] == ["checkout", "payment"]


def test_abstract_events_are_not_collected() -> None:
    names = [event.name for event in collect_events("shop.telemetry")]
    assert "payment.authorization.attempt_failed" in names
    assert all(not is_abstract(event) for event in collect_events("shop.telemetry"))


def test_registry_maps_names_to_classes() -> None:
    registry = EventRegistry.from_package("shop.telemetry")
    assert registry["order.placed"] is OrderPlaced
    assert "payment.refunded" in registry
    assert len(registry) == 7
    assert registry.contexts == (OrderContext, RequestContext)
    assert registry.flow("payment").case.name == "order_id"
    dimensions = registry.dimensions()
    assert dimensions["order_id"] == Dimension(
        "order_id", object_type="order", high_cardinality=True
    )
    assert "correlation_id" in dimensions


def test_registry_fails_loudly_on_a_broken_taxonomy() -> None:
    with pytest.raises(TaxonomyError) as raised:
        EventRegistry.from_package("brokenshop.events")
    codes = {finding.code for finding in raised.value.findings}
    assert codes == {
        "EL101",
        "EL102",
        "EL103",
        "EL104",
        "EL105",
        "EL106",
        "EL401",
        "EL402",
        "EL403",
        "EL404",
    }


def test_describe_unwraps_optional_dimensions() -> None:
    class Optionals(Event, name="test.optionals"):
        note_text: NoteText | None
        retry_count: RetryCount

    spec = describe(Optionals)
    assert [(f.name, f.annotation, f.optional) for f in spec.fields] == [
        ("note_text", str, True),
        ("retry_count", int, True),
    ]


def test_describe_reports_unresolvable_hints() -> None:
    class Forward(Event, name="test.forward"):
        order_id: "NotDefinedAnywhere"  # noqa: F821  # ty: ignore[unresolved-reference]

    with pytest.raises(SchemaError, match="NotDefinedAnywhere"):
        describe(Forward)


def test_describe_reads_dimensions() -> None:
    [field, *_] = describe(PaymentRefunded).fields
    assert field.dimension is not None
    assert field.dimension.object_type == "order"


def test_a_flow_is_found_by_its_name() -> None:
    registry = EventRegistry.from_package("shop.telemetry")
    assert registry.flow("payment").name == "payment"
    with pytest.raises(KeyError, match="refund"):
        registry.flow("refund")


def test_a_description_finds_a_field_by_name() -> None:
    schema = describe(OrderPlaced)
    field = schema.field("order_id")
    assert field is not None
    assert field.name == "order_id"
    assert schema.field("missing") is None


def test_a_union_without_none_is_not_optional() -> None:
    class Either(Event, name="test.either"):
        value: int | str

    [field] = describe(Either).fields
    assert (field.annotation, field.optional) == (int | str, False)


class TestABrokenTypeHint:
    """A hint such as a class that was removed. The checks report it, and logging goes on."""

    class Forward(Event, name="test.broken_hint"):
        order_id: "NotDefinedAnywhere"  # noqa: F821  # ty: ignore[unresolved-reference]

    def test_the_checks_report_it_once(self) -> None:
        flow = Flow("broken", case=NoteText, rules=(init(self.Forward),))
        findings = validate_taxonomy([self.Forward]) + validate_flows([flow], [self.Forward])
        assert [finding.code for finding in findings].count("EL100") == 1

    def test_the_event_is_written_under_its_field_names(self) -> None:
        assert record_keys(self.Forward) == {"order_id": "order_id"}


def test_a_class_without_a_source_file_has_no_location() -> None:
    made = type("Made", (), {"__module__": "builtins"})
    assert source_location(made) == (None, None)
