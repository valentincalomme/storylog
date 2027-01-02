# storylog

<img src="https://raw.githubusercontent.com/valentincalomme/storylog/main/docs/assets/logo.png" alt="Logo of storylog: an open book with a timeline of events and tabs for log levels" width="180">

[![Version](https://img.shields.io/github/v/release/valentincalomme/storylog?include_prereleases&label=version)](https://pypi.org/project/storylog/#history)
[![Python versions](https://img.shields.io/python/required-version-toml?tomlFilePath=https%3A%2F%2Fraw.githubusercontent.com%2Fvalentincalomme%2Fstorylog%2Fmain%2Fpyproject.toml)](https://github.com/valentincalomme/storylog/blob/main/pyproject.toml)
[![Downloads per month](https://img.shields.io/pypi/dm/storylog)](https://pypistats.org/packages/storylog)
[![Package repositories](https://img.shields.io/repology/repositories/python:storylog?label=package%20repositories)](https://repology.org/project/python:storylog/versions)
[![GitHub stars](https://img.shields.io/github/stars/valentincalomme/storylog?style=flat&label=stars)](https://github.com/valentincalomme/storylog)
[![License: MIT](https://img.shields.io/github/license/valentincalomme/storylog)](https://github.com/valentincalomme/storylog/blob/main/LICENSE)
[![Slimify](https://img.shields.io/endpoint?url=https%3A%2F%2Fvalentincalomme.github.io%2Fstorylog%2Fbadge.json)](https://github.com/valentincalomme/slimify)

[![CI](https://github.com/valentincalomme/storylog/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/valentincalomme/storylog/actions/workflows/ci.yml)
[![Test coverage](https://img.shields.io/badge/dynamic/toml?url=https%3A%2F%2Fraw.githubusercontent.com%2Fvalentincalomme%2Fstorylog%2Fmain%2F.config%2Fcoverage.toml&query=%24.report.fail_under&suffix=%25&label=coverage&color=brightgreen)](https://github.com/valentincalomme/storylog/blob/main/.config/coverage.toml)
[![ty](https://img.shields.io/endpoint?url=https%3A%2F%2Fraw.githubusercontent.com%2Fastral-sh%2Fty%2Fmain%2Fassets%2Fbadge%2Fv0.json)](https://github.com/astral-sh/ty)
[![Ruff](https://img.shields.io/endpoint?url=https%3A%2F%2Fraw.githubusercontent.com%2Fastral-sh%2Fruff%2Fmain%2Fassets%2Fbadge%2Fv2.json)](https://github.com/astral-sh/ruff)
[![uv](https://img.shields.io/endpoint?url=https%3A%2F%2Fraw.githubusercontent.com%2Fastral-sh%2Fuv%2Fmain%2Fassets%2Fbadge%2Fv0.json)](https://github.com/astral-sh/uv)
[![Docs: Zensical](https://img.shields.io/badge/docs-Zensical-FFA656?logo=zensical)](https://valentincalomme.github.io/storylog/)

Logs that tell a story.

Log lines are often loose strings, which nobody tests and nobody can query. With storylog, each one is a typed event, with a fixed name, a level and fields that you declare in one place. You log it with Python's own `logging`, so your handlers and the logs of other libraries keep working.

That also lets you check what happened, and not only read it. You declare which events belong together and in which order, and storylog checks that in your tests and on your production logs. Process mining tools can read the same logs.

![A terminal, where storylog report reads the log of a shop. Every checkout followed the rules, and it lists the different ways they went](https://valentincalomme.github.io/storylog/assets/recordings/report.gif)

## Install

You need Python 3.12 or later. Storylog has no dependencies.

```bash
uv add storylog
```

To read logs back with `storylog report` and `storylog export`, install `storylog[pydantic]` instead.

## Quick start

Declare an event, with the fields that it has:

```python
# myapp/events.py
from typing import Annotated

from storylog import Dimension, Event

OrderId = Annotated[str, Dimension("order_id")]


class OrderPlaced(Event, name="order.placed"):
    order_id: OrderId
```

Log it instead of a string:

```python
# myapp/orders.py
from myapp.events import OrderPlaced
from storylog import get_logger

logger = get_logger(__name__)


def place_order(order_id: str) -> None:
    # Place the order, then say so:
    logger.info(OrderPlaced(order_id=order_id))
```

Set up logging once, when your application starts:

```python
# myapp/__main__.py
from myapp.orders import place_order
from storylog import basic_config

basic_config()  # JSON lines on standard error; format="text" to read them yourself
place_order("o-1")
```

Each event becomes one line, with its name as the message:

```json
{"time": "2026-12-20T21:22:42.676Z", "level": "INFO", "logger": "myapp.orders", "message": "order.placed", "order_id": "o-1"}
```

In a test, the `events` fixture holds the events that your code logged:

```python
# tests/test_orders.py
from myapp.events import OrderPlaced
from myapp.orders import place_order
from storylog.testing import CapturedEvents


def test_placing_an_order_logs_it(events: CapturedEvents) -> None:
    place_order("o-1")
    assert events.of(OrderPlaced) == [OrderPlaced(order_id="o-1")]
```

## Check the whole story

A flow says what may happen in one case, such as one order or one password reset. Here, a reset starts with a request, and ends in exactly one way:

```python
password_reset = Flow(
    "password_reset",
    case=ResetId,
    rules=(
        init(ResetRequested),  # a reset starts with the request
        precedence(ResetLinkSent, (ResetTokenRejected, ResetCompleted)),  # no token before a link
        exactly_one(ResetCompleted, ResetExpired),  # and it ends exactly one way
    ),
)
```

`events.assert_conforms(password_reset)` checks that in a test, and `storylog report` checks it on log files. The [tutorial](https://valentincalomme.github.io/storylog/tutorial/) builds this example from the start.

## In GitHub Actions

Add one step after the one that installs your project. It finds strings that are still logged, wrong levels and events that are never logged, and shows them on the lines of the pull request:

```yaml
- run: uv sync --locked
- uses: valentincalomme/storylog@v0.1.0rc0
  with:
    command: uv run storylog
```

[Pre-commit and CI](https://valentincalomme.github.io/storylog/ci/) explains the settings, and has the same check as a git hook.

## Features

- `storylog audit` lists the log calls in existing code that still use plain strings, so you know where to start.
- `storylog check` reads your code without running it, and reports [what is wrong with its events and log calls](https://valentincalomme.github.io/storylog/check-codes/). There are hooks for prek and pre-commit.
- `storylog report` checks flows on log files, and shows the different ways that cases went.
- `storylog export` writes logs for process mining tools, as [OCEL 2.0, XES or CSV](https://valentincalomme.github.io/storylog/cookbook/process-mining/).
- `storylog catalog` makes [a page of everything your logs can say](https://valentincalomme.github.io/storylog/catalog/), with a diagram of each flow.
- `storylog skills` teaches [coding agents](https://valentincalomme.github.io/storylog/agents/) how to use storylog.
- [A pytest fixture](https://valentincalomme.github.io/storylog/cookbook/testing/) captures events as objects, so tests compare events instead of strings.
- Contexts add values such as a request id to every line. They follow a request [through web apps, queues and other services](https://valentincalomme.github.io/storylog/cookbook/web-apps/).
- [Sampling](https://valentincalomme.github.io/storylog/cookbook/sampling/) keeps or drops the details of whole cases, so that no story is cut in half.
- Ready-made events and rules for [common situations](https://valentincalomme.github.io/storylog/cookbook/): retries, timeouts, fallbacks, duplicates, queues, batches, timed steps and rejections.
- Logs are JSON, or text that is easier to read while you develop.
- Settings come from `pyproject.toml` or `storylog.toml`. `storylog config` shows the ones in effect.

## What to expect

- **You can start small.** Strings and events go through the same handler, so you can convert one log call at a time.
- **You write more up front.** Every event is a class, and every field is declared. That pays off when you test, query or analyse your logs, and less in a small script.
- **It writes logs, but doesn't store them.** Keep the tools that you use to collect and search them.
- **It is new.** The only release is a trial version, so names and settings can still change.

[The demo](https://valentincalomme.github.io/storylog/demo/) shows all of it in one service, with an API, a queue and a worker.

## Documentation

- [Quick start](https://valentincalomme.github.io/storylog/quickstart/) and [tutorial](https://valentincalomme.github.io/storylog/tutorial/) for your first events and flows.
- [Guides](https://valentincalomme.github.io/storylog/guides/) for one subject at a time, such as [designing events](https://valentincalomme.github.io/storylog/design/).
- [Cookbook](https://valentincalomme.github.io/storylog/cookbook/) with a recipe for each situation, such as [retries](https://valentincalomme.github.io/storylog/cookbook/retries/).
- [Reference](https://valentincalomme.github.io/storylog/reference/) for the check codes, every setting and the changelog.

## Contributing

The [documentation for contributors](https://valentincalomme.github.io/storylog/contributing/) has the setup, the commands and the rules for a pull request.

## License

[MIT](https://github.com/valentincalomme/storylog/blob/main/LICENSE)
