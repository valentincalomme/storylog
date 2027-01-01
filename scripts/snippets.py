"""Docs snippets: every code example comes from the usage test suite.

Examples live in ``tests/usage`` between section markers::

    # --8<-- [start:events]
    class OrderPlaced(Event, name="order.placed"): ...
    # --8<-- [end:events]

Docs pages include them with the pymdownx.snippets syntax, inside a code fence::

    --8<-- "tests/usage/test_tutorial.py:events"

The docs site expands includes when it builds. This script expands them the same
way for the places that cannot: the reference files of the agent skills, and a
plain Markdown copy of any page.

    python scripts/snippets.py sync          # regenerate the skills' references
    python scripts/snippets.py check         # fail if anything is stale or broken
    python scripts/snippets.py expand PAGE   # print a page with its code inlined
"""

from __future__ import annotations

import argparse
import re
import sys
import textwrap
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
SKILLS = ROOT / "src" / "storylog" / "skills"

INCLUDE = re.compile(r'^(?P<indent>[ \t]*)--8<-- "(?P<path>[^":]+)(?::(?P<section>[\w-]+))?"\s*$')
MARKER = re.compile(r"^\s*# --8<-- \[(?P<kind>start|end):(?P<name>[\w-]+)\]\s*$")
RECORDING = re.compile(r"!\[[^\]]*\]\([^)]*assets/recordings/(?P<name>[\w-]+)\.gif\)\n\n?")
DOC_LINK = re.compile(r"\[(?P<text>[^\]]+)\]\((?!https?://)(?P<target>[^)]+\.md)(?:#[^)]*)?\)")

# Which docs pages each skill carries as a reference file, and under which name.
SKILL_REFERENCES: dict[str, dict[str, str]] = {
    "storylog-adopt": {
        "quickstart.md": "quickstart.md",
        "tutorial.md": "tutorial.md",
        "design.md": "design.md",
        "testing.md": "cookbook/testing.md",
        "check-codes.md": "check-codes.md",
        "configuration.md": "configuration.md",
        "ci.md": "ci.md",
        "web-apps.md": "cookbook/web-apps.md",
        "queues.md": "cookbook/queues.md",
        "catalog.md": "catalog.md",
    },
    "storylog-design": {
        "design.md": "design.md",
        "retries.md": "cookbook/retries.md",
        "timeouts.md": "cookbook/timeouts.md",
        "fallbacks.md": "cookbook/fallbacks.md",
        "duplicates.md": "cookbook/duplicates.md",
        "queues.md": "cookbook/queues.md",
        "web-apps.md": "cookbook/web-apps.md",
        "async.md": "cookbook/async.md",
        "batches.md": "cookbook/batches.md",
        "timed-steps.md": "cookbook/timed-steps.md",
        "rejections.md": "cookbook/rejections.md",
        "testing.md": "cookbook/testing.md",
    },
    "storylog-analyze": {
        "sampling.md": "cookbook/sampling.md",
        "process-mining.md": "cookbook/process-mining.md",
        "check-codes.md": "check-codes.md",
        "configuration.md": "configuration.md",
    },
}


class SnippetError(Exception):
    """An include that does not resolve, or a malformed section."""


@dataclass(frozen=True, slots=True)
class Include:
    page: Path
    line: int
    indent: str
    path: str
    section: str | None


def sections(path: Path) -> dict[str, str]:
    """The named sections of a source file, dedented, without marker lines."""
    open_sections: dict[str, list[str]] = {}
    done: dict[str, str] = {}
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        marker = MARKER.match(line)
        if marker is None:
            for lines in open_sections.values():
                lines.append(line)
            continue
        name = marker["name"]
        if marker["kind"] == "start":
            if name in open_sections or name in done:
                msg = f"{path}:{number}: section {name!r} starts twice"
                raise SnippetError(msg)
            open_sections[name] = []
        else:
            if name not in open_sections:
                msg = f"{path}:{number}: section {name!r} ends without a start"
                raise SnippetError(msg)
            done[name] = _tidy(open_sections.pop(name))
    if open_sections:
        msg = f"{path}: sections never end: {', '.join(open_sections)}"
        raise SnippetError(msg)
    return done


