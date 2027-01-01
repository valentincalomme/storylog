# Pre-commit and CI

The static checks catch most logging mistakes before they reach a log: a string message, an event logged at the wrong level, an event defined outside the taxonomy or never logged at all. storylog runs them in three places: in a test, in a git hook, and in a CI job. All three read the same configuration.

## Configure once

Tell storylog where your code and your taxonomy are, in `pyproject.toml`:

```toml
--8<-- "tests/usage/ci_example/pyproject.toml"
```

With that, `storylog check` needs no arguments, and with `strict = true` it fails on warnings too, in every place it runs. `storylog` is the command installed with the package; `python -m storylog` is the same thing. Arguments still win over the settings, and `--unlogged NAME=REASON` adds to the configured list. [Configuration](configuration.md) lists every setting, and `storylog config` shows the ones in effect.

## Pre-commit hooks

The storylog repository is a hook repository for [pre-commit](https://pre-commit.com) and [prek](https://prek.j178.dev). It defines two hooks:

```yaml
--8<-- ".pre-commit-hooks.yaml"
```

Add them to your `.pre-commit-config.yaml`, where `OWNER` is the GitHub account storylog is published under:

```yaml
--8<-- "tests/usage/ci_example/pre-commit-config.yaml"
```

Both hooks run the `storylog` command of your project's environment, not a copy installed by the hook tool, so they always check with the storylog version your project locks. The `rev` only selects the hook definitions. That also means local hooks do exactly the same, with nothing to fetch or keep up to date:

```yaml
--8<-- "tests/usage/ci_example/pre-commit-local.yaml"
```

`storylog-check` runs when Python or TOML files change. `storylog-skills` matters if you installed storylog's agent skills, in the folder that `[tool.storylog.skills]` names: when a dependency update brings a new storylog, it replaces the installed skills with the new version's and stops the commit, the way a formatter does, so you can review and stage them. `storylog-catalog` does the same for a committed [event catalog](catalog.md), once `[tool.storylog.catalog]` names the file.

## GitHub Actions

The repository is also a GitHub Action. Install the project in the job, then run the action:

```yaml
--8<-- "tests/usage/ci_example/logging.yml"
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

![storylog report finds orders that were placed without an authorized payment, and exits with 1](https://valentincalomme.github.io/storylog/assets/recordings/report-strict.gif)

## How this page is tested

`tests/usage/test_ci.py` runs the shipped hooks' commands and the action's script in a scratch project, checks that the example configurations only use hooks and inputs that exist, and runs the static checks with the example `[tool.storylog]`, including a strict setting that turns a warning into a failed job.
