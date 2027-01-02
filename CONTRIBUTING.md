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
| `just` / `just check` | the linters, ty, pytest, docs snippets |
| `just ci` | everything CI runs: also the docs build, the skills validator, the shipped hooks, the workflow linters, the package smoke test and the demo's checks |
| `just fix` | let the linters fix what they can |
| `just change added 12` | describe a change for the changelog |
| `just changes` | check those descriptions, and show what the changelog will say |
| `just release 0.2.0` | set the version and date the changelog, see [Releasing](#releasing) |
| `just check-commits` | check the messages of the commits that are not on main yet |
| `just test -k retries` | pytest, with any arguments |
| `just coverage` | pytest, and check how much of the code the tests cover |
| `just test-on 3.13` | pytest on one Python version |
| `just test-lowest` / `just test-highest` | pytest with the lowest or newest dependencies that `pyproject.toml` allows |
| `just test-upcoming` | pytest on the next Python version, which may fail |
| `just sync` | regenerate the skills' reference files after changing docs pages or usage tests |
| `uv run python scripts/snippets.py expand cookbook/retries.md` | print a docs page with its code included |
| `just docs` / `just serve-docs` | build or serve the docs site |
| `just record` / `just record check` | record the terminal for the docs, see [Terminal recordings](#terminal-recordings) |
| `just package` | build the package as it is published, with a wheel that [slimify](https://github.com/valentincalomme/slimify) made smaller, and try it |
| `just pm4py` | round-trip the exports through PM4Py (AGPL, so not a dependency) |
| `just shop` | run the shop example and report on its log |
| `just demo::run` | run docflow, the demo application, end to end and report on its logs |
| `just demo::check` | the demo's lint, types, taxonomy and tests, the end-to-end run included |

CI sets `UV_LOCKED`, so it fails when a `uv.lock` doesn't match its `pyproject.toml`. There are two: after you change the dependencies of storylog, run `uv lock` in the repository and in `demo`, because the demo depends on storylog.

When `just test-lowest` fails, raise the lower bound in `pyproject.toml` to the first version that works. When a new Python comes out, add it to the classifiers there, and `tests/test_in_sync.py` names the other places that have to follow.

A pull request tests every Python version on Linux, and only the newest on macOS and Windows. The `full-tests` workflow runs all combinations each week and before a release.

## Terminal recordings

The docs show each command in a recording of a real terminal. [VHS](https://github.com/charmbracelet/vhs) makes it from a script in `docs/recordings`, such as `check.tape`. The GIFs are not in the repository: the `docs` workflow makes them each time it publishes the site. Pages show them from the published site, so a new one is a broken image until the pull request is merged.

`tests/test_recordings.py` runs the commands of each script without VHS, and fails when they no longer print what the script waits for. It also fails when a command has no recording, or when no page shows a recording.

To add one, copy a script, and show it in a page with `![what it shows](https://valentincalomme.github.io/storylog/assets/recordings/NAME.gif)`. The text between the brackets is for people who can't see it. A pull request that changes a script, or what the command line prints, gets a preview from the `record` workflow: open its run under "Checks", and download `recordings` under "Artifacts".

To try one yourself, run `just docs` and `just record NAME`, and open `site/assets/recordings/NAME.gif`. The first time, mise downloads VHS, ffmpeg and the font. On macOS and Windows, install [JetBrains Mono](https://www.jetbrains.com/lp/mono/) yourself, or the recording has another font.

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

`main` is the only long-lived branch, and every commit on it can be released. Start each branch from `main`, and merge it back with a pull request. Keep it short: a feature that isn't finished can be merged in parts, as long as `main` works after each one.

A feature is ready when it has its usage tests and docs page, its check codes or CLI options are documented, and the agent skills mention it where they should (`just sync` regenerates their references).

To try what is on `main` before it is released:

```sh
uv add "storylog @ git+https://github.com/valentincalomme/storylog"
```

## Releasing

**A release is a pull request that moves the changes into the changelog, and merging it publishes that version.** Merging any other pull request publishes nothing.

1. On a branch, run `just release 0.2.0`. It sets the version, and moves the files in `changes` into `CHANGELOG.md`. Read the changelog once more, and put the most important changes first.
2. Open a pull request called `chore: release 0.2.0`, with nothing else in it.
3. Merge it when CI is green. A version on PyPI can be hidden, but never replaced.

The `release` workflow does the rest. It runs CI and every test on every system and Python version, publishes to PyPI, and then makes the tag and the GitHub release. It publishes a version only if the changelog has a part about it and there is no tag for it yet, so a correction in an older part publishes nothing.

To let people try a version first, release `0.2.0rc0` in the same way. Installers ignore it, as long as there is a final version. It gets its own part in the changelog, and the release notes of `0.2.0` on GitHub repeat it. The first release should be such a trial, because it also shows whether publishing works.

If it fails before PyPI, the version number is still free. Merge a fix, open the [release workflow](https://github.com/valentincalomme/storylog/actions/workflows/release.yml), and press **Run workflow**. If it fails after PyPI, re-run only the failed job.

To see what a release would look like, commit your own work, run `just release 0.2.0`, `just package` and `just notes 0.2.0`, and then `git restore --staged --worktree .` to undo it.

## One-time repository setup

- **PyPI trusted publishing:** on PyPI, add a trusted publisher for this repository, workflow `release.yml`, environment `pypi`. No token is stored in GitHub.
- **Environments:** create `pypi` in the repository settings; require a reviewer on `pypi` if releases should need a second look.
- **Branch rules:** protect `main` (pull requests, and the checks `ci passed` and `formats` required). `ci passed` succeeds only when every other job in `ci.yml` did, so a new job there goes in its `needs`.
- **A GitHub behaviour to know:** GitHub disables scheduled workflows in a public repository after 60 days without activity.
