<!-- Generated from docs/tutorial.md by scripts/snippets.py. Do not edit: change the page or the usage tests, then run `python scripts/snippets.py sync`. -->

# Tutorial: a password reset, told by its logs

This tutorial instruments a password reset from scratch. A user asks for a reset link, the link is sent, and the user either sets a new password in time or comes back too late. By the end, every log line is a typed event, the story of each reset is declared as a flow, and the tests check that story.

The code comes from `tests/usage/test_tutorial.py`, where it runs as a test module. In a project, the pieces go in separate modules; the comments say where. The code on this page uses these imports:

```python
import logging
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated

from storylog import (
    Dimension,
    Event,
    EventRegistry,
    Granularity,
    LogContext,
    basic_config,
    bind_context,
    get_logger,
)
from storylog.flows import Flow, exactly_one, init, precedence
from storylog.parse import EventParser
from storylog.testing import CapturedEvents
```

## 1. Dimensions

A dimension is a named, typed field that events share. Declaring it once is what keeps `user_id` from also appearing as `user`, `uid` and `userId` across a codebase.

```python
# myapp/telemetry/dimensions.py
UserId = Annotated[str, Dimension("user_id", object_type="user", high_cardinality=True)]
ResetId = Annotated[str, Dimension("reset_id", object_type="password_reset", high_cardinality=True)]
Channel = Annotated[str, Dimension("channel", description="How the link is sent: email or sms")]
RejectReason = Annotated[str, Dimension("reject_reason", description="Why a token was refused")]
AgeMinutes = Annotated[
    int, Dimension("age_minutes", description="Minutes since the reset was requested")
]
```

`object_type` marks the things a story can be about: a user, a password reset. They become cases for flows and objects in process mining exports. `high_cardinality` flags ids, so tooling knows not to use them as metric labels. The description is for the people who read the taxonomy.

## 2. Events

An event is a class with a name, a level, a granularity and fields. Every field is a dimension.

```python
# myapp/telemetry/events.py
class ResetRequested(Event, name="password_reset.requested", granularity=Granularity.MILESTONE):
    """A user asked for a reset link. Milestones outline the story."""

    reset_id: ResetId
    user_id: UserId
    channel: Channel


class ResetLinkSent(Event, name="password_reset.link_sent"):
    """The link left our system. Defaults: level INFO, granularity STEP."""

    reset_id: ResetId
    channel: Channel


class ResetTokenRejected(
    Event, name="password_reset.token_rejected", granularity=Granularity.DETAIL
):
    """A wrong token was tried. Expected now and then, so INFO and a detail."""

    reset_id: ResetId
    reject_reason: RejectReason


class ResetCompleted(Event, name="password_reset.completed", granularity=Granularity.MILESTONE):
    reset_id: ResetId
    user_id: UserId


class ResetExpired(
    Event,
    name="password_reset.expired",
    level=logging.WARNING,
    granularity=Granularity.MILESTONE,
):
    """The link was used too late. Worth a look if it happens often, so WARNING."""

    reset_id: ResetId
    age_minutes: AgeMinutes
```

The name is dotted and lowercase: a namespace, then what happened, in the past tense. It is the log message, so it never changes with the data. The level says how much an occurrence matters to whoever watches the system; the granularity says how zoomed in it is on the story. Both belong to the event: an event that would need two levels is two events. Designing events has the rules of thumb.

Events are frozen dataclasses. Constructing one with a missing or unknown field fails in the type checker, before the code runs.

## 3. Logging events

```python
# myapp/reset.py
logger = get_logger(__name__)

RESET_TTL = timedelta(minutes=30)


@dataclass
class PendingReset:
    user_id: str
    token: str
    requested_at: datetime


_pending: dict[str, PendingReset] = {}


def send_link(user_id: str, token: str, *, channel: str) -> None:
    """Your email or SMS gateway."""


def request_reset(user_id: str, *, channel: str, now: datetime) -> tuple[str, str]:
    """Create a reset and send its link. Returns the reset id and the token."""
    reset_id = f"rst-{secrets.token_hex(4)}"
    token = secrets.token_urlsafe(16)
    _pending[reset_id] = PendingReset(user_id, token, now)
    logger.info(ResetRequested(reset_id=reset_id, user_id=user_id, channel=channel))
    send_link(user_id, token, channel=channel)
    logger.info(ResetLinkSent(reset_id=reset_id, channel=channel))
    return reset_id, token


def complete_reset(reset_id: str, token: str, *, now: datetime) -> bool:
    """Accept the new password if the token is right and fresh."""
    pending = _pending[reset_id]
    age = now - pending.requested_at
    if age > RESET_TTL:
        del _pending[reset_id]
        minutes = int(age.total_seconds() // 60)
        logger.warning(ResetExpired(reset_id=reset_id, age_minutes=minutes))
        return False
    if not secrets.compare_digest(token, pending.token):
        logger.info(ResetTokenRejected(reset_id=reset_id, reject_reason="mismatch"))
        return False
    del _pending[reset_id]
    logger.info(ResetCompleted(reset_id=reset_id, user_id=pending.user_id))
    return True
```

