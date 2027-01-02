# Every command for working on storylog. You, the git hooks and CI run the same recipes.

# docflow, the demo application in demo/: `just demo::run`, `just demo::check`...
mod demo

# The oldest and newest supported version, and the next one, which may not work yet.
oldest := "3.11"
newest := "3.15"
upcoming := "3.16"

# Runs in an environment of its own, and leaves .venv and uv.lock as they are.
isolated := "uv run --isolated --no-default-groups --group test"

# Without --dir, towncrier looks for the changes in .config.
towncrier := "--config .config/towncrier.toml --dir ."

default: check

# Set up .venv and the git hooks.
install:
    uv sync
    uv run prek install --prepare-hooks

# The fast checks, also run by the git hooks.
check: lint typecheck test snippets

# Everything CI runs on every push.
ci: check changes coverage docs skills hooks workflows package demo::ci

lint:
    uv run ruff check .
    uv run ruff format --check .
    uv run rumdl check .
    uv run ryl check --config-file .config/ryl.toml .
    uv run ryl format --config-file .config/ryl.toml --check .
    uv run tombi lint --offline --error-on-warnings
    uv run tombi format --offline --check

# Fix what the linters can fix, and format the files.
fix:
    uv run ruff check --fix .
    uv run ruff format .
    uv run rumdl fmt .
    uv run ryl format --config-file .config/ryl.toml .
    uv run tombi format --offline

typecheck:
    @# The type hints of `logging` differ between the oldest version and the others.
    uv run ty check --error-on-warning --python-version {{ oldest }}
    uv run ty check --error-on-warning --python-version {{ newest }}

# Describe a change for the changelog, such as `just change added 12` for pull request 12.
change type pull="+":
    uv run towncrier create {{ towncrier }} {{ pull }}.{{ type }}.md

# Check the files in changes/, and show what the changelog will say about the next release.
changes:
    uv run prek run --all-files entry-name entry-text entry-added entry-deprecated entry-removed entry-fixed
    uv run towncrier build {{ towncrier }} --draft --version next

# Set the version and date the changelog, such as `just release 0.1.0`. Publishes nothing.
release version:
    uv version {{ version }}
    cd demo && uv lock
    uv run towncrier build {{ towncrier }} --yes --version {{ version }}

# Print what the changelog says about a version. A final one includes its trial versions.
notes version:
    @awk '/^## / { found = index($2 "rc", "{{ version }}rc") == 1; if (found && $2 != "{{ version }}") print; next } found { print; lines++ } END { exit !lines }' CHANGELOG.md

# A branch adds or changes an entry for the changelog, or is a release.
check-change base="origin/main":
    uv run towncrier check {{ towncrier }} --compare-with {{ quote(base) }}

# The title of a pull request, which has the same format as a commit message.
check-title title:
    uv run cz check --message={{ quote(title) }}

# The messages of the commits that are not on main yet.
check-commits base="origin/main":
    uv run cz check --rev-range {{ quote(base + "..HEAD") }}

# One commit message. The git hook calls this.
[private]
check-message file:
    @uv run cz check --commit-msg-file {{ quote(file) }}

test *args:
    uv run pytest {{ args }}

# Run the tests, and check how much of the code they cover. `coverage run` starts before
# pytest loads storylog's plugin, and pytest-cov would miss what that imports. Some code is only
# for the oldest Python, so the tests run on that and on the newest, and the results are combined.
coverage:
    uv run coverage erase --rcfile .config/coverage.toml
    {{ isolated }} --python {{ oldest }} coverage run --rcfile .config/coverage.toml -m pytest
    {{ isolated }} --python {{ newest }} coverage run --rcfile .config/coverage.toml -m pytest
    uv run coverage combine --quiet --rcfile .config/coverage.toml
    uv run coverage report --rcfile .config/coverage.toml

# The tests on one Python version, such as 3.13.
test-on python *args:
    {{ isolated }} --python {{ python }} pytest {{ args }}

# The tests with the lowest versions that pyproject.toml allows.
test-lowest *args:
    {{ isolated }} --python {{ oldest }} --resolution lowest-direct pytest {{ args }}

# The tests with the newest versions that exist, instead of those in uv.lock.
test-highest *args:
    {{ isolated }} --python {{ newest }} --upgrade pytest {{ args }}

# The tests on the next Python, where using something deprecated is an error.
test-upcoming *args:
    {{ isolated }} --python {{ upcoming }} --upgrade pytest -W error::DeprecationWarning -W error::PendingDeprecationWarning {{ args }}

# The docs pages and the skills' reference files are in step with the usage tests.
snippets:
    uv run python scripts/snippets.py check

# Regenerate the skills' reference files after changing docs pages or usage tests.
sync:
    uv run python scripts/snippets.py sync

docs: snippets
    uv run --group docs zensical build --clean
    @# The badge in the README reads site/badge.json, which is published with the site. It needs
    @# the wheel from before `just package` slims it, so this one doesn't go in dist.
    uv build --wheel --clear --out-dir built
    uv run --group release slimify badge built/*.whl --format json -o site/badge.json

# Record the terminal for the docs, all of it or one, such as `just record check`. Needs mise,
# which gets the rest. Run it after `just docs`, which empties the folder it writes to.
record name="*":
    mise --env record install
    printf '%s\n' docs/recordings/{{ name }}.tape | xargs -n 1 -P 4 mise --env record exec -- uv run vhs

serve-docs:
    uv run --group docs zensical serve

# The bundled agent skills, checked by the Agent Skills reference validator.
skills:
    for skill in src/storylog/skills/*/; do uv run agentskills validate "$skill" || exit 1; done

# The hook manifest people use, validated, and its storylog-check hook run on this repository.
# `uv run` puts this environment's storylog on the PATH for the hook.
hooks:
    uv run prek validate-manifest .pre-commit-hooks.yaml
    uv run prek try-repo . storylog-check --all-files

# The workflows and the action, checked by actionlint and zizmor.
workflows:
    uv run actionlint .github/workflows/*.yml tests/usage/ci_example/logging.yml
    uv run zizmor --offline .github action.yml

# Build the wheel and sdist, slim the wheel, check their metadata, then smoke-test the wheel in an environment without the source.
package:
    rm -rf dist
    uv build
    @# .config/slimify.toml says what goes. This only replaces the wheel if every module still
    @# imports with nothing in it different, and the tests pass on what is left.
    uv run --group release slimify slim dist/*.whl --in-place --verify --command "pytest -q"
    uv run --group release twine check --strict dist/*
    uv run --isolated --no-project --with dist/*.whl storylog --version
    uv run --isolated --no-project --with dist/*.whl storylog skills list
    uv run --isolated --no-project --with dist/*.whl --with stamina storylog check --strict

# Round-trip the exports through PM4Py, which is AGPL-licensed and so not a dependency.
pm4py:
    uv run --with pm4py pytest tests/test_export_pm4py.py

# Run the shop example and report on its log.
shop:
    PYTHONPATH=examples uv run python -m shop > shop.log
    PYTHONPATH=examples uv run python -m storylog report shop.log --taxonomy shop.telemetry
