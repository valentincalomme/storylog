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


def test_the_readme_names_the_oldest_python() -> None:
    assert f"You need Python {supported_pythons()[0]} or later." in read("README.md")


@pytest.mark.parametrize(
    "file", ["myapp/events.py", "myapp/orders.py", "myapp/__main__.py", "test_orders.py"]
)
def test_the_readme_shows_the_quick_start(file: str) -> None:
    """The README can't include files, so it holds a copy."""
    example = read(f"tests/usage/quickstart/{file}")
    assert f"{example}```" in read("README.md"), f"copy quickstart/{file} to the README"


def test_the_readme_shows_the_flow_of_the_tutorial() -> None:
    _, _, text = read("tests/usage/test_tutorial.py").partition("[start:flow]\n")
    example, _, _ = text.partition("# --8<-- [end:flow]")
    assert f"```python\n{example.strip()}\n```" in read("README.md"), "copy the flow to the README"


def test_the_readme_shows_the_line_of_the_quick_start() -> None:
    """Another test compares the page with what the application writes."""
    [line] = re.findall(r"^```json\n(.+)\n```$", read("README.md"), flags=re.MULTILINE)
    assert line in read("docs/quickstart.md")


def test_a_final_version_is_not_called_a_trial() -> None:
    version = tomllib.loads(read("pyproject.toml"))["project"]["version"]
    readme = read("README.md")
    [used] = re.findall(r"valentincalomme/storylog@v(\S+)", readme)
    is_trial = "rc" in version
    assert is_trial or ("rc" not in used and "trial version" not in readme), (
        f"{version} is a final version, so use it in the README, without the text about the trial"
    )


def test_the_badge_for_coverage_finds_the_limit() -> None:
    """The badge asks shields.io for a value in a file on main."""
    address = r"main%2F([^&]+)&query=%24\.([\w.]+)"
    [(path, query)] = re.findall(address, read("README.md"))
    value = tomllib.loads(read(path.replace("%2F", "/")))
    for key in query.split("."):
        value = value[key]
    assert value == 100, f"{query} in {path} is not the limit"
