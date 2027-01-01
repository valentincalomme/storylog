from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Annotated, cast

import pytest

from storylog import Dimension, Event, Granularity
from storylog.flows import (
    Flow,
    Rule,
    at_least,
    at_most,
    end,
    exactly_one,
    init,
    not_coexistence,
    precedence,
    response,
    succession,
)

CaseId = Annotated[str, Dimension("case_id", object_type="case")]


class Start(Event, name="test.start", granularity=Granularity.MILESTONE):
    case_id: CaseId


class Work(Event, name="test.work"):
    case_id: CaseId


class Retry(Event, name="test.retry", granularity=Granularity.DETAIL):
    case_id: CaseId


class Outcome(Event, abstract=True, granularity=Granularity.MILESTONE):
    case_id: CaseId


class Done(Outcome, name="test.done"):
    pass


class Failed(Outcome, name="test.failed"):
    pass


class Unrelated(Event, name="test.unrelated"):
    case_id: CaseId


def trace(*types: type[Event]) -> list[Event]:
    return [cast("Callable[..., Event]", t)(case_id="c") for t in types]


@pytest.mark.parametrize(
    ("rule", "events", "broken"),
    [
        (init(Start), (Start, Work), False),
        (init(Start), (Work, Start), True),
        (end(Done, Failed), (Start, Failed), False),
        (end(Done), (Done, Work), True),
        (at_least(Work, 2), (Work, Work), False),
        (at_least(Work, 2), (Work,), True),
        (at_most(Retry, 1), (Retry,), False),
        (at_most(Retry, 1), (Retry, Retry), True),
        (exactly_one(Done, Failed), (Start, Done), False),
        (exactly_one(Done, Failed), (Done, Failed), True),
        (exactly_one(Done, Failed), (Start,), True),
        (response(Start, (Done, Failed)), (Start, Work, Failed), False),
        (response(Start, (Done, Failed)), (Done, Start), True),
        (precedence(Start, Work), (Start, Work, Work), False),
        (precedence(Start, Work), (Work, Start), True),
        (succession(Work, Done), (Work, Done), False),
        (succession(Work, Done), (Done,), True),
        (succession(Work, Done), (Work,), True),
        (not_coexistence(Done, Failed), (Done,), False),
        (not_coexistence(Done, Failed), (Failed, Done), True),
        (response(Retry, Outcome), (Retry, Failed), False),
    ],
)
def test_rule_semantics(rule: Rule, events: Sequence[type[Event]], broken: bool) -> None:
    assert (rule.check(trace(*events)) is not None) is broken


def test_rules_describe_themselves() -> None:
    assert str(response(Start, (Done, Failed))) == "response(test.start, test.done | test.failed)"
    assert str(at_most(Outcome, 1)) == "at_most(any Outcome, 1)"
    assert str(succession(Work, Done)) == "succession(test.work, test.done)"


def test_violation_messages_point_at_the_step() -> None:
    message = precedence(Start, Work).check(trace(Work, Start))
    assert message == "test.work at step 1 has no earlier test.start"


@dataclass(frozen=True)
class Seen:
    event: Event
    context: Mapping[str, object] = field(default_factory=dict[str, object])


FLOW = Flow(
    "test",
    case=CaseId,
    rules=(
        init(Start),
        (response(Start, Outcome), exactly_one(Done, Failed)),
        at_most(Retry, 1),
    ),
)


def test_flow_groups_by_case_and_projects_its_own_events() -> None:
    report = FLOW.check(
        [
            Seen(Start(case_id="a")),
            Seen(Unrelated(case_id="a")),
            Seen(Start(case_id="b")),
            Seen(Done(case_id="a")),
            Seen(Work(case_id="b")),
        ]
    )
    assert [e.name for e in report.traces["a"]] == ["test.start", "test.done"]
    assert report.cases == 2
    assert report.conforming == 1
    assert {v.case for v in report.violations} == {"b"}
    assert report.by_rule()["exactly_one(test.done | test.failed)"] == 1


def test_case_can_come_from_the_context() -> None:
    class Bare(Event, name="test.bare"):
        pass

    flow = Flow("bare", case=CaseId, rules=(at_most(Bare, 1),))
    report = flow.check([Seen(Bare(), {"case_id": "x"}), Seen(Bare(), {})])
    assert list(report.traces) == ["x"]
    assert report.unassigned == 1


def test_granularity_skips_finer_events_and_their_rules() -> None:
    observed = [Seen(Start(case_id="a")), Seen(Retry(case_id="a")), Seen(Retry(case_id="a"))]
    full = FLOW.check(observed)
    assert "at_most(test.retry, 1)" in full.by_rule()

    coarse = FLOW.check(observed, granularity=Granularity.STEP)
    assert "at_most(test.retry, 1)" not in coarse.by_rule()
    assert [str(rule) for rule in coarse.skipped] == ["at_most(test.retry, 1)"]
    assert [e.name for e in coarse.traces["a"]] == ["test.start"]


def test_report_format_and_variants() -> None:
    report = FLOW.check([Seen(Start(case_id="a")), Seen(Done(case_id="a"))])
    assert report.ok
    assert report.variants() == {("test.start", "test.done"): 1}
    assert report.format().splitlines()[0] == "flow test: 1 cases, 1 conforming (100%)"


def test_flow_validation() -> None:
    with pytest.raises(ValueError, match="lowercase"):
        Flow("Checkout", case=CaseId, rules=(init(Start),))
    with pytest.raises(ValueError, match="no rules"):
        Flow("empty", case=CaseId, rules=())
    with pytest.raises(TypeError, match="not a dimension type"):
        Flow("odd", case=str, rules=(init(Start),))


def test_flow_records_where_it_was_declared() -> None:
    path, line = FLOW.location
    assert path is not None
    assert path.endswith("test_flows.py")
    assert line is not None


def test_events_without_a_case_are_counted_apart() -> None:
    class Loose(Event, name="test.loose"):
        case_id: Annotated[str | None, Dimension("case_id", object_type="case")] = None

    flow = Flow("loose", case=CaseId, rules=(init(Loose),))
    report = flow.check([Seen(Loose(case_id="a")), Seen(Loose())])
    assert report.cases == 1
    assert "  1 events without a case_id" in report.format()


def test_a_flow_shows_its_name_case_and_number_of_rules() -> None:
    assert repr(FLOW) == "Flow('test', case='case_id', rules=4)"
