"""Flows: declared rules about the order of events within a case.

A flow names a case dimension and lists rules. The rules are a small subset of
Declare, the declarative process modelling language from process mining. They
constrain what may happen without drawing every path, which suits code with
retries, branches and fallbacks::

    checkout = Flow(
        "checkout",
        case=CorrelationId,
        rules=(
            init(CartSubmitted),
            exactly_one(OrderPlaced, PaymentDeclined),
            precedence(PaymentAuthorized, OrderPlaced),
        ),
    )

A flow only sees its own events: the trace of a case is the sequence of events
whose type appears in one of the flow's rules, in the order they were observed.
"""

from __future__ import annotations

import inspect
import re
from abc import ABC, abstractmethod
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol, TypeAlias

from storylog.dimension import Dimension, dimension_of
from storylog.event import Event, is_abstract
from storylog.granularity import Granularity
from storylog.structured import fields_of

__all__ = [
    "EventTypes",
    "Flow",
    "FlowReport",
    "Observation",
    "Rule",
    "Violation",
    "at_least",
    "at_most",
    "end",
    "exactly_one",
    "init",
    "not_coexistence",
    "precedence",
    "response",
    "succession",
]

EventTypes: TypeAlias = type[Event] | tuple[type[Event], ...]
"""One event type, or a tuple of alternatives. Abstract types match every subclass."""

_FLOW_NAME = re.compile(r"[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)*")


class Observation(Protocol):
    """Something that carries a logged event and the context it was logged in.

    Captured events in tests and parsed events from log files both qualify.
    """

    @property
    def event(self) -> Event: ...

    @property
    def context(self) -> Mapping[str, object]: ...


def _types(types: EventTypes) -> tuple[type[Event], ...]:
    return types if isinstance(types, tuple) else (types,)


def _label(types: tuple[type[Event], ...]) -> str:
    return " | ".join(f"any {t.__qualname__}" if is_abstract(t) else t.name for t in types)


class Rule(ABC):
    """A constraint on the trace of one case."""

    @property
    @abstractmethod
    def event_types(self) -> tuple[type[Event], ...]:
        """Every event type the rule mentions."""

    @abstractmethod
    def check(self, trace: Sequence[Event]) -> str | None:
        """Return why the trace breaks the rule, or None when it holds."""


@dataclass(frozen=True, slots=True)
class _Init(Rule):
    first: tuple[type[Event], ...]

    @property
    def event_types(self) -> tuple[type[Event], ...]:
        return self.first

    def check(self, trace: Sequence[Event]) -> str | None:
        if trace and not isinstance(trace[0], self.first):
            return f"starts with {trace[0].name}, expected {_label(self.first)}"
        return None

    def __str__(self) -> str:
        return f"init({_label(self.first)})"


@dataclass(frozen=True, slots=True)
class _End(Rule):
    last: tuple[type[Event], ...]

    @property
    def event_types(self) -> tuple[type[Event], ...]:
        return self.last

    def check(self, trace: Sequence[Event]) -> str | None:
        if trace and not isinstance(trace[-1], self.last):
            return f"ends with {trace[-1].name}, expected {_label(self.last)}"
        return None

    def __str__(self) -> str:
        return f"end({_label(self.last)})"


@dataclass(frozen=True, slots=True)
class _Count(Rule):
    types: tuple[type[Event], ...]
    low: int
    high: int | None
    template: str

    @property
    def event_types(self) -> tuple[type[Event], ...]:
        return self.types

    def check(self, trace: Sequence[Event]) -> str | None:
        count = sum(isinstance(event, self.types) for event in trace)
        if count < self.low or (self.high is not None and count > self.high):
            return f"{_label(self.types)} occurs {count} times, expected {self._expected()}"
        return None

    def _expected(self) -> str:
        if self.high is None:
            return f"at least {self.low}"
        if self.low == self.high:
            return f"exactly {self.low}"
        return f"at most {self.high}"

    def __str__(self) -> str:
        return self.template


@dataclass(frozen=True, slots=True)
class _Response(Rule):
    trigger: tuple[type[Event], ...]
    target: tuple[type[Event], ...]

    @property
    def event_types(self) -> tuple[type[Event], ...]:
        return (*self.trigger, *self.target)

    def check(self, trace: Sequence[Event]) -> str | None:
        for index, event in enumerate(trace):
            if isinstance(event, self.trigger) and not any(
                isinstance(later, self.target) for later in trace[index + 1 :]
            ):
                return (
                    f"{event.name} at step {index + 1} is never followed by {_label(self.target)}"
                )
        return None

    def __str__(self) -> str:
        return f"response({_label(self.trigger)}, {_label(self.target)})"


