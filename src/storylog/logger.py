"""A typed view of standard library loggers that only accepts events."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from types import TracebackType
from typing import Protocol, TypeAlias

from storylog.event import Event

__all__ = ["EventLogger", "ExcInfo", "get_logger"]

ExcInfo: TypeAlias = (
    bool
    | BaseException
    | tuple[type[BaseException], BaseException, TracebackType | None]
    | tuple[None, None, None]
    | None
)


class EventLogger(Protocol):
    """The part of ``logging.Logger`` used for events, with the message typed as Event.

    ``logging.Logger`` satisfies this protocol structurally, so ``get_logger`` needs
    no cast and no wrapper: at runtime it returns the plain standard library logger.
    """

    def debug(
        self,
        event: Event,
        /,
        *,
        exc_info: ExcInfo = None,
        stack_info: bool = False,
        stacklevel: int = 1,
        extra: Mapping[str, object] | None = None,
    ) -> None: ...

    def info(
        self,
        event: Event,
        /,
        *,
        exc_info: ExcInfo = None,
        stack_info: bool = False,
        stacklevel: int = 1,
        extra: Mapping[str, object] | None = None,
    ) -> None: ...

    def warning(
        self,
        event: Event,
        /,
        *,
        exc_info: ExcInfo = None,
        stack_info: bool = False,
        stacklevel: int = 1,
        extra: Mapping[str, object] | None = None,
    ) -> None: ...

    def error(
        self,
        event: Event,
        /,
        *,
        exc_info: ExcInfo = None,
        stack_info: bool = False,
        stacklevel: int = 1,
        extra: Mapping[str, object] | None = None,
    ) -> None: ...

    def exception(
        self,
        event: Event,
        /,
        *,
        exc_info: ExcInfo = True,
        stack_info: bool = False,
        stacklevel: int = 1,
        extra: Mapping[str, object] | None = None,
    ) -> None: ...

    def critical(
        self,
        event: Event,
        /,
        *,
        exc_info: ExcInfo = None,
        stack_info: bool = False,
        stacklevel: int = 1,
        extra: Mapping[str, object] | None = None,
    ) -> None: ...

    def log(
        self,
        level: int,
        event: Event,
        /,
        *,
        exc_info: ExcInfo = None,
        stack_info: bool = False,
        stacklevel: int = 1,
        extra: Mapping[str, object] | None = None,
    ) -> None: ...

    def isEnabledFor(self, level: int) -> bool: ...  # noqa: N802 (stdlib name)


def get_logger(name: str | None = None) -> EventLogger:
    """Return ``logging.getLogger(name)``, typed so that only events can be logged."""
    return logging.getLogger(name)
