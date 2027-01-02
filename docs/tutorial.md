# Tutorial: a password reset, told by its logs

This tutorial instruments a password reset from scratch. A user asks for a reset link, the link is sent, and the user either sets a new password in time or comes back too late. By the end, every log line is a typed event, the story of each reset is declared as a flow, and the tests check that story.

The code comes from `tests/usage/test_tutorial.py`, where it runs as a test module. In a project, the pieces go in separate modules; the comments say where. The code on this page uses these imports:

```python
--8<-- "tests/usage/test_tutorial.py:imports"
```

## 1. Dimensions

A dimension is a named, typed field that events share. Declaring it once is what keeps `user_id` from also appearing as `user`, `uid` and `userId` across a codebase.

```python
# myapp/telemetry/dimensions.py
--8<-- "tests/usage/test_tutorial.py:dimensions"
```

`object_type` marks the things a story can be about: a user, a password reset. They become cases for flows and objects in process mining exports. `high_cardinality` flags ids, so tooling knows not to use them as metric labels. The description is for the people who read the taxonomy.

## 2. Events

An event is a class with a name, a level, a granularity and fields. Every field is a dimension.

```python
# myapp/telemetry/events.py
--8<-- "tests/usage/test_tutorial.py:events"
```

The name is dotted and lowercase: a namespace, then what happened, in the past tense. It is the log message, so it never changes with the data. The level says how much an occurrence matters to whoever watches the system; the granularity says how zoomed in it is on the story. Both belong to the event: an event that would need two levels is two events. [Designing events](design.md) has the rules of thumb.

Events are frozen dataclasses. Constructing one with a missing or unknown field fails in the type checker, before the code runs.

## 3. Logging events

```python
# myapp/reset.py
--8<-- "tests/usage/test_tutorial.py:app"
```

`get_logger` returns a standard `logging.Logger`, typed so that its methods take events. There is no format string and no `extra=`: the event is the message.

## 4. Configuring logging

One call, where the application starts:

```python
# myapp/__main__.py
--8<-- "tests/usage/test_tutorial.py:basic-config"
```

`basic_config` adds a handler to the root logger with two filters and a formatter. `EventFilter` turns an event into its name plus fields on the log record. `ContextFilter` adds the fields of bound contexts (step 7). `JsonFormatter` writes each record as one JSON line, which log platforms and `storylog report` read. Records that are not events, such as those from third-party libraries, pass through both filters unchanged and are written too.

To read the log yourself, ask for text: `basic_config(format="text")`, or `STORYLOG_FORMAT=text` in the environment, so the same code writes JSON in production and text on your machine. `TextFormatter` writes the fields as `key=value` pairs, and `storylog report` reads those lines as well as JSON. `basic_config` also takes a `level`, a `stream` or `filename`, and the sampling settings of the [sampling recipe](cookbook/sampling.md).

An application that builds its own handlers puts the filters and a formatter on them:

```python
# myapp/logging_setup.py
--8<-- "tests/usage/logsetup.py:imports"


--8<-- "tests/usage/logsetup.py:own-handler"
```

If it configures logging with `dictConfig`, the same pieces go there:

```python
--8<-- "tests/usage/logsetup.py:dict-config"
```

On Python 3.11, `logging` ignores a record that a filter returns, which both filters need. Importing storylog there gives `logging` the behaviour of Python 3.12, for the whole application. Filters that return true or false work as before, and on newer versions storylog changes nothing.

## 5. The first test

The pytest plugin, installed with storylog, provides an `events` fixture that captures events as objects. Tests compare events, not strings.

```python
# tests/test_reset.py
--8<-- "tests/usage/test_tutorial.py:first-test"
```

The fixture also fails a test when an event is logged at a level other than its own.

## 6. What the log line looks like

`json_log` is a fixture of the usage suite: it configures logging as in step 4, writing to memory, and returns what was written.

```python
--8<-- "tests/usage/test_tutorial.py:log-line"
```

The message is the event name; every field is a top-level key. That is what makes the log easy to filter, and easy to read back (step 11).

In text, the same record is one line that starts with the time, the level and the event name:

```python
--8<-- "tests/usage/test_tutorial.py:text-line"
```

## 7. Context

Some values belong to every line logged while something is going on: the id of the request, the trace, the tenant. Declare them as a `LogContext` and bind it where the work starts.

```python
--8<-- "tests/usage/test_tutorial.py:context"
```

```python
--8<-- "tests/usage/test_tutorial.py:context-test"
```

Bindings use `contextvars`, so they follow `async` tasks. Plain threads and other processes do not inherit them; the [queue hand-off recipe](cookbook/queues.md) shows how to carry them across.

## 8. The story as a flow

A flow declares what a correct story looks like for one kind of case. The case of the password reset flow is the reset id.

```python
# myapp/telemetry/flows.py
--8<-- "tests/usage/test_tutorial.py:flow"
```

The rules are a subset of Declare, a rule language from process mining. A tuple means "any of these". A flow only sees the events its rules mention, so the trace of a case is the story told in the flow's vocabulary.

## 9. Journey tests

A journey test drives the code and asserts on the story it told.

```python
--8<-- "tests/usage/test_tutorial.py:journey-tests"
```

When a story breaks a rule, `assert_conforms` fails with the broken rules, the first violations and the variants it saw. The [testing recipe](cookbook/testing.md) shows that output.

## 10. The registry

The registry gathers the taxonomy and validates it: names, dimensions used consistently, flows that only mention known events and cases that every event can find.

```python
--8<-- "tests/usage/test_tutorial.py:registry"
```

In a project, `EventRegistry.from_package("myapp.telemetry")` collects everything defined under the package. Add one test that builds it, and one that runs the static checks over your code; both are in the [testing recipe](cookbook/testing.md).

## 11. Reading the log back

The registry is also the schema for reading logs. The parser finds each event by its name, validates its fields and returns the same objects the code logged.

```python
--8<-- "tests/usage/test_tutorial.py:read-back"
```

Reading needs Pydantic: `pip install "storylog[pydantic]"`. From here, the same flows run against production logs, and the events export to process mining tools: see the [process mining recipe](cookbook/process-mining.md).

## Where next

- The [cookbook](cookbook/index.md) covers the situations that come up in most codebases: retries, timeouts, fallbacks, duplicates, queues, batches.
- [Designing events](design.md) collects the rules of thumb behind the choices above.
- `python -m storylog audit myapp` lists the logger calls in an existing codebase that still log plain strings: a starting point for its taxonomy.