`get_logger` returns a standard `logging.Logger`, typed so that its methods take events. There is no format string and no `extra=`: the event is the message.

## 4. Configuring logging

One call, where the application starts:

```python
# myapp/__main__.py
def start_logging() -> None:
    """Call it once, where the application starts."""
    basic_config()  # JSON lines on standard error, through both filters
```

`basic_config` adds a handler to the root logger with two filters and a formatter. `EventFilter` turns an event into its name plus fields on the log record. `ContextFilter` adds the fields of bound contexts (step 7). `JsonFormatter` writes each record as one JSON line, which log platforms and `storylog report` read. Records that are not events, such as those from third-party libraries, pass through both filters unchanged and are written too.

To read the log yourself, ask for text: `basic_config(format="text")`, or `STORYLOG_FORMAT=text` in the environment, so the same code writes JSON in production and text on your machine. `TextFormatter` writes the fields as `key=value` pairs, and `storylog report` reads those lines as well as JSON. `basic_config` also takes a `level`, a `stream` or `filename`, and the sampling settings of the sampling recipe.

An application that builds its own handlers puts the filters and a formatter on them:

```python
# myapp/logging_setup.py
import logging
import logging.config
from typing import TextIO

from storylog import CaseSampler, ContextFilter, EventFilter, JsonFormatter


def configure_logging(stream: TextIO, *, sampler: CaseSampler | None = None) -> logging.Handler:
    """What basic_config does, for an application that builds its own handlers."""
    handler = logging.StreamHandler(stream)
    handler.addFilter(EventFilter(sampler=sampler))  # events become name + fields
    handler.addFilter(ContextFilter())  # bound contexts become fields too
    handler.setFormatter(JsonFormatter())  # or TextFormatter(), or your own
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    return handler
```

If it configures logging with `dictConfig`, the same pieces go there:

```python
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,  # the default, True, silences loggers made at import
    "filters": {
        "events": {"()": "storylog.EventFilter"},
        "context": {"()": "storylog.ContextFilter"},
    },
    "formatters": {
        "json": {"()": "storylog.JsonFormatter"},  # or storylog.TextFormatter
    },
    "handlers": {
        "stdout": {
            "class": "logging.StreamHandler",
            "stream": "ext://sys.stdout",
            "filters": ["events", "context"],
            "formatter": "json",
        },
    },
    "root": {"level": "INFO", "handlers": ["stdout"]},
}


def configure_from_dict() -> None:
    logging.config.dictConfig(LOGGING)
```

On Python 3.11, `logging` ignores a record that a filter returns, which both filters need. Importing storylog there gives `logging` the behaviour of Python 3.12, for the whole application. Filters that return true or false work as before, and on newer versions storylog changes nothing.

## 5. The first test

The pytest plugin, installed with storylog, provides an `events` fixture that captures events as objects. Tests compare events, not strings.

```python
# tests/test_reset.py
NOW = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)  # tests pass the time in


def test_a_reset_is_requested(events: CapturedEvents) -> None:
    reset_id, _ = request_reset("u-42", channel="email", now=NOW)

    assert events.of(ResetRequested) == [
        ResetRequested(reset_id=reset_id, user_id="u-42", channel="email")
    ]
    assert events.names() == ["password_reset.requested", "password_reset.link_sent"]
```

The fixture also fails a test when an event is logged at a level other than its own.

## 6. What the log line looks like

`json_log` is a fixture of the usage suite: it configures logging as in step 4, writing to memory, and returns what was written.

```python
def test_the_log_line(json_log: JsonLog) -> None:
    reset_id, _ = request_reset("u-42", channel="email", now=NOW)

    first = json_log.records()[0]
    assert first["message"] == "password_reset.requested"
    assert first["level"] == "INFO"
    assert first["reset_id"] == reset_id
    assert first["user_id"] == "u-42"
    assert first["channel"] == "email"
```

The message is the event name; every field is a top-level key. That is what makes the log easy to filter, and easy to read back (step 11).

In text, the same record is one line that starts with the time, the level and the event name:

