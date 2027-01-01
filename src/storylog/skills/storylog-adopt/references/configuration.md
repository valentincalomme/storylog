<!-- Generated from docs/configuration.md by scripts/snippets.py. Do not edit: change the page or the usage tests, then run `python scripts/snippets.py sync`. -->

# Configuration

storylog needs no settings: every tool has a default, and the library itself is configured in code. A settings file saves you from repeating flags. It tells the command line, the git hooks and your tests where your code and your taxonomy are, how strict to be, how your logs are written and where your coding agent reads its skills.

## Where settings live

Put them under `[tool.storylog]` in `pyproject.toml`, or in a `storylog.toml` file with the same keys and no `tool.storylog` prefix. storylog looks in the working folder, then in its parents, and the nearest file wins:

- In one folder, `storylog.toml` comes before `pyproject.toml`.
- A `pyproject.toml` without `[tool.storylog]` does not count, so the members of a workspace share the settings of its root unless they have their own.
- `storylog --config PATH` reads the given file instead. A file named `pyproject.toml` is read from its `[tool.storylog]` table, any other file like `storylog.toml`.

Paths in the file, `pythonpath` and the skills folder, are relative to the file, not to the folder you run storylog from.

## A project's settings

The shop example keeps its settings in `pyproject.toml`:

```toml
# The parts of a project's pyproject.toml that storylog reads.
[project]
name = "shop"
version = "1.0.0"
requires-python = ">=3.12"
dependencies = ["storylog", "stamina"]

[tool.storylog]
package = "shop" # the code to check
taxonomy = "shop.telemetry" # where the events, contexts and flows live
# pythonpath = ["src"]        # folders to import from, if the project is not installed

[tool.storylog.unlogged]
# Events with no call site in the package, and why.
"payment.authorization.attempt_failed" = "logged by the stamina retry hook"
"payment.refunded" = "logged by the refund worker, not part of this example"

[tool.storylog.check]
strict = true # warnings fail the hook and the CI job too

[tool.storylog.report]
granularity = "step" # production keeps details for a sample of orders

[tool.storylog.skills]
dest = ".claude/skills" # this team's agent is Claude Code
```

`storylog check` now needs no arguments and fails on warnings, `storylog report` checks flows at step granularity, and `storylog skills install` and `storylog skills check` use `.claude/skills`. The pre-commit hooks and the GitHub Action read the same file, so they need no arguments either.

## What is in effect

`storylog config` prints the settings in effect, with the file they come from and the defaults for everything the file leaves out. In the example project:

```toml
# Settings from pyproject.toml [tool.storylog], with defaults for the rest.

package = "shop"
taxonomy = "shop.telemetry"
pythonpath = []

[unlogged]
"payment.authorization.attempt_failed" = "logged by the stamina retry hook"
"payment.refunded" = "logged by the refund worker, not part of this example"

[check]
name-pattern = '[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)+'
logger-pattern = '(?i)(?:\w*_)?(?:log|logger)|logging'
strict = true
ignore = []

[report]
granularity = "step"
top = 5
strict = false

[logs]
message-key = "message"
time-key = "time"
format = "auto"

[export]
# case = "order_id"  # not set

[catalog]
# output = "docs/events.md"  # not set

[skills]
dest = ".claude/skills"
```

The output is a valid `storylog.toml`, so it is also a way to move settings from `pyproject.toml` into their own file.

## Every setting

`storylog config --defaults` prints every setting with its default and what it does:

```toml
# storylog.toml: every setting, with its default. Each is optional.
# In pyproject.toml, put the same keys under [tool.storylog] and
# the tables under [tool.storylog.check], [tool.storylog.report] and so on.

# The package whose logger calls the checks scan, such as myapp.
# package = "myapp"

# The package or module that defines the events, contexts and flows.
# taxonomy = "myapp.telemetry"

# Folders to import from, relative to this file, if the project is not installed.
pythonpath = []

[unlogged]
# Events with no call site in the package, each with the reason.
# "payment.refunded" = "logged by the refund worker"

[check]
# The regular expression every event name must match.
name-pattern = '[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)+'

# The regular expression for names that hold loggers.
logger-pattern = '(?i)(?:\w*_)?(?:log|logger)|logging'

# Fail on warnings too, not only on errors.
strict = false

# Check codes to leave out, such as ["EL203"].
ignore = []

[report]
# The finest tier to check: detail, step or milestone. Use step when details are sampled.
granularity = "detail"

# How many variants and violations to show per flow.
top = 5

# Exit with 1 when a flow rule is broken.
strict = false

[logs]
# The JSON key that holds the event name. structlog's JSON uses event.
message-key = "message"

# The JSON key of the timestamp. structlog's TimeStamper uses timestamp.
time-key = "time"

# json, text (storylog's TextFormatter), or auto to tell them apart per line.
format = "auto"

[export]
# The case dimension for XES and CSV exports, such as order_id.
# case = "order_id"

[catalog]
# Where storylog catalog writes the event catalog, relative to this file.
# output = "docs/events.md"

[skills]
# Where the agent skills are installed, relative to this file. Claude Code reads .claude/skills.
dest = ".agents/skills"
```

