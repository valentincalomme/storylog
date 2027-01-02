# Async code

Contexts are contextvars, so they follow the rules of contextvars: an asyncio task starts with a copy of the context it was created in, and a thread starts with none unless it is given one. Most of the time that does the right thing on its own. Three places need care: tasks that bind their own context, work handed to threads, and logging that must not block the event loop.

The code uses these imports:

```python
--8<-- "tests/usage/test_recipe_async.py:imports"
```

## Events and rules

A sync job fetches the pages of an API concurrently and stores each one. The job has a context, and each page has one too.

```python
--8<-- "tests/usage/test_recipe_async.py:events"
```

## Tasks and threads

```python
--8<-- "tests/usage/test_recipe_async.py:tasks"
```

- **Tasks inherit.** Every task created in the `TaskGroup` starts with a copy of the context, so `sync_id` reaches every page without being passed around.
- **Bindings inside a task stay there.** Each page binds its own `PageContext`. The pages run concurrently and finish out of order, and each event still carries its own page number, because a binding in one task never reaches another.
- **`asyncio.to_thread` copies the context** to the worker thread, so blocking code like `store` logs with the same context.

`loop.run_in_executor` does not copy the context. Run the function inside a copy:

```python
--8<-- "tests/usage/test_recipe_async.py:executor"
```

## Logging without blocking

A handler that writes to a file, a socket or a slow terminal blocks the event loop while it writes. The standard fix is a `QueueHandler`, which puts records on a queue, and a `QueueListener`, which writes them from a background thread. The listener's thread has no context, so storylog's filters and the formatter belong on the `QueueHandler`, which runs in the thread that logged:

```python
--8<-- "tests/usage/test_recipe_async.py:queue"
```

The queue then carries finished lines, and the listener only writes them. From Python 3.12, `dictConfig` builds the same setup from a configuration, filters and formatter on the queue handler included:

```python
--8<-- "tests/usage/test_recipe_async_dictconfig.py:dictconfig"
```

It also needs `import logging.config`. On Python 3.11, `dictConfig` can't build the `QueueListener`, so use the function above.

## Tests

```python
--8<-- "tests/usage/test_recipe_async.py:tests"
```

`Source`, a fake paged API whose later pages answer first, and `Written`, which collects what the listener wrote, are helpers in `test_recipe_async.py`. That module also shows the two pitfalls below as tests.

## Pitfalls

- **Binding in the task that creates others, after it creates them.** A task copies the context when it is created. A binding made afterwards in the parent does not reach it.
- **Thread pools of your own.** `ThreadPoolExecutor.submit` does not copy the context either. Run the function inside `contextvars.copy_context()`, as with `run_in_executor`.
- **Filters on the listener's handler.** They run in the listener's thread, which sees no context and drops nothing that sampling should drop. Put `EventFilter` and `ContextFilter` on the `QueueHandler`.
- **A formatter on the listener's handler.** Before it queues a record, the `QueueHandler` formats it and folds any traceback into the message. A formatter behind it then writes `sync.finished` followed by the traceback as the message, which no longer reads back as an event. Give the `QueueHandler` the formatter, and the listener's handler a plain `%(message)s`.
