# Testing

Typed events make logging testable like any other output: assert on objects, not on strings. This recipe collects the ways to do it, from one assertion to the static checks over a whole package. It uses the password reset from the [tutorial](../tutorial.md), and the shop example from the repository for the checks that need a package. The code uses these imports:

```python
--8<-- "tests/usage/test_recipe_testing.py:imports"
```

## One story among many

`events.trace(flow, case)` gives the names of one case's events, in order, in the flow's vocabulary. Other cases logged in the same test do not get in the way.

```python
--8<-- "tests/usage/test_recipe_testing.py:one-case"
```

## What a failure looks like

`assert_conforms` fails with a report: how many cases conform, which rules broke, the first violations and the variants seen. It also fails when no case of the flow was captured at all, because a check over nothing is almost always a broken test.

```python
--8<-- "tests/usage/test_recipe_testing.py:failure"
```

## Levels

The `events` fixture fails a test at teardown when an event was logged at a level other than its own. Mark a test that does so on purpose:

```python
--8<-- "tests/usage/test_recipe_testing.py:levels"
```

## Without pytest

`capture_events` is a context manager and works with any test framework.

```python
--8<-- "tests/usage/test_recipe_testing.py:unittest"
```

## Static checks

Two tests guard the whole taxonomy and every logger call in a package. The first builds the registry, which validates the taxonomy. The second scans the source code without running it: string messages, events logged at the wrong level, events defined outside the taxonomy, and events that are never logged. `unlogged` lists the events that legitimately have no call site, with the reason.

```python
--8<-- "tests/usage/test_recipe_testing.py:static"
```

When the project keeps its [settings](../configuration.md) in `pyproject.toml` or `storylog.toml`, `check_project()` runs the check with them, so the test, the git hook and the CI job cannot drift apart:

```python
--8<-- "tests/usage/test_recipe_testing.py:static-project"
```

The same check runs from the command line as `storylog check`, which suits CI and coding agents. It reads the package, the taxonomy and `unlogged` from the settings, here `[tool.storylog]` in `pyproject.toml`:

```python
--8<-- "tests/usage/test_recipe_testing.py:static-cli"
```

The codes are listed in [Check codes](../check-codes.md), and [Pre-commit and CI](../ci.md) runs the same check in git hooks and GitHub Actions. For a codebase that does not use storylog yet, `python -m storylog audit myapp` lists every logger call that logs a plain string, as a to-do list for its taxonomy.

![storylog audit lists five plain strings in two files of a shop, each with its level](https://valentincalomme.github.io/storylog/assets/recordings/audit.gif)
