---
name: storylog-design
description: Design and extend an storylog taxonomy of typed log events. Names events, chooses levels and granularity, defines dimensions and contexts, writes flows with rules such as init, precedence, response and exactly_one, and applies tested logging patterns for retries, timeouts, fallbacks, duplicate deliveries, queue hand-offs, batches, timed steps and HTTP rejections. Use when adding or changing events or flows in a project that uses storylog, or when deciding how to log a situation well.
compatibility: Python 3.11 or later with storylog installed.
---

# Designing events and flows with storylog

Logs should tell the story of each request, order or job, in order, like the pseudocode of what happened. In storylog that story is made of typed events declared in a taxonomy package (usually `<package>/telemetry/`), and its rules are declared as flows. This skill is about choosing those events and rules well.

## Before you change anything

1. Find the taxonomy package: `grep -rn "class .*(Event" --include=*.py` or look for `telemetry/`.
2. Read the existing dimensions and events. Reuse a dimension whenever the value means the same thing; add one only when nothing fits.
3. Read [references/design.md](references/design.md) once per task: naming, levels, granularity, dimensions, contexts, flows, changing the taxonomy.

## Pick the pattern

Most situations are one of these. Read the matching reference and follow it: each has the events, levels, granularity, dimensions, flow rules, code and tests, all taken from storylog's test suite, with imports.

| The code... | Reference |
| --- | --- |
| retries an operation, with stamina or a loop | [references/retries.md](references/retries.md) |
| has a deadline, or attempts that can time out | [references/timeouts.md](references/timeouts.md) |
| answers from a cache or default when the primary fails | [references/fallbacks.md](references/fallbacks.md) |
| may receive the same message or webhook twice | [references/duplicates.md](references/duplicates.md) |
| hands work to a queue, thread or other process | [references/queues.md](references/queues.md) |
| serves HTTP requests (FastAPI, Starlette or any ASGI app), or calls the project's other services | [references/web-apps.md](references/web-apps.md) |
| runs async code, uses thread pools, or logs through a QueueHandler | [references/async.md](references/async.md) |
| processes a batch of items | [references/batches.md](references/batches.md) |
| runs a step whose duration or completion matters | [references/timed-steps.md](references/timed-steps.md) |
| handles requests that can be rejected (4xx) or fail (5xx) | [references/rejections.md](references/rejections.md) |

Patterns combine: a queue consumer that retries and deduplicates uses three references.

## Designing a new event

Answer these in order; write the answers into the class.

1. **What happened, in the past tense?** That is the last part of the name: `payment.authorization.exhausted`. One outcome per event.
2. **How much does one occurrence matter to someone watching?** That is the level, declared on the class. If it depends on the data, it is two events.
3. **How zoomed in is it?** Milestone (start and outcome of a case), step (a unit of work, the default) or detail (inside a step). Outcomes are milestones.
4. **What is it about?** Its object dimensions (`order_id`, `job_id`), as fields or through a bound context.
5. **What else does a reader need to act on it?** Low-cardinality fields such as `error_type`, `reject_reason` and counts; durations with their unit in the name. No free text and no personal data.

## Designing a flow

1. **Choose the case**: the object one story is about. It must be a dimension that every event of the flow has, as a field or through a bound context.
2. **Start with outcomes**: `exactly_one(Success, Refusal, Failure)`.
3. **Add order where it matters**: `init(Start)`; `precedence(A, B)` for "no B without an earlier A"; `response(A, B)` for "every A is followed by a B"; `succession(A, B)` for both; `at_most(A, n)`; `not_coexistence(A, B)`. A tuple of event types means "any of these". Pattern helpers such as `retry_rules(...)` return several rules.
4. **Remember that a flow only sees the events its rules mention.** If a test's expected trace is missing an event, either the trace is right or the flow needs a rule that mentions it.
5. **Add a journey test** per path through the flow: drive the code, then `events.assert_conforms(flow)` and, where the order matters, `events.trace(flow, case_id)`. Add a test that the flow catches a likely bug, as in references/duplicates.md.

Testing techniques are in [references/testing.md](references/testing.md).

## Verify

- Run the tests, including the registry test (building the registry validates the taxonomy and flows).
- Run `python -m storylog check <package> --taxonomy <package>.telemetry`. Errors must be fixed; an EL301 warning (event never logged) means a missing call site or a missing `unlogged` entry with its reason.

## Rules

- Do not rename or retype an event or field that is already logged in production. Add a new one; see "Changing the taxonomy" in references/design.md.
- Never log the final failure of a retried operation as a failed attempt; it is the exhaustion event.
- Never put exception messages, tokens, emails or request bodies in dimensions.
- Keep levels honest: expected failures that recover are INFO, handled degradation is WARNING, ERROR is for what someone should look at.