@dataclass(frozen=True, slots=True)
class _Precedence(Rule):
    before: tuple[type[Event], ...]
    target: tuple[type[Event], ...]

    @property
    def event_types(self) -> tuple[type[Event], ...]:
        return (*self.before, *self.target)

    def check(self, trace: Sequence[Event]) -> str | None:
        for index, event in enumerate(trace):
            if isinstance(event, self.target) and not any(
                isinstance(earlier, self.before) for earlier in trace[:index]
            ):
                return f"{event.name} at step {index + 1} has no earlier {_label(self.before)}"
        return None

    def __str__(self) -> str:
        return f"precedence({_label(self.before)}, {_label(self.target)})"


@dataclass(frozen=True, slots=True)
class _Succession(Rule):
    response: _Response
    precedence: _Precedence

    @property
    def event_types(self) -> tuple[type[Event], ...]:
        return self.response.event_types

    def check(self, trace: Sequence[Event]) -> str | None:
        return self.response.check(trace) or self.precedence.check(trace)

    def __str__(self) -> str:
        return f"succession({_label(self.response.trigger)}, {_label(self.response.target)})"


@dataclass(frozen=True, slots=True)
class _NotCoexistence(Rule):
    first: tuple[type[Event], ...]
    second: tuple[type[Event], ...]

    @property
    def event_types(self) -> tuple[type[Event], ...]:
        return (*self.first, *self.second)

    def check(self, trace: Sequence[Event]) -> str | None:
        has_first = any(isinstance(event, self.first) for event in trace)
        has_second = any(isinstance(event, self.second) for event in trace)
        if has_first and has_second:
            return f"{_label(self.first)} and {_label(self.second)} both occur"
        return None

    def __str__(self) -> str:
        return f"not_coexistence({_label(self.first)}, {_label(self.second)})"


def init(*first: type[Event]) -> Rule:
    """The first event of every case is one of ``first``. Declare: init."""
    return _Init(first)


def end(*last: type[Event]) -> Rule:
    """The last event of every case is one of ``last``. Declare: end."""
    return _End(last)


def at_least(types: EventTypes, n: int = 1) -> Rule:
    """Events of ``types`` occur at least ``n`` times. Declare: existence."""
    resolved = _types(types)
    return _Count(resolved, n, None, f"at_least({_label(resolved)}, {n})")


def at_most(types: EventTypes, n: int) -> Rule:
    """Events of ``types`` occur at most ``n`` times. Declare: absence of n + 1."""
    resolved = _types(types)
    return _Count(resolved, 0, n, f"at_most({_label(resolved)}, {n})")


def exactly_one(*types: type[Event]) -> Rule:
    """Exactly one event of ``types`` occurs: one outcome, once.

    Declare: exclusive choice plus at most one occurrence.
    """
    return _Count(types, 1, 1, f"exactly_one({_label(types)})")


def response(trigger: EventTypes, target: EventTypes) -> Rule:
    """Every ``trigger`` is eventually followed by a ``target``. Declare: response."""
    return _Response(_types(trigger), _types(target))


def precedence(before: EventTypes, target: EventTypes) -> Rule:
    """Every ``target`` has a ``before`` somewhere earlier. Declare: precedence."""
    return _Precedence(_types(before), _types(target))


def succession(first: EventTypes, then: EventTypes) -> Rule:
    """Response and precedence together. Declare: succession."""
    return _Succession(
        _Response(_types(first), _types(then)), _Precedence(_types(first), _types(then))
    )


def not_coexistence(first: EventTypes, second: EventTypes) -> Rule:
    """Events of ``first`` and ``second`` never occur in the same case."""
    return _NotCoexistence(_types(first), _types(second))


@dataclass(frozen=True, slots=True)
class Violation:
    """One rule broken by one case."""

    flow: str
    case: str
    rule: str
    message: str

    def __str__(self) -> str:
        return f"{self.flow} case {self.case}: {self.rule}: {self.message}"


