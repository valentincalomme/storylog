# Every command for working on storylog. You, the git hooks and CI run the same recipes.

# docflow, the demo application in demo/: `just demo::run`, `just demo::check`...
mod demo

skills_ref := "git+https://github.com/agentskills/agentskills@83021e2be457a9b6679148719c1f6074f0ad975e#subdirectory=skills-ref"

default: check

# The fast checks, also run by the git hooks.
check: lint typecheck test snippets

# Everything CI runs on every push.
ci: check docs skills hooks workflows package demo::ci

lint:
    uv run ruff check .
    uv run ruff format --check .

# Fix what ruff can fix.
fix:
    uv run ruff check --fix .
    uv run ruff format .

typecheck:
    uv run ty check --error-on-warning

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

# The docs pages and the skills' reference files are in step with the usage tests.
snippets:
    uv run python scripts/snippets.py check

# Regenerate the skills' reference files after changing docs pages or usage tests.
sync:
    uv run python scripts/snippets.py sync

docs: snippets
    uv run --group docs zensical build --clean

serve-docs:
    uv run --group docs zensical serve

# The bundled agent skills, checked by the Agent Skills reference validator.
skills:
    for skill in src/storylog/skills/*/; do uvx --from "{{ skills_ref }}" skills-ref validate "$skill"; done

# The hook manifest people use, validated, and its storylog-check hook run on this repository.
# `uv run` puts this environment's storylog on the PATH for the hook.
hooks:
    uv run prek validate-manifest .pre-commit-hooks.yaml
    uv run prek try-repo . storylog-check --all-files

# The workflows and the action, checked by actionlint and zizmor.
workflows:
    uvx --from actionlint-py@1.7.12.25 actionlint .github/workflows/*.yml tests/usage/ci_example/logging.yml
    uvx zizmor@1.33.1 --offline .github/workflows action.yml

# Build the wheel and sdist, then smoke-test the wheel in an environment without the source.
package:
    rm -rf dist
    uv build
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