def whole_file(path: Path) -> str:
    lines = path.read_text(encoding="utf-8").splitlines()
    return _tidy([line for line in lines if MARKER.match(line) is None])


def includes(page: Path) -> Iterator[Include]:
    for number, line in enumerate(page.read_text(encoding="utf-8").splitlines(), start=1):
        if match := INCLUDE.match(line):
            yield Include(page, number, match["indent"], match["path"], match["section"])


def resolve(include: Include) -> str:
    source = ROOT / include.path
    where = f"{include.page.relative_to(ROOT)}:{include.line}"
    if not source.is_file():
        msg = f"{where}: no file {include.path}"
        raise SnippetError(msg)
    if include.section is None:
        return whole_file(source)
    found = sections(source)
    if include.section not in found:
        msg = f"{where}: {include.path} has no section {include.section!r}"
        raise SnippetError(msg)
    return found[include.section]


def expand(page: Path) -> str:
    """The page with every include replaced by the code it names."""
    out: list[str] = []
    found = {include.line: include for include in includes(page)}
    for number, line in enumerate(page.read_text(encoding="utf-8").splitlines(), start=1):
        include = found.get(number)
        if include is None:
            out.append(line)
            continue
        code = resolve(include).splitlines()
        out.extend(f"{include.indent}{text}" if text else "" for text in code)
    return "\n".join(out) + "\n"


def skill_reference(skill: str, name: str, page: str) -> str:
    """A docs page as a self-contained reference file for a skill."""
    # An agent can't watch a recording, and a skill has no pictures.
    text = RECORDING.sub("", expand(DOCS / page)).rstrip("\n") + "\n"
    text = DOC_LINK.sub(lambda m: m["text"], text)
    header = (
        f"<!-- Generated from docs/{page} by scripts/snippets.py. Do not edit: "
        "change the page or the usage tests, then run `python scripts/snippets.py sync`. -->\n\n"
    )
    return header + text


def generated_files() -> dict[Path, str]:
    """Every file the sync writes, with its expected content."""
    return {
        SKILLS / skill / "references" / name: skill_reference(skill, name, page)
        for skill, references in SKILL_REFERENCES.items()
        for name, page in references.items()
    }


def problems() -> list[str]:
    """Broken includes, unused sections and stale generated files."""
    found: list[str] = []
    used: set[tuple[str, str]] = set()
    for page in sorted(DOCS.rglob("*.md")):
        for include in includes(page):
            try:
                resolve(include)
            except SnippetError as error:
                found.append(str(error))
            if include.section is not None:
                used.add((include.path, include.section))
    for source in sorted((ROOT / "tests" / "usage").glob("*.py")):
        relative = source.relative_to(ROOT).as_posix()
        try:
            names = sections(source)
        except SnippetError as error:
            found.append(str(error))
            continue
        found.extend(
            f"{relative}: section {name!r} is not used by any docs page"
            for name in names
            if (relative, name) not in used
        )
    for path, content in generated_files().items():
        if not path.is_file() or path.read_text(encoding="utf-8") != content:
            found.append(f"{path.relative_to(ROOT)} is stale; run python scripts/snippets.py sync")
    references = SKILLS.glob("*/references/*.md")
    expected = set(generated_files())
    found.extend(
        f"{path.relative_to(ROOT)} is not generated by any docs page; remove it"
        for path in sorted(references)
        if path not in expected
    )
    return found


def sync() -> list[Path]:
    written: list[Path] = []
    for path, content in generated_files().items():
        if not path.is_file() or path.read_text(encoding="utf-8") != content:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
            written.append(path)
    return written


def _tidy(lines: list[str]) -> str:
    text = textwrap.dedent("\n".join(lines))
    return text.strip("\n")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("sync", help="regenerate the skills' reference files")
    commands.add_parser("check", help="report broken includes and stale files")
    expand_page = commands.add_parser("expand", help="print a docs page with its code inlined")
    expand_page.add_argument("page", help="path under docs/, such as tutorial.md")
    args = parser.parse_args(argv)

    if args.command == "sync":
        for path in sync():
            print(f"wrote {path.relative_to(ROOT)}")
        return 0
    if args.command == "check":
        found = problems()
        for problem in found:
            print(problem)
        return 1 if found else 0
    sys.stdout.write(expand(DOCS / args.page))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
