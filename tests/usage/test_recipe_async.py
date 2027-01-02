"""Recipe: async code. Contexts across tasks and threads, and logging that does not block."""

from __future__ import annotations

import io
import json
from collections.abc import Iterator
from typing import Any

# isort: split
# --8<-- [start:imports]
import asyncio
import contextvars
import logging
import logging.handlers
import queue
from concurrent.futures import Executor, ThreadPoolExecutor
from typing import Annotated, TextIO

import pytest

from storylog import (
    ContextFilter,
    Dimension,
    Event,
    EventFilter,
    Granularity,
    JsonFormatter,
    LogContext,
    bind_context,
    get_logger,
)
from storylog.flows import Flow, end, precedence, response
from storylog.testing import CapturedEvents

# --8<-- [end:imports]

# --8<-- [start:events]
SyncId = Annotated[str, Dimension("sync_id", object_type="sync", high_cardinality=True)]
PageNumber = Annotated[int, Dimension("page_number")]
ItemCount = Annotated[int, Dimension("item_count")]
PageCount = Annotated[int, Dimension("page_count")]


class SyncContext(LogContext):
    sync_id: SyncId


class PageContext(LogContext):
    page_number: PageNumber


class PageFetched(Event, name="sync.page_fetched", granularity=Granularity.DETAIL):
    item_count: ItemCount


class PageStored(Event, name="sync.page_stored", granularity=Granularity.DETAIL):
    item_count: ItemCount


class SyncFinished(Event, name="sync.finished", granularity=Granularity.MILESTONE):
    page_count: PageCount


sync_flow = Flow(
    "sync",
    case=SyncId,
    rules=(
        response(PageFetched, PageStored),
        precedence(PageStored, SyncFinished),
        end(SyncFinished),
    ),
)
# --8<-- [end:events]


class Source:
    """A paged API: page n has n items, and later pages answer first."""

    def __init__(self, pages: int) -> None:
        self.pages = pages

    async def fetch(self, number: int) -> list[int]:
        await asyncio.sleep((self.pages - number) * 0.002)
        return list(range(number))


# --8<-- [start:tasks]
logger = get_logger(__name__)


async def sync(sync_id: str, source: Source) -> None:
    with bind_context(SyncContext(sync_id=sync_id)):
        # Every task starts with a copy of the context it was created in.
        async with asyncio.TaskGroup() as group:
            for number in range(1, source.pages + 1):
                group.create_task(sync_page(number, source))
        logger.info(SyncFinished(page_count=source.pages))


async def sync_page(number: int, source: Source) -> None:
    # A binding inside a task stays in that task: concurrent pages do not mix.
    with bind_context(PageContext(page_number=number)):
        items = await source.fetch(number)
        logger.info(PageFetched(item_count=len(items)))
        await asyncio.to_thread(store, items)  # to_thread copies the context


def store(items: list[int]) -> None:
    """Blocking work, run in a thread."""
    logger.info(PageStored(item_count=len(items)))


# --8<-- [end:tasks]


# --8<-- [start:executor]
async def store_in(executor: Executor, items: list[int]) -> None:
    loop = asyncio.get_running_loop()
    # run_in_executor does not copy the context: run the function inside a copy.
    context = contextvars.copy_context()
    await loop.run_in_executor(executor, lambda: context.run(store, items))


# --8<-- [end:executor]


# --8<-- [start:queue]
def configure_queued_logging(stream: TextIO) -> logging.handlers.QueueListener:
    """Format in the caller's thread, where the context is; write in a background thread."""
    records: queue.SimpleQueue[logging.LogRecord] = queue.SimpleQueue()
    to_queue = logging.handlers.QueueHandler(records)
    to_queue.addFilter(EventFilter())
    to_queue.addFilter(ContextFilter())  # here: the listener's thread sees no context
    to_queue.setFormatter(JsonFormatter())  # the line is final before it is queued
    writer = logging.StreamHandler(stream)
    writer.setFormatter(logging.Formatter("%(message)s"))
    listener = logging.handlers.QueueListener(records, writer)
    root = logging.getLogger()
    root.addHandler(to_queue)
    root.setLevel(logging.INFO)
    listener.start()
    return listener


# --8<-- [end:queue]


