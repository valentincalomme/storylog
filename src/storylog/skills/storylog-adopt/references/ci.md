<!-- Generated from docs/ci.md by scripts/snippets.py. Do not edit: change the page or the usage tests, then run `python scripts/snippets.py sync`. -->

# Pre-commit and CI

The static checks catch most logging mistakes before they reach a log: a string message, an event logged at the wrong level, an event defined outside the taxonomy or never logged at all. storylog runs them in three places: in a test, in a git hook, and in a CI job. All three read the same configuration.

## Configure once

Tell storylog where your code and your taxonomy are, in `pyproject.toml`:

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

With that, `storylog check` needs no arguments, and with `strict = true` it fails on warnings too, in every place it runs. `storylog` is the command installed with the package; `python -m storylog` is the same thing. Arguments still win over the settings, and `--unlogged NAME=REASON` adds to the configured list. Configuration lists every setting, and `storylog config` shows the ones in effect.

## Pre-commit hooks

The storylog repository is a hook repository for [pre-commit](https://pre-commit.com) and [prek](https://prek.j178.dev). It defines two hooks:

```yaml
# Hooks for projects that use storylog. They work with pre-commit and prek.
#
# Both hooks run the `storylog` command of the project's own environment, so they
# always use the storylog version the project depends on: the `rev` you pin only
# selects these definitions. Activate the environment before committing, or override
# `entry` to go through your runner, such as `uv run storylog check`.
#
# `language: system` is the name both tools understand; pre-commit and prek also
# accept its newer alias, `unsupported`.

- id: storylog-check
  name: storylog check
  description: >-
    Static checks of the event taxonomy and of every logger call: string messages,
    wrong levels, unknown events, events never logged. Reads the settings from
    storylog.toml or [tool.storylog] in pyproject.toml; pass a package and
    --taxonomy in `args` otherwise.
  entry: storylog check
  language: system
  types_or: [python, toml]
  pass_filenames: false
  require_serial: true

- id: storylog-skills
  name: storylog agent skills are current
  description: >-
    Fails when the storylog agent skills installed in the project differ from the
    ones of the installed storylog, and replaces them, like a formatter. Runs when
    dependencies, the settings or the skills change. The folder is dest in the
    [skills] settings, else .agents/skills; `args: [--dest, .claude/skills]` also works.
  entry: storylog skills check --fix
  language: system
  files: (^|/)(pyproject\.toml|storylog\.toml|uv\.lock|poetry\.lock|pdm\.lock|requirements[^/]*\.txt)$|^\.(agents|claude)/skills/storylog-
  pass_filenames: false
  require_serial: true

- id: storylog-catalog
  name: storylog event catalog is current
  description: >-
    Fails when the event catalog that output in the [catalog] settings names is
    missing or out of date, and rewrites it, like a formatter. Runs when Python or
    TOML files change.
  entry: storylog catalog --check --fix
  language: system
  types_or: [python, toml]
  pass_filenames: false
  require_serial: true
```

Add them to your `.pre-commit-config.yaml`, where `OWNER` is the GitHub account storylog is published under:

```yaml
# .pre-commit-config.yaml, for pre-commit or prek.
repos:
  - repo: https://github.com/OWNER/storylog
    rev: v0.1.0
    hooks:
      - id: storylog-check
        entry: uv run storylog check # run in the project's environment
      - id: storylog-skills
        entry: uv run storylog skills check --fix # the folder comes from [tool.storylog.skills]
```

Both hooks run the `storylog` command of your project's environment, not a copy installed by the hook tool, so they always check with the storylog version your project locks. The `rev` only selects the hook definitions. That also means local hooks do exactly the same, with nothing to fetch or keep up to date:

```yaml
# The same hooks as local hooks: nothing to fetch, and nothing to pin.
repos:
  - repo: local
    hooks:
      - id: storylog-check
        name: storylog check
        entry: uv run storylog check
        language: system
        types_or: [python, toml]
        pass_filenames: false
      - id: storylog-skills
        name: storylog agent skills are current
        entry: uv run storylog skills check --fix
        language: system
        files: ^(pyproject\.toml|storylog\.toml|uv\.lock|\.claude/skills/storylog-.*)$
        pass_filenames: false
```

`storylog-check` runs when Python or TOML files change. `storylog-skills` matters if you installed storylog's agent skills, in the folder that `[tool.storylog.skills]` names: when a dependency update brings a new storylog, it replaces the installed skills with the new version's and stops the commit, the way a formatter does, so you can review and stage them. `storylog-catalog` does the same for a committed event catalog, once `[tool.storylog.catalog]` names the file.

## GitHub Actions

The repository is also a GitHub Action. Install the project in the job, then run the action:

```yaml
# .github/workflows/logging.yml
name: logging

on:
  pull_request:
  push:
    branches: [main]

permissions:
  contents: read

jobs:
  storylog:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false
      - uses: astral-sh/setup-uv@36300bab3f61b84e19f32b6bd26b7897f3c7e951 # v10.4.2
      - run: uv sync --locked
      - uses: OWNER/storylog@v0.1.0
        with:
          command: uv run storylog # strict = true in [tool.storylog.check]
```

| Input | Default | What it does |
| --- | --- | --- |
| `command` | `storylog` | How to run storylog in the job: `storylog`, `uv run storylog`, `poetry run storylog`, `python -m storylog` |
| `args` | none | Extra arguments for `storylog check`, such as `--no-strict` to only fail on errors in this job |
| `working-directory` | `.` | The folder that holds the project's `pyproject.toml` |

The action runs `storylog check --format github`, which prints each finding as a GitHub workflow command. GitHub shows them as annotations on the changed lines of the pull request:

```text
::error file=src/shop/checkout.py,line=42,title=EL201::logger receives a string message ('order placed'); log an event instead
```

Without the action, the same command in any step does the same. Pin the action to a release tag or, better, to that tag's commit, as the example does for the other actions.

## Checking logs, not just code

`storylog report app.log --strict` exits with 1 when a flow rule is broken. Run it in a job that replays a smoke test or reads a canary's logs, and a change that breaks the story of a request fails the build, even when every unit test passes.

Take the lines about authorized payments out of the shop's log, as if someone had removed that logger call, and every order that was placed breaks the rule that a payment comes first.

## How this page is tested

`tests/usage/test_ci.py` runs the shipped hooks' commands and the action's script in a scratch project, checks that the example configurations only use hooks and inputs that exist, and runs the static checks with the example `[tool.storylog]`, including a strict setting that turns a warning into a failed job.
