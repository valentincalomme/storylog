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
--8<-- "tests/usage/ci_example/pyproject.toml"
```

`storylog check` now needs no arguments and fails on warnings, `storylog report` checks flows at step granularity, and `storylog skills install` and `storylog skills check` use `.claude/skills`. The [pre-commit hooks and the GitHub Action](ci.md) read the same file, so they need no arguments either.

## What is in effect

`storylog config` prints the settings in effect, with the file they come from and the defaults for everything the file leaves out. In the example project:

```toml
--8<-- "tests/usage/configuration/effective.toml"
```

The output is a valid `storylog.toml`, so it is also a way to move settings from `pyproject.toml` into their own file.

## Every setting

`storylog config --defaults` prints every setting with its default and what it does:

```toml
--8<-- "tests/usage/configuration/storylog.toml"
```

Options on the command line win over the file: `--strict` and `--no-strict`, `--granularity`, `--top`, `--message-key`, `--time-key`, `--log-format`, `--case` and `--dest` replace the setting, and `--unlogged` and `--ignore` add to the lists in the file. Unknown keys and values of the wrong type stop storylog with a message that names the file and the key, so a typo never passes silently.

![storylog config names the file and the unknown key. After the fix, it prints the settings in effect](https://valentincalomme.github.io/storylog/assets/recordings/config.gif)

## Logs written by another formatter

`storylog report` and `storylog export` read the lines of both formatters storylog ships: `JsonFormatter` and `TextFormatter`. With `format = "auto"`, the default, they tell the two apart line by line; `"json"` or `"text"` accept only one, and count the other's lines as mismatches. In JSON, they look for the event name under `message` and the time under `time`, as `JsonFormatter` writes them. Other formatters use other keys. For structlog's JSON renderer:

```toml
--8<-- "tests/usage/configuration/structlog.toml"
```

```console
$ storylog --config structlog.toml report app.log
```

As `storylog.toml` in the project folder, the same settings need no `--config`.

## Event defaults live in the taxonomy

The settings file configures the tools, never the events. An event's name, level, granularity and fields are code, because the same class must mean the same thing everywhere it is imported: in the service that logs it, in the tests, in the report that reads the logs months later. A setting found by walking up from the working folder could make `import.row_parsed` a detail in one place and a step in another.

To give a group of events their own defaults, declare them on an abstract base event. Every event that derives from it inherits them, and can still override them. The code on this page uses these imports:

```python
--8<-- "tests/usage/test_configuration.py:imports"
```

```python
--8<-- "tests/usage/test_configuration.py:taxonomy-defaults"
```

## Logging settings in a file

What reaches a log at run time, such as which handlers, which levels and how much to sample, belongs to the logging configuration, not to this file. With `basic_config`, it is a few arguments, and the `STORYLOG_FORMAT` environment variable picks JSON or text without a code change. Many applications load their logging configuration from a file per environment instead. `EventFilter` takes the sampler as plain values for that: `sample_by` names the case dimension, and `rates` maps tiers to the share of cases that keep them.

```toml
--8<-- "tests/usage/configuration/logging.toml"
```

```python
--8<-- "tests/usage/test_configuration.py:logging-file"
```

A `logging.dev.toml` without `sample_by` and `rates` keeps everything; production loads the sampled file. The [sampling recipe](cookbook/sampling.md) explains the rates, and the same configuration works as YAML or JSON with `dictConfig`.

## In tests

`check_project()` runs the static checks with the project's settings, as `storylog check` does. See [Testing](cookbook/testing.md):

```python
--8<-- "tests/usage/test_recipe_testing.py:static-project"
```

## How this page is tested

`tests/usage/test_configuration.py` checks that the reference file is what `storylog config --defaults` prints and that reading it gives the defaults, that `storylog config` prints the settings shown above for the example project, reads a log with structlog's keys through `structlog.toml`, and configures sampling from `logging.toml`.