class Written:
    """What the queue listener wrote. Reading stops the listener, which drains the queue."""

    def __init__(self) -> None:
        self.stream = io.StringIO()
        self.listener: logging.handlers.QueueListener | None = configure_queued_logging(self.stream)

    def stop(self) -> None:
        if self.listener is not None:  # stopping twice fails on Python 3.12
            self.listener.stop()
            self.listener = None

    def lines(self) -> list[dict[str, Any]]:
        self.stop()
        return [json.loads(line) for line in self.stream.getvalue().splitlines()]


@pytest.fixture
def written() -> Iterator[Written]:
    written = Written()
    yield written
    written.stop()


# --8<-- [start:tests]
def test_each_task_keeps_its_own_context(events: CapturedEvents) -> None:
    asyncio.run(sync("s-1", Source(pages=3)))

    pages = [c for c in events.captured if not isinstance(c.event, SyncFinished)]
    assert len(pages) == 6
    for captured in pages:
        # Page n has n items, so each event shows which page context it saw.
        assert isinstance(captured.event, PageFetched | PageStored)
        assert captured.context == {"sync_id": "s-1", "page_number": captured.event.item_count}
    assert events.captured[-1].context == {"sync_id": "s-1"}
    events.assert_conforms(sync_flow)


def test_run_in_executor_needs_a_copy_of_the_context(events: CapturedEvents) -> None:
    async def both(executor: Executor) -> None:
        with bind_context(SyncContext(sync_id="s-2")):
            await store_in(executor, [1])
            await asyncio.get_running_loop().run_in_executor(executor, store, [1, 2])

    with ThreadPoolExecutor(max_workers=1) as executor:
        asyncio.run(both(executor))

    copied, plain = events.captured
    assert copied.context == {"sync_id": "s-2"}
    assert plain.context == {}  # the plain call lost it


def test_queued_logging_keeps_the_context(written: Written) -> None:
    asyncio.run(sync("s-3", Source(pages=2)))

    lines = written.lines()  # written by the listener's thread
    fetched = [line for line in lines if line["message"] == "sync.page_fetched"]
    assert sorted(line["page_number"] for line in fetched) == [1, 2]
    assert {line["sync_id"] for line in lines} == {"s-3"}


# --8<-- [end:tests]


def test_a_context_filter_on_the_writer_sees_nothing() -> None:
    """The pitfall: filters on the listener's handler run in the listener's thread."""
    stream = io.StringIO()
    records: queue.SimpleQueue[logging.LogRecord] = queue.SimpleQueue()
    to_queue = logging.handlers.QueueHandler(records)
    to_queue.addFilter(EventFilter())
    writer = logging.StreamHandler(stream)
    writer.addFilter(ContextFilter())
    writer.setFormatter(JsonFormatter())
    listener = logging.handlers.QueueListener(records, writer)
    logging.getLogger().addHandler(to_queue)
    logging.getLogger().setLevel(logging.INFO)
    listener.start()
    try:
        with bind_context(SyncContext(sync_id="s-4")):
            logger.info(SyncFinished(page_count=0))
    finally:
        listener.stop()
    [line] = [json.loads(line) for line in stream.getvalue().splitlines()]
    assert "sync_id" not in line


def test_a_formatter_on_the_writer_buries_the_event_in_a_traceback() -> None:
    """The other pitfall: the queue handler folds a traceback into the message."""
    stream = io.StringIO()
    records: queue.SimpleQueue[logging.LogRecord] = queue.SimpleQueue()
    to_queue = logging.handlers.QueueHandler(records)
    to_queue.addFilter(EventFilter())
    to_queue.addFilter(ContextFilter())
    writer = logging.StreamHandler(stream)
    writer.setFormatter(JsonFormatter())
    listener = logging.handlers.QueueListener(records, writer)
    logging.getLogger().addHandler(to_queue)
    logging.getLogger().setLevel(logging.INFO)
    listener.start()
    try:
        try:
            raise ValueError("boom")
        except ValueError:
            logger.info(SyncFinished(page_count=0), exc_info=True)
    finally:
        listener.stop()
    [line] = [json.loads(line) for line in stream.getvalue().splitlines()]
    assert line["message"].startswith("sync.finished\nTraceback")  # no longer the event's name
