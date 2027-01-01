# Working on storylog

## Setup

The tools are declared in `mise.toml`: uv and just. With mise, `mise install` gets them at the right versions; without it, install them yourself. Python comes from uv, and every other tool is a dependency in `pyproject.toml`, so `uv.lock` holds its version for you, the git hooks and CI.

```sh
just install   # the environment, and git hooks: fast checks and the message on commit, types and tests on push
just           # lint, types, tests, docs snippets
```

## Commands

Every command is a just recipe. The git hooks and CI run the same recipes, so a green `just ci` locally means a green CI run.

| Recipe | What it does |
| --- | --- |
| `just install` | set up the environment and the git hooks |
| `just` / `just check` | ruff, ty, pytest, docs snippets |
| `just ci` | everything CI runs: also the docs build, the skills validator, the shipped hooks, the workflow linters, the package smoke test and the demo's checks |
| `just fix` | let ruff fix what it can |
| `just change added 12` | describe a change for the changelog |
| `just changes` | check those descriptions, and show what the changelog will say |
| `just check-commits` | check the messages of the commits that are not on main yet |
| `just test -k retries` | pytest, with any arguments |
| `just coverage` | pytest, and check how much of the code the tests cover |
| `just test-on 3.13` | pytest on one Python version |
| `just test-lowest` / `just test-highest` | pytest with the lowest or newest dependencies that `pyproject.toml` allows |
| `just test-upcoming` | pytest on the next Python version, which may fail |
| `just sync` | regenerate the skills' reference files after changing docs pages or usage tests |
| `just docs` / `just serve-docs` | build or serve the docs site |
| `just pm4py` | round-trip the exports through PM4Py (AGPL, so not a dependency) |
| `just shop` | run the shop example and report on its log |
| `just demo::run` | run docflow, the demo application, end to end and report on its logs |
| `just demo::check` | the demo's lint, types, taxonomy and tests, the end-to-end run included |

CI sets `UV_LOCKED`, so it fails when a `uv.lock` doesn't match its `pyproject.toml`. There are two: after you change the dependencies of storylog, run `uv lock` in the repository and in `demo`, because the demo depends on storylog.

When `just test-lowest` fails, raise the lower bound in `pyproject.toml` to the first version that works. When a new Python comes out, add it to the classifiers there, and `tests/test_in_sync.py` names the other places that have to follow.

## Commits and pull requests

Pull requests are squashed: each becomes one commit, with its title as the first line and its commits listed below. So titles and commits have the same format, `type: description`:

```text
feat: add the batch pattern
```

The first line has at most 72 characters. The description starts with a lowercase letter and has no period at the end. An exclamation mark before the colon, as in `feat!:`, means the change breaks something for users.

| Type | Use it when |
| --- | --- |
| `feat` | users can do something new |
| `fix` | something that was wrong for users now works |
| `perf` | it does the same, but faster or with less memory |
| `refactor` | the code changed, but what it does stayed the same |
| `docs` | only documentation changed |
| `test` | only tests changed |
| `build` | the package, its dependencies or the way it is built changed |
| `ci` | the workflows on GitHub changed |
| `chore` | nothing above fits |

A git hook checks each commit message, and the `formats` check on a pull request checks its title and all its commits. Dependabot's pull requests are left out.

### Describe the change for users

If people who use storylog will notice your change, describe it in the same pull request, with `just change added 12`. `formats` requires that for `feat`, `fix`, `perf` and everything with an exclamation mark. If you fix something that is not released yet, change the entry that describes it instead.

