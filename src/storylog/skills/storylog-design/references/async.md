<!-- Generated from docs/cookbook/async.md by scripts/snippets.py. Do not edit: change the page or the usage tests, then run `python scripts/snippets.py sync`. -->

# Async code

Contexts are contextvars, so they follow the rules of contextvars: an asyncio task starts with a copy of the context it was created in, and a thread starts with none unless it is given one. Most of the time that does the right thing on its own. Three places need care: tasks that bind their own context, work handed to threads, and logging that must not block the event loop.

The code uses these imports:

```python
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
```

## Events and rules

A sync job fetches the pages of an API concurrently and stores each one. The job has a context, and each page has one too.

```python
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
```

## Tasks and threads

```python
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
```

- **Tasks inherit.** Every task created in the `TaskGroup` starts with a copy of the context, so `sync_id` reaches every page without being passed around.
- **Bindings inside a task stay there.** Each page binds its own `PageContext`. The pages run concurrently and finish out of order, and each event still carries its own page number, because a binding in one task never reaches another.
- **`asyncio.to_thread` copies the context** to the worker thread, so blocking code like `store` logs with the same context.

`loop.run_in_executor` does not copy the context. Run the function inside a copy:

```python
async def store_in(executor: Executor, items: list[int]) -> None:
    loop = asyncio.get_running_loop()
    # run_in_executor does not copy the context: run the function inside a copy.
    context = contextvars.copy_context()
    await loop.run_in_executor(executor, lambda: context.run(store, items))
```

## Logging without blocking

A handler that writes to a file, a socket or a slow terminal blocks the event loop while it writes. The standard fix is a `QueueHandler`, which puts records on a queue, and a `QueueListener`, which writes them from a background thread. The listener's thread has no context, so storylog's filters and the formatter belong on the `QueueHandler`, which runs in the thread that logged:

```python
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
```

The queue then carries finished lines, and the listener only writes them. From Python 3.12, `dictConfig` builds the same setup from a configuration, filters and formatter on the queue handler included:

```python
QUEUED_LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {
        "events": {"()": "storylog.EventFilter"},
        "context": {"()": "storylog.ContextFilter"},
    },
    "formatters": {
        "json": {"()": "storylog.JsonFormatter"},
        "line": {"format": "%(message)s"},
    },
    "handlers": {
        "write": {"class": "logging.StreamHandler", "formatter": "line"},
        "queue": {
            "class": "logging.handlers.QueueHandler",
            "handlers": ["write"],  # dictConfig builds the QueueListener
            "filters": ["events", "context"],
            "formatter": "json",
        },
    },
    "root": {"level": "INFO", "handlers": ["queue"]},
}


def start_queued_logging() -> None:
    logging.config.dictConfig(QUEUED_LOGGING)
    queued = logging.getHandlerByName("queue")
    if isinstance(queued, logging.handlers.QueueHandler) and queued.listener:
        queued.listener.start()  # stop it at shutdown, for example with atexit
```

It also needs `import logging.config`. On Python 3.11, `dictConfig` can't build the `QueueListener`, so use the function above.

## Tests

```python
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
```

`Source`, a fake paged API whose later pages answer first, and `Written`, which collects what the listener wrote, are helpers in `test_recipe_async.py`. That module also shows the two pitfalls below as tests.

## Pitfalls

- **Binding in the task that creates others, after it creates them.** A task copies the context when it is created. A binding made afterwards in the parent does not reach it.
- **Thread pools of your own.** `ThreadPoolExecutor.submit` does not copy the context either. Run the function inside `contextvars.copy_context()`, as with `run_in_executor`.
- **Filters on the listener's handler.** They run in the listener's thread, which sees no context and drops nothing that sampling should drop. Put `EventFilter` and `ContextFilter` on the `QueueHandler`.
- **A formatter on the listener's handler.** Before it queues a record, the `QueueHandler` formats it and folds any traceback into the message. A formatter behind it then writes `sync.finished` followed by the traceback as the message, which no longer reads back as an event. Give the `QueueHandler` the formatter, and the listener's handler a plain `%(message)s`.
