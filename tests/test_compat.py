"""Python 3.11 treats the records that filters return like later versions do.

Storylog changes `logging` for that on 3.11 only. These tests run on every version, so they
also show that the result is what Python itself does from 3.12.
"""

from __future__ import annotations

import copy
import logging
from collections.abc import Iterator

import pytest

from storylog._compat import FilterResult


class Seen(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.messages.append(record.getMessage())


@pytest.fixture
def seen() -> Seen:
    return Seen()


@pytest.fixture
def logger(seen: Seen) -> Iterator[logging.Logger]:
    """A logger of its own, which only writes to ``seen``."""
    logger = logging.Logger("test_compat")
    logger.addHandler(seen)
    yield logger
    logger.removeHandler(seen)


class Shout(logging.Filter):
    """Returns another record, like storylog's own filters."""

    def filter(self, record: logging.LogRecord) -> FilterResult:
        louder = copy.copy(record)
        louder.msg = f"{record.msg}!"
        return louder


class TestFiltersThatReturnARecord:
    def test_the_handler_writes_that_record(self, logger: logging.Logger, seen: Seen) -> None:
        seen.addFilter(Shout())
        logger.info("hello")
        assert seen.messages == ["hello!"]

    def test_the_next_filter_gets_that_record(self, logger: logging.Logger, seen: Seen) -> None:
        seen.addFilter(Shout())
        seen.addFilter(Shout())
        logger.info("hello")
        assert seen.messages == ["hello!!"]

    def test_on_a_logger_every_handler_gets_that_record(
        self, logger: logging.Logger, seen: Seen
    ) -> None:
        other = Seen()
        logger.addHandler(other)
        logger.addFilter(Shout())
        logger.info("hello")
        assert (seen.messages, other.messages) == (["hello!"], ["hello!"])


class TestOtherFilters:
    """Applications have filters of their own, and those must keep working."""

    def test_true_keeps_the_record_and_false_drops_it(
        self, logger: logging.Logger, seen: Seen
    ) -> None:
        seen.addFilter(lambda record: record.msg != "secret")
        logger.info("hello")
        logger.info("secret")
        assert seen.messages == ["hello"]

    def test_on_a_logger_false_drops_the_record_for_every_handler(
        self, logger: logging.Logger, seen: Seen
    ) -> None:
        logger.addFilter(lambda record: record.msg != "secret")
        logger.info("hello")
        logger.info("secret")
        assert seen.messages == ["hello"]

    def test_a_disabled_logger_stays_silent(self, logger: logging.Logger, seen: Seen) -> None:
        logger.disabled = True
        logger.handle(logging.makeLogRecord({"msg": "hello"}))
        assert seen.messages == []

    def test_a_filter_method_of_a_subclass_may_still_return_a_bool(self) -> None:
        class OnlyHello(Seen):
            def filter(self, record: logging.LogRecord) -> bool:
                return record.msg == "hello"

        handler = OnlyHello()
        handler.handle(logging.makeLogRecord({"msg": "hello"}))
        handler.handle(logging.makeLogRecord({"msg": "secret"}))
        assert handler.messages == ["hello"]
