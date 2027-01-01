from __future__ import annotations

import sys
from pathlib import Path

import pytest

from storylog.config import (
    CatalogSettings,
    CheckSettings,
    Config,
    ConfigError,
    ExportSettings,
    LogSettings,
    ReportSettings,
    SkillSettings,
    find_config,
    load_config,
    read_config,
    render_config,
)
from storylog.granularity import Granularity


def write(folder: Path, text: str, name: str = "pyproject.toml") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_text(text, encoding="utf-8")
    return path


def test_the_nearest_settings_win(tmp_path: Path) -> None:
    outer = write(tmp_path, '[tool.storylog]\npackage = "outer"\n')
    inner_folder = tmp_path / "sub" / "deeper"
    inner_folder.mkdir(parents=True)
    assert find_config(inner_folder) == outer
    inner = write(tmp_path / "sub", '[tool.storylog]\npackage = "inner"\n')
    assert find_config(inner_folder) == inner
    assert load_config(inner_folder).package == "inner"


def test_a_pyproject_without_the_table_does_not_count(tmp_path: Path) -> None:
    outer = write(tmp_path, '[tool.storylog]\npackage = "outer"\n')
    write(tmp_path / "member", "[project]\nname = 'member'\n")
    assert find_config(tmp_path / "member") == outer


def test_storylog_toml_comes_before_pyproject_in_the_same_folder(tmp_path: Path) -> None:
    write(tmp_path, '[tool.storylog]\npackage = "pyproject"\n')
    own = write(tmp_path, 'package = "own"\n', name="storylog.toml")
    assert find_config(tmp_path) == own
    assert load_config(tmp_path).package == "own"


def test_no_file_gives_the_defaults(tmp_path: Path) -> None:
    assert load_config(tmp_path) == Config()


def test_every_key(tmp_path: Path) -> None:
    path = write(
        tmp_path,
        """
[tool.storylog]
package = "myapp"
taxonomy = "myapp.telemetry"
pythonpath = ["src", "examples"]

[tool.storylog.unlogged]
"payment.refunded" = "logged by the refund worker"

[tool.storylog.check]
name-pattern = '[a-z]+(\\.[a-z]+)+'
logger-pattern = 'log|logger|events'
strict = true
ignore = ["EL203"]

[tool.storylog.report]
granularity = "step"
top = 10
strict = true

[tool.storylog.logs]
message-key = "event"
time-key = "timestamp"

[tool.storylog.export]
case = "order_id"

[tool.storylog.catalog]
output = "docs/events.md"

[tool.storylog.skills]
dest = ".claude/skills"
""",
    )
    root = tmp_path.resolve()
    assert load_config(tmp_path) == Config(
        package="myapp",
        taxonomy="myapp.telemetry",
        pythonpath=(root / "src", root / "examples"),
        unlogged={"payment.refunded": "logged by the refund worker"},
        check=CheckSettings(
            name_pattern="[a-z]+(\\.[a-z]+)+",
            logger_pattern="log|logger|events",
            strict=True,
            ignore=("EL203",),
        ),
        report=ReportSettings(granularity=Granularity.STEP, top=10, strict=True),
        logs=LogSettings(message_key="event", time_key="timestamp"),
        export=ExportSettings(case="order_id"),
        catalog=CatalogSettings(output=root / "docs/events.md"),
        skills=SkillSettings(dest=root / ".claude/skills"),
        source=path.resolve(),
    )


def test_storylog_toml_has_no_tool_prefix(tmp_path: Path) -> None:
    path = write(
        tmp_path,
        'package = "myapp"\n\n[report]\ngranularity = "milestone"\n',
        name="storylog.toml",
    )
    config = read_config(path)
    assert config.package == "myapp"
    assert config.report.granularity is Granularity.MILESTONE