```python
def test_the_text_line(capsys: pytest.CaptureFixture[str]) -> None:
    basic_config(format="text")  # or STORYLOG_FORMAT=text in the environment
    reset_id, _ = request_reset("u-42", channel="email", now=NOW)

    first = capsys.readouterr().err.splitlines()[0]
    assert first.endswith(
        f" INFO    password_reset.requested reset_id={reset_id} user_id=u-42 channel=email"
    )
```

## 7. Context

Some values belong to every line logged while something is going on: the id of the request, the trace, the tenant. Declare them as a `LogContext` and bind it where the work starts.

```python
CorrelationId = Annotated[
    str, Dimension("correlation_id", object_type="request", high_cardinality=True)
]


class RequestContext(LogContext):
    correlation_id: CorrelationId


def handle_request(correlation_id: str, endpoint: Callable[[], object]) -> object:
    """What your web framework's middleware does around every request."""
    with bind_context(RequestContext(correlation_id=correlation_id)):
        return endpoint()
```

```python
def test_every_line_of_a_request_carries_its_id(json_log: JsonLog) -> None:
    handle_request("req-7", lambda: request_reset("u-42", channel="sms", now=NOW))

    records = json_log.records()
    assert [r["message"] for r in records] == [
        "password_reset.requested",
        "password_reset.link_sent",
    ]
    assert {r["correlation_id"] for r in records} == {"req-7"}
```

Bindings use `contextvars`, so they follow `async` tasks. Plain threads and other processes do not inherit them; the queue hand-off recipe shows how to carry them across.

## 8. The story as a flow

A flow declares what a correct story looks like for one kind of case. The case of the password reset flow is the reset id.

```python
# myapp/telemetry/flows.py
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

The rules are a subset of Declare, a rule language from process mining. A tuple means "any of these". A flow only sees the events its rules mention, so the trace of a case is the story told in the flow's vocabulary.

## 9. Journey tests

A journey test drives the code and asserts on the story it told.

```python
def test_a_wrong_token_then_the_right_one(events: CapturedEvents) -> None:
    reset_id, token = request_reset("u-42", channel="email", now=NOW)
    assert not complete_reset(reset_id, "guess", now=NOW + timedelta(minutes=1))
    assert complete_reset(reset_id, token, now=NOW + timedelta(minutes=2))

    events.assert_conforms(password_reset)
    assert events.trace(password_reset, reset_id) == [
        "password_reset.requested",
        "password_reset.link_sent",
        "password_reset.token_rejected",
        "password_reset.completed",
    ]


def test_a_link_used_too_late(events: CapturedEvents) -> None:
    reset_id, token = request_reset("u-42", channel="email", now=NOW)
    assert not complete_reset(reset_id, token, now=NOW + timedelta(hours=2))

    events.assert_conforms(password_reset)
    assert events.of(ResetExpired) == [ResetExpired(reset_id=reset_id, age_minutes=120)]
```

When a story breaks a rule, `assert_conforms` fails with the broken rules, the first violations and the variants it saw. The testing recipe shows that output.

## 10. The registry

The registry gathers the taxonomy and validates it: names, dimensions used consistently, flows that only mention known events and cases that every event can find.

```python
registry = EventRegistry(
    [ResetRequested, ResetLinkSent, ResetTokenRejected, ResetCompleted, ResetExpired],
    contexts=[RequestContext],
    flows=[password_reset],
)
```

In a project, `EventRegistry.from_package("myapp.telemetry")` collects everything defined under the package. Add one test that builds it, and one that runs the static checks over your code; both are in the testing recipe.

## 11. Reading the log back

The registry is also the schema for reading logs. The parser finds each event by its name, validates its fields and returns the same objects the code logged.

```python
def test_reading_the_log_back(json_log: JsonLog) -> None:
    reset_id, token = request_reset("u-42", channel="email", now=NOW)
    complete_reset(reset_id, token, now=NOW + timedelta(minutes=5))

    parser = EventParser(registry)
    logged = list(parser.iter_logged(json_log.lines()))

    assert [item.event for item in logged] == [
        ResetRequested(reset_id=reset_id, user_id="u-42", channel="email"),
        ResetLinkSent(reset_id=reset_id, channel="email"),
        ResetCompleted(reset_id=reset_id, user_id="u-42"),
    ]
    assert password_reset.check(logged).ok
```

Reading needs Pydantic: `pip install "storylog[pydantic]"`. From here, the same flows run against production logs, and the events export to process mining tools: see the process mining recipe.

## Where next

- The cookbook covers the situations that come up in most codebases: retries, timeouts, fallbacks, duplicates, queues, batches.
- Designing events collects the rules of thumb behind the choices above.
- `python -m storylog audit myapp` lists the logger calls in an existing codebase that still log plain strings: a starting point for its taxonomy.
