# Quick start

Three small pieces give you typed log events: an event class, a logger call, and one line of setup. Everything else in storylog builds on them, and you can add it when you need it.

```text
pip install storylog
```

## Declare an event

```python
# myapp/events.py
--8<-- "tests/usage/quickstart/myapp/events.py"
```

A dimension is a named, typed field, declared once and shared by every event that has it. An event is a class with a dotted name and dimensions as fields. Its name is the log message, so it never changes with the data.

## Log it

```python
# myapp/orders.py
--8<-- "tests/usage/quickstart/myapp/orders.py"
```

`get_logger` returns a standard `logging.Logger`, typed so that its methods take events. There is no format string and no `extra=`: the event is the message.

## Set up logging

```python
# myapp/__main__.py
--8<-- "tests/usage/quickstart/myapp/__main__.py"
```

Each event becomes one line, with its name as the message and its fields as keys:

```text
{"time": "2026-12-20T21:22:42.676Z", "level": "INFO", "logger": "myapp.orders", "message": "order.placed", "order_id": "o-1"}
```

With `STORYLOG_FORMAT=text` in the environment, or `basic_config(format="text")`, the same record is written for people:

```text
2026-12-20T21:22:42.676Z INFO    order.placed order_id=o-1
```

Lines from other libraries go through the same handler, so the whole log stays in one format.

## Test it

The `events` fixture, installed with storylog, captures events as objects, so a test compares events rather than strings:

```python
# tests/test_orders.py
--8<-- "tests/usage/quickstart/test_orders.py"
```

## Check it

```text
storylog check myapp --taxonomy myapp.events
```

The check reads the code without running it. It reports logger calls that still pass a plain string, events logged at another level than their own, and events that are declared but never logged. Run it in CI, and the events module stays the one list of what your logs can say.

A plain string instead of the event gives two findings: the string itself, and the event that is no longer logged.

![storylog check reports a string message, and an event that is never logged. After the fix, it has no findings](https://valentincalomme.github.io/storylog/assets/recordings/check.gif)

## When you need more

That is all storylog asks for. The rest is there for when a question comes up:

- **Which request was this?** Bind a context once, and every line carries its ids: [Tutorial](tutorial.md), step 7.
- **Did it happen in the right order?** Declare the story as a flow, and check it in tests and on production logs: [Tutorial](tutorial.md), step 8.
- **How do I log retries, timeouts, queues or web requests?** The [cookbook](cookbook/index.md) has a recipe for each.
- **Too many lines?** Sample the details of whole stories: [Sampling](cookbook/sampling.md).
- **What can our logs say?** Generate the [event catalog](catalog.md) from the code.
- **What actually happens in production?** Report on log files, or export them to process mining tools: [Process mining](cookbook/process-mining.md).
- **Settings, hooks and CI**: [Configuration](configuration.md) and [Pre-commit and CI](ci.md).
- **All of it in one service**: [the demo](demo.md).