@pytest.mark.parametrize(
    ("toml", "message"),
    [
        ("[tool.storylog]\npackages = 'x'\n", r"\[tool.storylog\]: unknown keys: packages"),
        ("[tool.storylog]\npackage = 1\n", "package must be a string"),
        ("[tool.storylog]\npythonpath = 'src'\n", "must be a list of strings"),
        ("[tool.storylog]\npythonpath = [1]\n", "must be a list of strings"),
        ("[tool.storylog.unlogged]\n'a.b' = ' '\n", "non-empty reasons"),
        ("[tool]\nstorylog = 'x'\n", "must be a table"),
        ("[tool.storylog]\ncheck = 'strict'\n", "check must be a table"),
        ("[tool.storylog.check]\nstrcit = true\n", r"storylog.check\]: unknown keys: strcit"),
        ("[tool.storylog.check]\nstrict = 'yes'\n", "strict must be true or false"),
        ("[tool.storylog.check]\nignore = ['EL999']\n", "unknown codes: EL999"),
        ("[tool.storylog.logs]\nformat = 'xml'\n", "format must be one of auto, json, text"),
        ("[tool.storylog.check]\nname-pattern = '('\n", "not a regular expression"),
        ("[tool.storylog.report]\ngranularity = 'steps'\n", "one of milestone, step, detail"),
        ("[tool.storylog.report]\ntop = 0\n", "at least 1"),
        ("[tool.storylog.report]\ntop = true\n", "whole number"),
        ("[tool.storylog.logs]\nmessage-key = ''\n", "non-empty string"),
        ("[tool.storylog.skills]\ndest = ''\n", "non-empty string"),
        ("[tool.storylog.catalog]\noutput = 3\n", "must be a non-empty string"),
    ],
)
def test_bad_values_are_named(tmp_path: Path, toml: str, message: str) -> None:
    write(tmp_path, toml)
    with pytest.raises(ConfigError, match=message):
        load_config(tmp_path)


def test_pythonpath_is_importable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "path", list(sys.path))
    (tmp_path / "src" / "configured_pkg").mkdir(parents=True)
    (tmp_path / "src" / "configured_pkg" / "__init__.py").write_text("VALUE = 7\n")
    write(tmp_path, '[tool.storylog]\npythonpath = ["src"]\n')
    load_config(tmp_path).extend_sys_path()
    assert str((tmp_path / "src").resolve()) == sys.path[0]


def test_rendered_settings_read_back_the_same(tmp_path: Path) -> None:
    original = write(
        tmp_path / "a",
        """
package = "myapp"
taxonomy = "myapp.telemetry"
pythonpath = ["src"]

[unlogged]
"order.archived" = "logged by a 'nightly' job"

[check]
ignore = ["EL203", "EL105"]
logger-pattern = "it's (log|logger)"

[report]
granularity = "step"

[export]
case = "order_id"

[skills]
dest = ".claude/skills"
""",
        name="storylog.toml",
    )
    config = read_config(original)
    copy = write(tmp_path / "b", render_config(config), name="storylog.toml")
    (tmp_path / "b" / "src").mkdir()
    again = read_config(copy)
    assert render_config(again).splitlines()[1:] == render_config(config).splitlines()[1:]
    assert again.check == config.check
    assert again.report == config.report
    assert again.unlogged == config.unlogged
    assert again.pythonpath == ((tmp_path / "b" / "src").resolve(),)


def test_a_pyproject_that_cannot_be_read_does_not_count(tmp_path: Path) -> None:
    """Its own tools complain about it, and storylog looks further up."""
    outer = write(tmp_path, '[tool.storylog]\npackage = "outer"\n')
    write(tmp_path / "member", "[tool.storylog\n")
    assert find_config(tmp_path / "member") == outer


def test_a_setting_that_toml_has_no_type_for_is_not_written() -> None:
    config = Config(package=1.5)  # ty: ignore[invalid-argument-type]
    with pytest.raises(TypeError, match=r"cannot write 1\.5 as TOML"):
        render_config(config)
