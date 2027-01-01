"""The bundled agent skills follow the Agent Skills format and install cleanly."""

from __future__ import annotations

import io
import re
from pathlib import Path

import pytest

from storylog.agent_skills import (
    bundled_skills,
    install_skills,
    installed_skills,
    skill_differences,
    skills_root,
)
from storylog.cli import main

# https://agentskills.io/specification
SPEC_FIELDS = {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
LINK = re.compile(r"\]\((?P<target>references/[^)#]+)\)")

SKILLS = [skill.name for skill in bundled_skills()]


def frontmatter(text: str) -> dict[str, str]:
    head, sep, _ = text.removeprefix("---\n").partition("\n---\n")
    assert sep, "SKILL.md needs a frontmatter block"
    fields: dict[str, str] = {}
    for line in head.splitlines():
        key, colon, value = line.partition(":")
        assert colon, f"one key per line: {line!r}"
        assert not key.startswith(" "), f"no nested keys: {line!r}"
        fields[key] = value.strip()
    return fields


def test_three_skills_ship() -> None:
    assert SKILLS == ["storylog-adopt", "storylog-analyze", "storylog-design"]


@pytest.mark.parametrize("name", SKILLS)
def test_skill_follows_the_specification(name: str) -> None:
    folder = Path(str(skills_root() / name))
    text = (folder / "SKILL.md").read_text(encoding="utf-8")
    fields = frontmatter(text)

    assert set(fields) <= SPEC_FIELDS
    assert fields["name"] == name == folder.name
    assert len(name) <= 64
    assert NAME.fullmatch(name)
    assert 1 <= len(fields["description"]) <= 1024
    assert len(fields.get("compatibility", "x")) <= 500
    assert len(text.splitlines()) < 500


@pytest.mark.parametrize("name", SKILLS)
def test_skill_links_resolve_and_every_reference_is_linked(name: str) -> None:
    folder = Path(str(skills_root() / name))
    text = (folder / "SKILL.md").read_text(encoding="utf-8")
    linked = {match["target"] for match in LINK.finditer(text)}
    present = {f"references/{p.name}" for p in (folder / "references").glob("*.md")}
    assert linked == present


def test_install_copies_every_skill(tmp_path: Path) -> None:
    written = install_skills(tmp_path)
    assert [path.name for path in written] == SKILLS
    assert (tmp_path / "storylog-design" / "references" / "retries.md").is_file()


def test_install_refuses_to_overwrite_without_force(tmp_path: Path) -> None:
    install_skills(tmp_path, ["storylog-adopt"])
    (tmp_path / "storylog-adopt" / "stale.md").write_text("old", encoding="utf-8")
    with pytest.raises(FileExistsError):
        install_skills(tmp_path, ["storylog-adopt"])
    install_skills(tmp_path, ["storylog-adopt"], force=True)
    assert not (tmp_path / "storylog-adopt" / "stale.md").exists()


def test_install_rejects_unknown_names(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="unknown skills: nope"):
        install_skills(tmp_path, ["nope"])


def test_the_command_line(tmp_path: Path) -> None:
    out = io.StringIO()
    assert main(["skills", "list"], stdout=out) == 0
    assert [line.split(":")[0] for line in out.getvalue().splitlines()] == SKILLS

    dest = tmp_path / ".claude" / "skills"
    out = io.StringIO()
    assert main(["skills", "install", "storylog-design", "--dest", str(dest)], stdout=out) == 0
    assert out.getvalue() == f"installed {(dest / 'storylog-design').as_posix()}\n"
    assert main(["skills", "install", "storylog-design", "--dest", str(dest)]) == 2


def test_skills_check_finds_stale_copies_and_fixes_them(tmp_path: Path) -> None:
    install_skills(tmp_path, ["storylog-design"])
    assert skill_differences(tmp_path, "storylog-design") == []

    stale = tmp_path / "storylog-design" / "references" / "retries.md"
    stale.write_text("an older version", encoding="utf-8")
    (tmp_path / "storylog-design" / "references" / "gone.md").write_text("x", encoding="utf-8")
    assert skill_differences(tmp_path, "storylog-design") == [
        "references/gone.md",
        "references/retries.md",
    ]

    out = io.StringIO()
    assert main(["skills", "check", "--dest", str(tmp_path)], stdout=out) == 1
    assert "differs from storylog" in out.getvalue()
    assert main(["skills", "check", "--dest", str(tmp_path), "--fix"], stdout=out) == 1
    assert main(["skills", "check", "--dest", str(tmp_path)], stdout=out) == 0
    assert installed_skills(tmp_path) == ["storylog-design"]


def test_skills_check_ignores_line_endings(tmp_path: Path) -> None:
    install_skills(tmp_path, ["storylog-adopt"])
    skill = tmp_path / "storylog-adopt" / "SKILL.md"
    skill.write_bytes(skill.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    assert skill_differences(tmp_path, "storylog-adopt") == []


def test_skills_check_with_nothing_installed(tmp_path: Path) -> None:
    out = io.StringIO()
    assert main(["skills", "check", "--dest", str(tmp_path)], stdout=out) == 1
    assert "no storylog skills in" in out.getvalue()


def test_the_skills_folder_comes_from_the_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "pyproject.toml").write_text('[tool.storylog.skills]\ndest = ".claude/skills"\n')
    (tmp_path / "sub").mkdir()
    monkeypatch.chdir(tmp_path / "sub")  # relative to the settings file, not the working folder
    assert main(["skills", "install", "storylog-adopt"], stdout=io.StringIO()) == 0
    assert (tmp_path / ".claude" / "skills" / "storylog-adopt" / "SKILL.md").is_file()
    assert main(["skills", "check"], stdout=io.StringIO()) == 0


def test_a_folder_that_does_not_exist_has_no_skills(tmp_path: Path) -> None:
    assert installed_skills(tmp_path / "nowhere") == []


def test_checking_an_unknown_skill_is_an_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["skills", "check", "storylog-juggle", "--dest", str(tmp_path)]) == 2
    assert "unknown skill: storylog-juggle" in capsys.readouterr().err


class TestABrokenSkillInThePackage:
    """These can only happen while someone works on storylog itself."""

    @pytest.fixture
    def skill(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
        folder = tmp_path / "bundled" / "storylog-new"
        folder.mkdir(parents=True)
        monkeypatch.setattr("storylog.agent_skills.skills_root", lambda: folder.parent)
        return folder / "SKILL.md"

    @pytest.mark.parametrize(
        ("text", "message"),
        [
            ("# New\n", "has no frontmatter"),
            ("---\nname: storylog-new\n", "has an unterminated frontmatter"),
        ],
    )
    def test_its_frontmatter_is_checked(self, skill: Path, text: str, message: str) -> None:
        skill.write_text(text, encoding="utf-8")
        with pytest.raises(ValueError, match=f"storylog-new/SKILL.md {message}"):
            bundled_skills()

    def test_files_that_tools_leave_behind_are_not_installed(
        self, skill: Path, tmp_path: Path
    ) -> None:
        text = "---\ndescription: New.\nmetadata:\n  author: me\n---\n"
        skill.write_text(text, encoding="utf-8")
        (skill.parent / ".DS_Store").write_bytes(b"")
        (skill.parent / "__pycache__").mkdir()

        [installed] = install_skills(tmp_path / "project")
        assert [path.name for path in installed.iterdir()] == ["SKILL.md"]
        assert skill_differences(tmp_path / "project", "storylog-new") == []
