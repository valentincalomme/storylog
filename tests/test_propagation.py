from __future__ import annotations

import enum
from typing import Annotated, Literal

import pytest
from shop.telemetry.context import OrderContext, RequestContext

from storylog import Dimension, LogContext, bind_context
from storylog.propagation import TraceParent, extract, inject, traceparent


class Tier(enum.StrEnum):
    FREE = "free"
    PRO = "pro"


class JobContext(LogContext):
    job_id: Annotated[str, Dimension("job_id", object_type="job", high_cardinality=True)]
    attempt: Annotated[int, Dimension("attempt")] = 1
    replay: Annotated[bool, Dimension("replay")] = False
    tier: Annotated[Tier | None, Dimension("tier")] = None
    region: Annotated[Literal["eu", "us"] | None, Dimension("region")] = None


class OddContext(LogContext):
    weights: Annotated[list[int], Dimension("weights")]


def test_inject_writes_bound_contexts_under_their_record_keys() -> None:
    with (
        bind_context(RequestContext(correlation_id="req 1/2", trace_id="abc")),
        bind_context(OrderContext(order_id="o-7")),
    ):
        headers = inject()
    assert headers == {"baggage": "correlation_id=req%201%2F2,trace.id=abc,order_id=o-7"}


def test_inject_keeps_other_baggage_and_replaces_its_own_keys() -> None:
    carrier = {"Baggage": "userId=alice,order_id=old;prop", "accept": "*/*"}
    with bind_context(OrderContext(order_id="o-7")):
        returned = inject(carrier)
    assert returned is carrier
    assert carrier == {"Baggage": "userId=alice,order_id=o-7", "accept": "*/*"}


def test_inject_can_limit_the_contexts() -> None:
    with (
        bind_context(RequestContext(correlation_id="req-1")),
        bind_context(OrderContext(order_id="o-7")),
    ):
        assert inject(contexts=[OrderContext]) == {"baggage": "order_id=o-7"}
    assert inject() == {}  # nothing bound: nothing to add


def test_extract_rebuilds_typed_contexts() -> None:
    with bind_context(JobContext(job_id="j-1", attempt=3, replay=True, tier=Tier.PRO, region="eu")):
        headers = inject()
    assert extract(headers, JobContext) == JobContext(
        job_id="j-1", attempt=3, replay=True, tier=Tier.PRO, region="eu"
    )
    with bind_context(RequestContext(correlation_id="req 1/2", trace_id="abc")):
        headers = inject()
    assert extract(headers, RequestContext) == RequestContext(
        correlation_id="req 1/2", trace_id="abc"
    )
    assert extract(headers, OrderContext) is None  # not in the baggage


@pytest.mark.parametrize(
    "header",
    [
        "attempt=2",  # the required job_id is missing
        "job_id=j-1,attempt=two",
        "job_id=j-1,replay=yes",
        "job_id=j-1,tier=enterprise",
        "job_id=j-1,region=asia",
    ],
)
def test_extract_gives_none_rather_than_failing(header: str) -> None:
    assert extract({"baggage": header}, JobContext) is None


def test_extract_ignores_properties_and_unknown_keys() -> None:
    headers = {"baggage": "other=1, job_id=j-1;ttl=5 ,attempt=4"}
    assert extract(headers, JobContext) == JobContext(job_id="j-1", attempt=4)
    assert extract({}, JobContext) is None


def test_extract_rejects_field_types_it_cannot_read() -> None:
    with pytest.raises(TypeError, match="cannot read"):
        extract({"baggage": "weights=1"}, OddContext)


def test_traceparent() -> None:
    header = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"
    assert traceparent({"Traceparent": header}) == TraceParent(
        trace_id="4bf92f3577b34da6a3ce929d0e0e4736", parent_id="00f067aa0ba902b7", sampled=True
    )
    for bad in [
        "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01-extra",
        "ff-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01",
        "00-00000000000000000000000000000000-00f067aa0ba902b7-01",
        "00-4bf92f3577b34da6a3ce929d0e0e4736-0000000000000000-01",
        "not a header",
    ]:
        assert traceparent({"traceparent": bad}) is None
    later = "01-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-00-future"
    parsed = traceparent({"traceparent": later})
    assert parsed is not None
    assert not parsed.sampled
    assert traceparent({}) is None


def test_extract_skips_a_member_without_a_value() -> None:
    assert extract({"baggage": "junk,job_id=j-1"}, JobContext) == JobContext(job_id="j-1")


def test_a_context_that_finds_none_of_its_values_is_not_made() -> None:
    class Optional(LogContext):
        region: Annotated[str | None, Dimension("region")] = None

    assert extract({"baggage": "other=1"}, Optional) is None
