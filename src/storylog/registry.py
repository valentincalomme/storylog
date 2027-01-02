"""Collect events, contexts and flows from a package and validate them as one taxonomy."""

from __future__ import annotations

import importlib
import pkgutil
from collections.abc import Iterable, Iterator, Mapping
from types import ModuleType
from typing import TypeVar

from storylog.context import LogContext
from storylog.dimension import Dimension
from storylog.event import Event, is_abstract
from storylog.findings import Finding, Severity
from storylog.flows import Flow
from storylog.schema import Schema, describe
from storylog.structured import Structured
from storylog.taxonomy import DEFAULT_NAME_PATTERN, validate_flows, validate_taxonomy

__all__ = [
    "EventRegistry",
    "TaxonomyError",
    "collect_contexts",
    "collect_events",
    "collect_flows",
]

T = TypeVar("T", bound=Structured)


class TaxonomyError(Exception):
    """The taxonomy breaks its rules. ``findings`` lists every error."""

    def __init__(self, findings: Iterable[Finding]) -> None:
        self.findings = tuple(findings)
        super().__init__("\n".join(str(f) for f in self.findings))


def collect_events(package: str) -> tuple[type[Event], ...]:
    """Import a package or module and return the named events defined in it.

    Subpackages and submodules are imported too. Only classes whose module lives
    under ``package`` count, so re-exported classes from elsewhere are ignored, and
    abstract events are left out because they are never logged themselves.
    """
    found = (e for e in _collect_classes(package, Event) if not is_abstract(e))
    return tuple(sorted(found, key=lambda e: (e.name, _qualified(e))))


def collect_contexts(package: str) -> tuple[type[LogContext], ...]:
    """Like ``collect_events``, for LogContext subclasses."""
    return tuple(sorted(_collect_classes(package, LogContext), key=_qualified))


def collect_flows(package: str) -> tuple[Flow, ...]:
    """Return the Flow objects assigned to module globals under ``package``."""
    found: dict[int, Flow] = {}
    for module in _modules(package):
        for value in vars(module).values():
            if isinstance(value, Flow) and _defined_under(value, module, package):
                found[id(value)] = value
    return tuple(sorted(found.values(), key=lambda f: f.name))


def _defined_under(flow: Flow, module: ModuleType, package: str) -> bool:
    return module.__name__ == package or module.__name__.startswith(f"{package}.")


def _modules(package: str) -> list[ModuleType]:
    root = importlib.import_module(package)
    modules: list[ModuleType] = [root]
    search_path: list[str] | None = getattr(root, "__path__", None)
    if search_path is not None:
        modules.extend(
            importlib.import_module(info.name)
            for info in pkgutil.walk_packages(search_path, prefix=f"{package}.")
        )
    return modules


def _collect_classes(package: str, base: type[T]) -> list[type[T]]:
    prefix = f"{package}."
    found: dict[type[T], None] = {}
    for module in _modules(package):
        for value in vars(module).values():
            if (
                isinstance(value, type)
                and issubclass(value, base)
                and value is not base
                and (value.__module__ == package or value.__module__.startswith(prefix))
            ):
                found[value] = None
    return list(found)


def _qualified(cls: type) -> str:
    return f"{cls.__module__}.{cls.__qualname__}"


class EventRegistry(Mapping[str, type[Event]]):
    """A validated, read-only mapping from event name to event class.

    It also holds the taxonomy's contexts and flows. Construction fails loudly with
    TaxonomyError when any rule is broken, so code that depends on the registry (the
    parser, the exporters, the reports) never sees a half-valid taxonomy.
    """

    def __init__(
        self,
        events: Iterable[type[Event]],
        contexts: Iterable[type[LogContext]] = (),
        flows: Iterable[Flow] = (),
        *,
        name_pattern: str = DEFAULT_NAME_PATTERN,
    ) -> None:
        events = tuple(events)
        self.contexts: tuple[type[LogContext], ...] = tuple(contexts)
        self.flows: tuple[Flow, ...] = tuple(flows)
        findings = [
            *validate_taxonomy(events, self.contexts, name_pattern=name_pattern),
            *validate_flows(self.flows, events, self.contexts),
        ]
        errors = [f for f in findings if f.severity is Severity.ERROR]
        if errors:
            raise TaxonomyError(errors)
        self._by_name: dict[str, type[Event]] = {event.name: event for event in events}

    @classmethod
    def from_package(
        cls, package: str, *, name_pattern: str = DEFAULT_NAME_PATTERN
    ) -> EventRegistry:
        """Collect the events, contexts and flows defined under ``package``."""
        return cls(
            collect_events(package),
            collect_contexts(package),
            collect_flows(package),
            name_pattern=name_pattern,
        )

    def __getitem__(self, name: str) -> type[Event]:
        return self._by_name[name]

    def __iter__(self) -> Iterator[str]:
        return iter(self._by_name)

    def __len__(self) -> int:
        return len(self._by_name)

    def spec(self, name: str) -> Schema:
        return describe(self[name])

    def flow(self, name: str) -> Flow:
        for flow in self.flows:
            if flow.name == name:
                return flow
        raise KeyError(name)

    def dimensions(self) -> dict[str, Dimension]:
        """Every dimension used by a registered event or context, by name."""
        found = {
            field.dimension.name: field.dimension
            for cls in (*self.values(), *self.contexts)
            for field in describe(cls).fields
            # Always true in a valid registry (EL103), but the type checker can't know that.
            if field.dimension is not None
        }
        return dict(sorted(found.items()))
