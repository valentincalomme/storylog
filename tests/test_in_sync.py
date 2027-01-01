"""Facts that are written in more than one file. A failure names the file that has to follow."""

import re
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def supported_pythons() -> list[str]:
    """The classifiers in pyproject.toml say which versions of Python are supported."""
    classifiers = tomllib.loads(read("pyproject.toml"))["project"]["classifiers"]
    return re.findall(r"Python :: (3\.\d+)", "\n".join(classifiers))


def test_installers_accept_the_oldest_python() -> None:
    project = tomllib.loads(read("pyproject.toml"))["project"]
    assert project["requires-python"] == f">={supported_pythons()[0]}"


def test_the_justfile_has_the_python_versions() -> None:
    oldest, *_, newest = supported_pythons()
    named = dict(re.findall(r'^(\w+) := "(3\.\d+)"', read("justfile"), flags=re.MULTILINE))
    upcoming = f"3.{int(newest.removeprefix('3.')) + 1}"
    assert named == {"oldest": oldest, "newest": newest, "upcoming": upcoming}


@pytest.mark.parametrize("workflow", ["ci", "full-tests"])
def test_the_workflows_test_every_python(workflow: str) -> None:
    text = read(f".github/workflows/{workflow}.yml")
    [listed] = re.findall(r"^ +python: \[(.+)\]$", text, re.MULTILINE)
    assert re.findall(r"3\.\d+", listed) == supported_pythons()


def test_the_required_check_waits_for_every_job() -> None:
    """The rules of main only see `ci passed`, so a job it misses can fail freely."""
    _, _, text = read(".github/workflows/ci.yml").partition("\njobs:\n")
    jobs = re.findall(r"^  ([\w-]+):$", text, flags=re.MULTILINE)
    [needs] = re.findall(r"^    needs: \[(.+)\]$", text, flags=re.MULTILINE)
    assert [*needs.split(", "), "passed"] == jobs


def test_the_readme_has_only_full_links() -> None:
    """PyPI shows the README too, and a relative link leads nowhere there."""
    links = re.findall(r"(?:\]\(|src=\")([^)\s\"]+)", read("README.md"))
    assert [link for link in links if not link.startswith("https://")] == []
