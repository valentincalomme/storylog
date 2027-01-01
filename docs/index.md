---
title: storylog
hide:
  - navigation
  - toc
  - path
---

<div class="hero" markdown>

![Logo of storylog: an open book with a timeline of events and tabs for log levels](assets/logo.png)

# storylog

**Logs that tell a story.** Turn log lines into typed events that you can test, check and analyse, with Python's own `logging`.

[Get started](quickstart.md){ .md-button .md-button--primary }
[Guides](guides/index.md){ .md-button }

</div>

Each event is a small class with a fixed name, a level, a granularity and fields drawn from a shared set of dimensions:

```python
--8<-- "tests/usage/quickstart/myapp/events.py"
```

You log it with the standard library `logging` module, and it becomes a structured record:

```python
--8<-- "tests/usage/quickstart/myapp/orders.py"
```

```json
{"time": "2026-12-20T21:22:42.676Z", "level": "INFO", "logger": "myapp.orders", "message": "order.placed", "order_id": "o-1"}
```

Once you have a log, storylog checks that each story in it followed the rules, and shows the ways they went:

![storylog report reads the log of a shop. Every checkout followed the rules, and it lists the different ways they went](https://valentincalomme.github.io/storylog/assets/recordings/report.gif)

The idea behind it is that logs tell a story. Read in order for one request, one order or one job, they should read like the pseudocode of what happened. storylog makes that story explicit, so it can be checked and analysed.

## What it does

<div class="grid cards" markdown>

- :lucide-tags:{ .lg .middle } **Gives every event a type**

    ---

    A name, a level and fields that are declared in one place, so a log line never changes by accident.

    [Design your events](design.md)

- :lucide-flask-conical:{ .lg .middle } **Tests your logs**

    ---

    A pytest fixture captures events as objects, so a test compares events instead of strings.

    [Test the story](cookbook/testing.md)

- :lucide-list-checks:{ .lg .middle } **Checks your code**

    ---

    Find plain-string log calls, wrong levels and events that are never logged, without running the code.

    [See what it checks](check-codes.md)

- :lucide-workflow:{ .lg .middle } **Follows the story**

    ---

    Declare which events belong together and in which order, and check it in tests and on production logs.

    [Follow the tutorial](tutorial.md)

- :lucide-chef-hat:{ .lg .middle } **Knows the common cases**

    ---

    Retries, timeouts, queues, batches and more each have a recipe, with the events and the tests.

    [Open the cookbook](cookbook/index.md)

- :lucide-chart-network:{ .lg .middle } **Shows what really happened**

    ---

    Read the logs back as events, and export them to process mining tools.

    [Mine your logs](cookbook/process-mining.md)

</div>

## Where to start

- **New here?** The [quick start](quickstart.md) is an event, a logger call and one line of setup. The [tutorial](tutorial.md) goes on from there, with a password reset told by its logs.
- **Deciding whether it fits?** [The demo](demo.md) is a service with an API, a queue and a worker, logged with storylog from end to end.
- **Something to do?** Each [guide](guides/index.md) is about one subject, and the [cookbook](cookbook/index.md) has a recipe for each situation.
- **Looking something up?** The [reference](reference/index.md) has the check codes, the settings and the changelog.
- **Want to help?** [Contributing](contributing/index.md) has the setup and the rules.

## Every example runs

Every code block in these docs is a section of a test in `tests/usage`, included when the site is built. The test suite runs every example, so an example that stops working fails a test.

A section is marked in the test file:

```python
# ;--8<-- [start:events]
class OrderPlaced(Event, name="order.placed"): ...
# ;--8<-- [end:events]
```

and a page includes it inside a code fence with `--8<-- "tests/usage/test_tutorial.py:events"`, the syntax of [pymdownx.snippets](https://facelessuser.github.io/pymdown-extensions/extensions/snippets/). `tests/test_docs.py` fails when an include does not resolve, when a section is not used by any page, or when the agent skills' copies of these pages are out of date; `python scripts/snippets.py sync` regenerates them.
