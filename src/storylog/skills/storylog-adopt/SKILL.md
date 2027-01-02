---
name: storylog-adopt
description: Introduce the storylog library into a Python codebase. Audits the existing logging calls, designs a first taxonomy of typed events and dimensions, configures logging with basic_config or EventFilter and ContextFilter, converts logger calls to typed events area by area, and adds the registry and static-check tests. Use when a user wants to adopt storylog, replace string log messages with typed events, or standardise their Python logging with storylog.
compatibility: Python 3.11 or later with storylog installed. Reading logs back needs the storylog[pydantic] extra.
---

# Adopting storylog

storylog turns log lines into typed events: small frozen dataclasses with a fixed dotted name, a level, a granularity and fields drawn from shared dimensions. They are logged with the standard `logging` module, so adopting it is a refactoring of call sites plus a taxonomy package, not a new logging stack.

Work in small, reviewable steps: one area of the codebase at a time, tests green after each.

## References

Read these when the step calls for them, not all up front:

- [references/quickstart.md](references/quickstart.md): the least a project needs: an event, a logger call, `basic_config()`, a test and the check.
- [references/tutorial.md](references/tutorial.md): the complete walkthrough with working code: dimensions, events, logging setup (including `dictConfig`), contexts, tests, flows, registry, reading logs back. Copy patterns from here; every snippet runs in storylog's test suite, with its imports.
- [references/design.md](references/design.md): naming, levels, granularity, dimensions, contexts, flows. Read before designing the taxonomy.
- [references/testing.md](references/testing.md): the `events` fixture, journey tests, and the static-check tests to add.
- [references/check-codes.md](references/check-codes.md): what each `EL` code means and how to fix it.
- [references/web-apps.md](references/web-apps.md): binding a request context in ASGI apps with `ContextMiddleware`, and carrying it to other services.
- [references/queues.md](references/queues.md): carrying contexts to consumers in message headers with `inject` and `extract`.
- [references/catalog.md](references/catalog.md): the generated event catalog and its hook.
- [references/configuration.md](references/configuration.md): every setting of `[tool.storylog]` or `storylog.toml`, defaults for groups of events, and logging (with sampling) configured from a file.
- [references/ci.md](references/ci.md): `[tool.storylog]` in pyproject.toml, the pre-commit hooks and the GitHub Action.

## Workflow

1. **Audit.** Run `storylog audit <package>` (or `python -m storylog audit <package>`). It lists every logger call that logs a plain string, with its level and message source, and a summary. Read the calls and group them by what happened, not by their wording; several messages often describe one event.

2. **Agree on the scope with the user.** Propose one area to convert first, such as one request path, one job or one integration, and the events it needs. Converting everything at once makes a diff nobody can review.

3. **Create the taxonomy package**, usually `<package>/telemetry/`:
    - `dimensions.py`: one `Annotated[T, Dimension(...)]` per field. Search it before adding one; reuse beats a near-duplicate.
    - `context.py`: `LogContext` classes for values bound per unit of work (request id, job id, tenant).
    - `events.py` or an `events/` package split by domain: one `Event` subclass per thing that happens.
    - `flows.py`: later, once events exist.
   Follow references/design.md. Names are dotted, lowercase and past tense; one outcome per event; the level and granularity are declared on the class.

4. **Configure logging.** An application with no logging setup of its own calls `basic_config()` once at startup: JSON lines on standard error, or text with `STORYLOG_FORMAT=text` (references/quickstart.md). Otherwise add `EventFilter()` and `ContextFilter()` to the handlers the application already uses, in code or in its `dictConfig` (references/tutorial.md, step 4). Keep the existing destinations and formatter if it already writes extra record attributes, such as a JSON formatter; else use `storylog.JsonFormatter` or `storylog.TextFormatter`. With a `QueueHandler`, filters and formatter go on the `QueueHandler`, not on the listener's handler. With `dictConfig`, set `"disable_existing_loggers": False`. Bind contexts where work starts: in ASGI apps with `ContextMiddleware` (references/web-apps.md), in job runners, and in message consumers with `extract` on the producer's `inject` (references/queues.md).

5. **Convert call sites in the chosen area.** For each call:
    - `logger.info("order %s placed for %s", order_id, customer)` becomes `logger.info(OrderPlaced(order_id=order_id, customer_id=customer.id))`.
    - Use `get_logger(__name__)` from storylog for typed loggers; it returns a standard `logging.Logger`.
    - Use the logger method that matches the event's declared level. `logger.exception(Event(...))` is fine for ERROR events and keeps the traceback.
    - Values that belong to the whole request or job move into a bound context, not into every event.
    - Calls in third-party code stay as they are; their records pass through the filters unchanged.

6. **Configure the checks** in `pyproject.toml`, so `storylog check` needs no arguments (references/configuration.md):

    ```toml
    [tool.storylog]
    package = "<package>"
    taxonomy = "<package>.telemetry"
    ```

    Events that legitimately have no call site, such as those logged by a retry hook, go in `[tool.storylog.unlogged]` with the reason. Add other settings only when the project needs them: `[tool.storylog.skills] dest = ".claude/skills"` for Claude Code, `[tool.storylog.logs]` keys when the JSON formatter does not write `message` and `time`. If the project already has a `storylog.toml`, use it instead. Run `storylog config` to confirm what is in effect. Never put event levels or granularity in a settings file: shared defaults for a group of events go on an abstract base event.

7. **Add tests** (references/testing.md):
    - one test that builds `EventRegistry.from_package("<package>.telemetry")`;
    - one test that runs `check_project()`, which reads the settings from step 6, and asserts `report.ok`;
    - for each converted area, tests that use the `events` fixture and compare events, not strings.

8. **Check and iterate.** Run `storylog check` and the tests. Fix errors using references/check-codes.md. EL201 (plain string) findings outside the converted area are expected until those areas are converted; tell the user how many remain.

9. **Then flows.** Once an area's events exist, declare its story as a flow and add a journey test with `events.assert_conforms(flow)` (references/tutorial.md, steps 8 and 9). For retries, timeouts, fallbacks and similar situations, use the storylog-design skill.

10. **Offer the hooks and CI**, and add them if the user agrees (references/ci.md): the `storylog-check` pre-commit hook, and the GitHub Action or an `storylog check --format github` step. If the project has docs, offer a committed event catalog with `[catalog] output` and the `storylog-catalog` hook (references/catalog.md), so taxonomy changes show up in review. Follow the project's conventions: if it runs its tools through a task runner such as just, make or nox, call `storylog check` through it, and prefer a local hook when the project avoids third-party hook repositories.

## Rules

- **Do not break what operators rely on.** Log field names, messages and levels may feed dashboards, alerts and saved queries. List the ones a change would rename or remove and ask the user before changing them; a dimension `alias` can keep an existing key.
- **No secrets or personal data in dimensions:** no tokens, passwords, emails, names, request bodies or exception messages. Log ids and classes of error (`error_type_of(error)`).
- **Never invent a second name for an existing concept.** Search the dimensions and events modules first.
- **Do not log the same event at two levels.** If the level depends on the data, declare two events.
- **Keep each step small** and the test suite green after it.

## Done when

- `storylog check` reports no errors for the package, and every EL301 warning is either fixed or listed in `unlogged` with a reason;
- `storylog audit` shows no plain-string calls in the converted areas;
- the registry test, the check test and the new event tests pass.