That makes a small file in `changes`, so two pull requests never change the same lines. [towncrier](https://towncrier.readthedocs.io) puts them together in `CHANGELOG.md` at a release. Each file is one sentence of at most 250 characters:

| Kind | Starts with | Example |
| --- | --- | --- |
| `added` | Add | Add `storylog.patterns.batch`, which logs batches and their items. |
| `changed` | any verb | Show durations in milliseconds. |
| `deprecated` | Deprecate | Deprecate `--fast`. Use `--level 1` instead. |
| `removed` | Remove | Remove support for Python 3.12. |
| `fixed` | Fix | Fix reading `storylog.toml` on Windows. |
| `security` | Fix | Fix writing files outside the output folder. |

## Branches

storylog releases features one at a time, while every feature in progress can be tried early. Two long-lived branches make that work:

- **`main`** is what gets released. Every commit on main is releasable, and releases are tags on main.
- **`nightly`** is main plus every feature still on trial. It is checked and built every night as a dev version, such as `0.2.0.dev202612200323`.

Each feature lives on its own **topic branch**, and the topic branch is what moves between the two. This is the "graduation" model of git's own development ([gitworkflows](https://git-scm.com/docs/gitworkflows)), with `nightly` in the role of git's `next`.

```text
          feat/sampling ──┬────────────────────────┐
                          │ try it                 │ graduate it
                          ▼                        ▼
nightly   ────●───────────●────────●───────────────●─────
              ▲                    ▲               ▲
              │ merge upwards      │               │
main      ────●────────────────────●───────────────●─────
```

1. **Start a topic from main:** `git switch -c feat/sampling main`.
2. **Try it on nightly:** open a pull request from the topic into `nightly`. Keep working on the topic branch and merge it into nightly again as it changes.
3. **Graduate it:** when the feature is ready, open a pull request from the same topic branch into `main`.
4. **Merge upwards:** every push to main is merged into nightly by the `merge main into nightly` workflow, so nightly never falls behind.

The rules that keep this cheap:

- **Never merge nightly into main.** That would release every feature on trial at once. Graduate topics, one at a time.
- **Never commit on nightly directly.** It only receives merges of topics and of main, so it can be rebuilt at any time.
- **Fork topics from main, not from nightly.** A topic forked from nightly drags the other trial features along when it graduates. If a feature needs another one still on trial, fork it from that topic and graduate them in order.
- **Fixes for released code go to main**, through a short topic branch. They reach nightly with the next merge upwards.
- **Rebuild nightly after a release if its history gets noisy:** `git switch -C nightly main`, merge the surviving topics again, and push with `--force-with-lease`. Say so in the release notes, since nightly users' history changes.

A feature is ready to graduate when it has its usage tests and docs page, its check codes or CLI options are documented, and the agent skills mention it where they should (`just sync` regenerates their references).

To try nightly in a project:

```sh
uv add "storylog @ git+https://github.com/OWNER/storylog@nightly"
```

The nightly workflow also keeps each night's wheel as a workflow artifact for two weeks, and can publish it to TestPyPI: set the repository variable `NIGHTLY_TESTPYPI` to `true` once TestPyPI trusts the workflow.

## Releasing

1. On a topic branch, set the version and merge it into main: `uv version 0.2.0`.
2. Tag the merge commit on main and push the tag: `git tag v0.2.0 && git push origin v0.2.0`.
3. The release workflow checks that the tag is on main and matches the version, runs `just ci`, publishes to PyPI and creates the GitHub release with generated notes.
4. Start the next version on main: `uv version 0.3.0.dev0`. Nightly builds are numbered from it.

## One-time repository setup

- **PyPI trusted publishing:** on PyPI, add a trusted publisher for this repository, workflow `release.yml`, environment `pypi`. No token is stored in GitHub. For nightly builds on TestPyPI, the same with `nightly.yml` and environment `testpypi`.
- **Environments:** create `pypi` (and `testpypi`) in the repository settings; require a reviewer on `pypi` if releases should need a second look.
- **Branch rules:** protect `main` (pull requests, and the checks `ci passed` and `formats` required). `ci passed` succeeds only when every other job in `ci.yml` did, so a new job there goes in its `needs`. Let GitHub Actions push to `nightly`, or the merge-upwards job cannot push; if a rule blocks it, add GitHub Actions as a bypass actor on that rule.
- **Two GitHub behaviours to know:** a push made with the workflow's own token does not trigger other workflows, so CI does not run on the merge-upwards commit itself; the nightly schedule checks it. And GitHub disables scheduled workflows in a public repository after 60 days without activity.
