# storylog

<img src="https://raw.githubusercontent.com/valentincalomme/storylog/main/docs/assets/logo.png" alt="Logo of storylog: an open book with a timeline of events and tabs for log levels" width="180">

[![Slimify](https://img.shields.io/endpoint?url=https%3A%2F%2Fvalentincalomme.github.io%2Fstorylog%2Fbadge.json)](https://github.com/valentincalomme/slimify)

**Logs that tell a story.** The art of logging, made checkable. Declare a taxonomy of typed events, dimensions,
contexts and flows in Python; log it through the standard `logging` module; check it in
tests and CI; and read your logs back as an event log that process mining tools
understand (OCEL 2.0, XES, PM4Py data frames).

```python
with bind_context(RequestContext(correlation_id="req-1")):
    logger.info(OrderPlaced(order_id="o-1", customer_id="c-42", item_count=2))
```

```json
{"level": "INFO", "message": "order.placed", "order_id": "o-1", "customer_id": "c-42", "item_count": 2, "correlation_id": "req-1"}
```

Status: draft, Python 3.12+, no runtime dependencies (`storylog[pydantic]` to read logs
back).

## Install

You need Python 3.12 or later.

```sh
uv add storylog              # or: pip install storylog
uv add "storylog[pydantic]"  # also reads logs back as typed events
```

## The pieces

| Piece | What it does |
| --- | --- |
| `Dimension` | A named, typed field, optionally an object (`object_type="order"`) or an OpenTelemetry alias (`alias="error.type"`) |
| `Event` | A frozen dataclass with a constant name, a declared level and a granularity tier; `abstract=True` for shared bases |
| `LogContext`, `bind_context` | Values bound per request or job (correlation id, order id), added to every record |
| `storylog.asgi`, `storylog.propagation` | `ContextMiddleware` binds a context per request in any ASGI app; `inject` and `extract` carry contexts to other services and queue consumers in the W3C `baggage` header |
| `storylog.flows` | Declare-style rules per case: `init`, `response`, `precedence`, `succession`, `exactly_one`, `at_most`, ... |
| `basic_config` | One call at startup: a root handler with both filters and a formatter; `format="text"` or `STORYLOG_FORMAT=text` for logs people read |
| `JsonFormatter`, `TextFormatter` | One record per line, as JSON or as readable `key=value` text; `storylog report` reads both |
| `EventFilter`, `ContextFilter`, `CaseSampler` | Unpack events into structured records, add context, keep or drop whole cases per tier |
| `events` fixture | Typed events in tests, level checks, `assert_conforms(flow)` |
| `storylog.checks` | One test that checks the taxonomy, the flows and every logger call |
| `python -m storylog` | `audit` (plain-string calls to convert), `check` (static checks), `report` (flow conformance and variants on log files), `export` (OCEL 2.0, XES, CSV), `catalog` (a markdown page of the taxonomy, with flow diagrams), `skills` (install the agent skills), `config` (the settings in effect) |
| Agent skills | `storylog-adopt`, `storylog-design` and `storylog-analyze` teach a coding agent to use the library; `python -m storylog skills install --dest .claude/skills` |
| `storylog.patterns.retry` | How to log retries: abstract events, dimensions, flow rules and a stamina hook |
| `storylog.patterns.timeout` | How to log deadlines: an abstract timed-out event, deadline and elapsed dimensions, a `Deadline` and flow rules |
| `storylog.patterns.fallback` | How to log fallbacks: abstract fallback-used and unavailable events, fallback and answered-by dimensions, flow rules |
| `storylog.patterns.duplicate` | How to log redeliveries: an abstract duplicate-ignored event and flow rules |
| `storylog.patterns.queue` | How to log queue hand-offs: abstract enqueued and processed events, queue dimensions, `wait_ms` and flow rules |
| `storylog.patterns.batch` | How to log batches: abstract batch and item events, count dimensions, flow rules for the batch and each item |
| `storylog.patterns.timed_step` | How to log long steps: abstract started, completed and failed events, a duration dimension, `stopwatch` and flow rules |
| `storylog.patterns.rejection` | How to log whose fault a failure was: abstract rejected and failed events, HTTP route and status dimensions, flow rules |
| `storylog.parse`, `storylog.export` | Logs back to typed events; OCEL 2.0, XES and PM4Py rows |

## Quick look

The least there is to it (the [quick start](https://valentincalomme.github.io/storylog/quickstart/)):

```python
OrderId = Annotated[str, Dimension("order_id")]


class OrderPlaced(Event, name="order.placed"):
    order_id: OrderId


basic_config()  # once, at startup
get_logger(__name__).info(OrderPlaced(order_id="o-1"))
```

```text
{"time": "2026-12-20T21:22:42.676Z", "level": "INFO", "logger": "myapp.orders", "message": "order.placed", "order_id": "o-1"}
```

And where it goes, with objects, granularity, flows and tests:

```python
# telemetry/dimensions.py
OrderId = Annotated[str, Dimension("order_id", object_type="order", high_cardinality=True)]


# telemetry/events.py
class OrderPlaced(Event, name="order.placed", granularity=Granularity.MILESTONE):
    order_id: OrderId
    item_count: ItemCount


# telemetry/flows.py
payment = Flow(
    "payment",
    case=OrderId,
    rules=(
        retry_rules(
            AuthorizationAttemptFailed,
            succeeded=(PaymentAuthorized, PaymentDeclined),
            exhausted=AuthorizationExhausted,
            max_attempts=3,
        ),
        exactly_one(PaymentAuthorized, PaymentDeclined, AuthorizationExhausted),
        succession(PaymentAuthorized, OrderPlaced),
    ),
)


# tests
def test_recovered_outage(events):
    checkout(...)
    events.assert_conforms(payment)
```

```text
$ python -m storylog report shop.log --taxonomy shop.telemetry --flow payment
131 events read, checked at detail granularity

flow payment: 40 cases, 40 conforming (100%)
  variants:
      22  payment.authorized > order.placed
       6  payment.declined
       5  payment.authorization.attempt_failed > payment.authorization.attempt_failed > payment.authorized > order.placed
```

## Static check codes

| Codes | Area |
| --- | --- |
| EL100 to EL106 | Taxonomy: names, duplicates, fields that are not dimensions, conflicting definitions, alias collisions |
| EL201 to EL206 | Call sites: string messages, unregistered or abstract events, dropped arguments, wrong levels |
| EL301, EL302 | Coverage: events never logged, stale `unlogged` entries |
| EL401 to EL404 | Flows: unknown events, unknown case dimension, events that cannot carry the case, duplicate names |

## The example

[`examples/shop`](https://github.com/valentincalomme/storylog/tree/main/examples/shop) dogfoods everything: two case notions (request and order), a flaky payment
gateway retried with stamina, sampling of retry details, and declared flows.

```sh
PYTHONPATH=examples python -m shop > shop.log
PYTHONPATH=examples python -m storylog report shop.log --taxonomy shop.telemetry
PYTHONPATH=examples python -m shop --detail-rate 0.3 > sampled.log
PYTHONPATH=examples python -m storylog report sampled.log --taxonomy shop.telemetry --granularity step
PYTHONPATH=examples python -m storylog export shop.log --taxonomy shop.telemetry --format ocel -o shop.jsonocel
```

`tests/fixtures/brokenshop` breaks every rule on purpose; its `# expect:` comments are
asserted by the tests.

## The demo

[`demo/`](https://github.com/valentincalomme/storylog/tree/main/demo) is docflow, a document-processing service built the way a real project would use
storylog: a FastAPI app with the ASGI middleware, a SQLite queue whose jobs carry the
request's context as baggage, a worker that retries a flaky OCR service with stamina,
sampled production logging through a queue handler, and tests at every level. It is also
the end-to-end test: `just demo::check` runs the API and the worker as two processes,
then `storylog report` on both logs.

```sh
cd demo && uv run docflow demo
```

[The demo's README](https://github.com/valentincalomme/storylog/blob/main/demo/README.md) maps every storylog feature to the file that uses it, and lists the few
that a real service did not need.

## In your hooks and CI

```toml
# pyproject.toml, or the same keys in storylog.toml
[tool.storylog]
package = "myapp"
taxonomy = "myapp.telemetry"

[tool.storylog.check]
strict = true             # warnings fail too; every setting has a default
```

```yaml
# .pre-commit-config.yaml (pre-commit or prek)
- repo: https://github.com/valentincalomme/storylog
  rev: v0.1.0
  hooks:
    - id: storylog-check
```

```yaml
# a GitHub Actions step, after installing the project: annotations on the pull request
- uses: valentincalomme/storylog@v0.1.0
  with:
    command: uv run storylog
```

Both run the `storylog` of the project's own environment and read the same settings. `storylog config` prints the settings in effect, `storylog config --defaults` all of them. See [Pre-commit and CI](https://valentincalomme.github.io/storylog/ci/) and [Configuration](https://valentincalomme.github.io/storylog/configuration/).

## Docs, tested

`docs/` is [the docs site](https://valentincalomme.github.io/storylog/), built with [Zensical](https://zensical.org) from `zensical.toml` and published to GitHub Pages by `.github/workflows/docs.yml` on every push to main. It has a quick start, a tutorial, a design guide, a cookbook of logging patterns
(retries, timeouts, fallbacks, duplicates, queue hand-offs, web apps, async code,
batches, timed steps, rejections, sampling, testing, process mining), the demo, the check codes,
configuration, the event catalog, and a page on coding agents. Every code block in it is a section of a test in `tests/usage`, included with
[pymdownx.snippets](https://facelessuser.github.io/pymdown-extensions/extensions/snippets/),
so the test suite runs every example.

The agent skills in `src/storylog/skills` carry the same pages as reference files.
`scripts/snippets.py` generates them, and `tests/test_docs.py` fails when an include is
broken, a test section is used by no page, or a generated file is stale.

```sh
just serve-docs    # or: just docs
just sync          # after changing a docs page or a usage test
uv run python scripts/snippets.py expand cookbook/retries.md   # a page with its code inlined
```

## Development

See [CONTRIBUTING.md](https://github.com/valentincalomme/storylog/blob/main/CONTRIBUTING.md) for the commands, the format of commits and the changelog, and releasing.

## License

[MIT](https://github.com/valentincalomme/storylog/blob/main/LICENSE)