Options on the command line win over the file: `--strict` and `--no-strict`, `--granularity`, `--top`, `--message-key`, `--time-key`, `--log-format`, `--case` and `--dest` replace the setting, and `--unlogged` and `--ignore` add to the lists in the file. Unknown keys and values of the wrong type stop storylog with a message that names the file and the key, so a typo never passes silently.

## Logs written by another formatter

`storylog report` and `storylog export` read the lines of both formatters storylog ships: `JsonFormatter` and `TextFormatter`. With `format = "auto"`, the default, they tell the two apart line by line; `"json"` or `"text"` accept only one, and count the other's lines as mismatches. In JSON, they look for the event name under `message` and the time under `time`, as `JsonFormatter` writes them. Other formatters use other keys. For structlog's JSON renderer:

```toml
# storylog.toml for an app that logs JSON with structlog.
taxonomy = "shop.telemetry"

[logs]
message-key = "event" # structlog's JSONRenderer writes the message as "event"
time-key = "timestamp" # and TimeStamper(fmt="iso") the time as "timestamp"
```

```console
$ storylog --config structlog.toml report app.log
```

As `storylog.toml` in the project folder, the same settings need no `--config`.

## Event defaults live in the taxonomy

The settings file configures the tools, never the events. An event's name, level, granularity and fields are code, because the same class must mean the same thing everywhere it is imported: in the service that logs it, in the tests, in the report that reads the logs months later. A setting found by walking up from the working folder could make `import.row_parsed` a detail in one place and a step in another.

To give a group of events their own defaults, declare them on an abstract base event. Every event that derives from it inherits them, and can still override them. The code on this page uses these imports:

```python
import logging
import logging.config
import tomllib
from typing import Annotated

from storylog import Dimension, Event, Granularity
```

```python
ImportId = Annotated[str, Dimension("import_id", object_type="import", high_cardinality=True)]
RowNumber = Annotated[int, Dimension("row_number")]
RowCount = Annotated[int, Dimension("row_count")]


class ImportEvent(Event, abstract=True, level=logging.DEBUG, granularity=Granularity.DETAIL):
    """The import job logs mostly details: they are its defaults."""

    import_id: ImportId


class RowParsed(ImportEvent, name="import.row_parsed"):
    row_number: RowNumber


class ImportFinished(
    ImportEvent, name="import.finished", level=logging.INFO, granularity=Granularity.MILESTONE
):
    row_count: RowCount
```

## Logging settings in a file

What reaches a log at run time, such as which handlers, which levels and how much to sample, belongs to the logging configuration, not to this file. With `basic_config`, it is a few arguments, and the `STORYLOG_FORMAT` environment variable picks JSON or text without a code change. Many applications load their logging configuration from a file per environment instead. `EventFilter` takes the sampler as plain values for that: `sample_by` names the case dimension, and `rates` maps tiers to the share of cases that keep them.

```toml
# logging.toml: the logging configuration of one environment, for dictConfig.
version = 1
disable_existing_loggers = false

[filters.events]
"()" = "storylog.EventFilter"
sample_by = "sync_id" # a dimension name: the case to sample by
rates = { step = 0.5, detail = 0.1 } # milestones are always kept

[filters.context]
"()" = "storylog.ContextFilter"

[formatters.json]
"()" = "storylog.JsonFormatter" # or storylog.TextFormatter, or your own

[handlers.stdout]
class = "logging.StreamHandler"
stream = "ext://sys.stdout"
filters = ["events", "context"]
formatter = "json"

[root]
level = "INFO"
handlers = ["stdout"]
```

```python
def configure_logging_from(path: Path) -> None:
    """Configure logging from a TOML file, such as logging.toml for this environment."""
    with path.open("rb") as file:
        logging.config.dictConfig(tomllib.load(file))
```

A `logging.dev.toml` without `sample_by` and `rates` keeps everything; production loads the sampled file. The sampling recipe explains the rates, and the same configuration works as YAML or JSON with `dictConfig`.

## In tests

`check_project()` runs the static checks with the project's settings, as `storylog check` does. See Testing:

```python
def test_logging_follows_the_project_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(PROJECT)  # pytest usually runs from the project root already
    report = check_project()  # package, taxonomy, unlogged and [check] from the settings
    assert report.ok, report.format()
    assert not report.warnings, report.format()
```

## How this page is tested

`tests/usage/test_configuration.py` checks that the reference file is what `storylog config --defaults` prints and that reading it gives the defaults, that `storylog config` prints the settings shown above for the example project, reads a log with structlog's keys through `structlog.toml`, and configures sampling from `logging.toml`.
