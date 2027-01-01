"""The terminal recordings in the docs work, without making them: VHS is only needed for that."""

import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import snippets

from storylog.cli import _parser

TAPES = sorted((snippets.DOCS / "recordings").glob("*.tape"))
TYPED = re.compile(r"""^Type (?P<quote>["'`])(?P<command>.*)(?P=quote)$""")
AWAITED = re.compile(r"^Wait\+Screen /(?P<pattern>.*)/$")
END = "-- end of command --"


def steps(tape: Path) -> list[tuple[str, str | None]]:
    """Each command that a tape types, with the pattern it then waits for."""
    found: list[tuple[str, str | None]] = []
    for line in tape.read_text(encoding="utf-8").splitlines():
        if typed := TYPED.match(line):
            found.append((typed["command"], None))
        elif awaited := AWAITED.match(line):
            command, _ = found[-1]
            found[-1] = (command, awaited["pattern"])
    return found


@pytest.mark.skipif(sys.platform == "win32", reason="VHS records in bash, on Linux")
@pytest.mark.parametrize("tape", TAPES, ids=lambda tape: tape.stem)
def test_the_commands_print_what_the_tape_waits_for(tape: Path, tmp_path: Path) -> None:
    typed = steps(tape)
    # A terminal shows the command too, and VHS looks for the pattern on the whole screen.
    script = "clear() { :; }\n" + "".join(
        f"cat <<'SHOWN'\n{command}\nSHOWN\n{command}\necho '{END}'\n" for command, _ in typed
    )
    bash = shutil.which("bash")
    assert bash is not None
    scripts = Path(sys.executable).parent  # where this environment has `storylog` and `python`
    result = subprocess.run(
        [bash, "-c", script],
        cwd=snippets.ROOT,
        env={
            **os.environ,
            "PATH": f"{scripts}{os.pathsep}{os.environ['PATH']}",
            "TMPDIR": str(tmp_path),
        },
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        check=False,
    )

    *outputs, _ = result.stdout.split(END)
    assert len(outputs) == len(typed), result.stdout
    assert "Traceback" not in result.stdout, result.stdout
    for (command, pattern), output in zip(typed, outputs, strict=True):
        assert pattern is None or re.search(pattern, output), f"{command} printed:\n{output}"


def test_every_command_has_a_recording() -> None:
    typed = "\n".join(command for tape in TAPES for command, _ in steps(tape)[1:])

    [commands] = [
        action.choices
        for action in _parser()._actions
        if isinstance(action, argparse._SubParsersAction)
    ]
    missing = [name for name in commands if f"storylog {name}" not in typed]

    assert not missing, f"no tape in docs/recordings shows: {', '.join(missing)}"


def test_every_recording_is_on_a_page_and_every_page_has_its_recordings() -> None:
    pages = [page.read_text(encoding="utf-8") for page in snippets.DOCS.rglob("*.md")]
    shown = {match["name"] for page in pages for match in snippets.RECORDING.finditer(page)}

    assert shown == {tape.stem for tape in TAPES}


@pytest.mark.parametrize("tape", TAPES, ids=lambda tape: tape.stem)
def test_a_recording_has_the_name_of_its_tape(tape: Path) -> None:
    assert f"Output site/assets/recordings/{tape.stem}.gif\n" in tape.read_text(encoding="utf-8")


def test_skill_references_have_no_recordings() -> None:
    for path in snippets.generated_files():
        assert ".gif" not in path.read_text(encoding="utf-8"), path