@dataclass(frozen=True)
class FlowReport:
    """The result of checking observed events against a flow.

    Attributes:
        flow: The flow that was checked.
        traces: The trace of every case, keyed by case id.
        violations: Every broken rule, per case.
        unassigned: Events of the flow that carried no case id.
        skipped: Rules left out because they mention events finer than the
            granularity the check ran at.
    """

    flow: Flow
    traces: Mapping[str, tuple[Event, ...]]
    violations: tuple[Violation, ...]
    unassigned: int
    skipped: tuple[Rule, ...] = ()

    @property
    def cases(self) -> int:
        return len(self.traces)

    @property
    def conforming(self) -> int:
        broken = {violation.case for violation in self.violations}
        return sum(case not in broken for case in self.traces)

    @property
    def ok(self) -> bool:
        return not self.violations

    def variants(self) -> Counter[tuple[str, ...]]:
        """How often each distinct sequence of event names occurs."""
        return Counter(tuple(event.name for event in trace) for trace in self.traces.values())

    def by_rule(self) -> Counter[str]:
        """How many cases break each rule."""
        return Counter(violation.rule for violation in self.violations)

    def format(self, *, top: int = 5) -> str:
        share = f" ({self.conforming / self.cases:.0%})" if self.cases else ""
        lines = [f"flow {self.flow.name}: {self.cases} cases, {self.conforming} conforming{share}"]
        if self.unassigned:
            lines.append(f"  {self.unassigned} events without a {self.flow.case.name}")
        if self.skipped:
            lines.append(f"  {len(self.skipped)} rules skipped below this granularity")
        if self.violations:
            lines.append("  broken rules:")
            lines.extend(f"    {count:>4}  {rule}" for rule, count in self.by_rule().most_common())
            lines.append("  first violations:")
            lines.extend(f"    {violation}" for violation in self.violations[:top])
        if self.traces:
            lines.append("  variants:")
            lines.extend(
                f"    {count:>4}  {' > '.join(names)}"
                for names, count in self.variants().most_common(top)
            )
        return "\n".join(lines)


class Flow:
    """Rules about the order of events within one kind of case.

    Args:
        name: A lowercase name such as ``checkout``.
        case: The dimension that identifies a case, usually an object dimension
            such as ``OrderId`` or ``CorrelationId``. An event belongs to the case
            named by its own field of that dimension, or else by a bound context.
        rules: The rules every case must satisfy. Nested iterables are flattened, so
            pattern helpers such as ``retry_rules(...)`` can be spread in or passed whole.
    """

    __slots__ = ("case", "event_types", "location", "name", "rules")

    def __init__(self, name: str, *, case: object, rules: Iterable[Rule | Iterable[Rule]]) -> None:
        if not _FLOW_NAME.fullmatch(name):
            msg = f"flow name {name!r} must be lowercase, with dots or underscores"
            raise ValueError(msg)
        self.name = name
        self.case: Dimension = dimension_of(case)
        self.rules: tuple[Rule, ...] = tuple(_flatten(rules))
        if not self.rules:
            msg = f"flow {name!r} has no rules"
            raise ValueError(msg)
        self.event_types: tuple[type[Event], ...] = tuple(
            dict.fromkeys(t for rule in self.rules for t in rule.event_types)
        )
        frame = inspect.currentframe()
        caller = frame.f_back if frame is not None else None
        self.location: tuple[str | None, int | None] = (
            (caller.f_code.co_filename, caller.f_lineno) if caller is not None else (None, None)
        )

    def __repr__(self) -> str:
        return f"Flow({self.name!r}, case={self.case.name!r}, rules={len(self.rules)})"

    def case_of(self, observation: Observation) -> str | None:
        """The case id an observation belongs to, from the event or its context."""
        value = fields_of(observation.event).get(self.case.name)
        if value is None:
            value = observation.context.get(self.case.name)
        return None if value is None else str(value)

    def check(
        self,
        observations: Iterable[Observation],
        *,
        granularity: Granularity = Granularity.DETAIL,
    ) -> FlowReport:
        """Group observations into cases and check every rule on every case.

        Args:
            observations: Events with their context, in the order they happened.
            granularity: The finest tier to check. Events finer than it are left
                out of the traces, and rules that mention them are skipped. Use
                ``Granularity.STEP`` on logs whose details are sampled.
        """
        checked = tuple(
            rule
            for rule in self.rules
            if all(t.granularity <= granularity for t in rule.event_types)
        )
        skipped = tuple(rule for rule in self.rules if rule not in checked)
        types = tuple(t for t in self.event_types if t.granularity <= granularity)
        traces: dict[str, list[Event]] = {}
        unassigned = 0
        for observation in observations:
            if not isinstance(observation.event, types):
                continue
            case = self.case_of(observation)
            if case is None:
                unassigned += 1
                continue
            traces.setdefault(case, []).append(observation.event)
        violations = tuple(
            Violation(self.name, case, str(rule), message)
            for case, trace in traces.items()
            for rule in checked
            if (message := rule.check(trace)) is not None
        )
        return FlowReport(
            flow=self,
            traces={case: tuple(trace) for case, trace in traces.items()},
            violations=violations,
            unassigned=unassigned,
            skipped=skipped,
        )


def _flatten(rules: Iterable[Rule | Iterable[Rule]]) -> Iterable[Rule]:
    for item in rules:
        if isinstance(item, Rule):
            yield item
        else:
            yield from item
