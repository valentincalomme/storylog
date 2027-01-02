from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from importlib.metadata import PackageNotFoundError
from pathlib import Path

import pytest
from test_export import logged

from storylog.cli import main


def write_log(path: Path, *, keep: int | None = None) -> Path:
    lines: list[str] = []
    for item in logged()[:keep]:
        assert item.time is not None
        lines.append(
            json.dumps(
                {
                    "time": item.time.isoformat(),
                    "message": item.event.name,
                    **item.context,
                    **{
                        ("error.type" if k == "error_type" else k): v
                        for k, v in vars(item.event).items()
                    },
                }
            )
        )
    lines.append(json.dumps({"time": "2026-12-20T10:00:09+00:00", "message": "not an event"}))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def run(*args: str) -> tuple[int, str]:
    out = io.StringIO()
    code = main(list(args), stdout=out)
    return code, out.getvalue()


def test_report(tmp_path: Path) -> None:
    log = write_log(tmp_path / "app.log")
    code, text = run("report", str(log), "--taxonomy", "shop.telemetry")
    assert code == 0
    assert text.splitlines()[0] == "4 events read, checked at detail granularity"
    assert "flow checkout: 1 cases" in text
    assert "flow payment: 1 cases" in text


def test_report_strict_fails_on_violations(tmp_path: Path) -> None:
    # Stop the log after the failed attempt: the payment case never reaches an outcome.
    log = write_log(tmp_path / "app.log", keep=2)
    args = ("report", str(log), "--taxonomy", "shop.telemetry", "--flow", "payment")
    assert run(*args)[0] == 0
    code, text = run(*args, "--strict")
    assert code == 1
    assert "never followed by" in text


@pytest.mark.parametrize(
    ("fmt", "marker"), [("ocel", '"objectTypes"'), ("xes", "<log"), ("csv", "case:concept:name")]
)
def test_export(tmp_path: Path, fmt: str, marker: str) -> None:
    log = write_log(tmp_path / "app.log")
    out = tmp_path / f"out.{fmt}"
    code, _ = run(
        "export",
        str(log),
        "--taxonomy",
        "shop.telemetry",
        "--format",
        fmt,
        "--case",
        "order_id",
        "-o",
        str(out),
    )
    assert code == 0
    assert marker in out.read_text(encoding="utf-8")


def test_csv_export_on_windows(tmp_path: Path) -> None:
    log = write_log(tmp_path / "app.log")
    args = [
        "export",
        str(log),
        "--taxonomy",
        "shop.telemetry",
        "--format",
        "csv",
        "--case",
        "order_id",
    ]
    buffer = io.BytesIO()
    with io.TextIOWrapper(buffer, encoding="utf-8", newline="\r\n") as out:
        assert main(args, stdout=out) == 0
        out.flush()
        data = buffer.getvalue()
    assert b"\r\n" in data
    assert b"\r\r\n" not in data

    path = tmp_path / "out.csv"
    assert run(*args, "-o", str(path))[0] == 0
    assert b"\r\r\n" not in path.read_bytes()


def test_export_needs_a_known_case_for_xes(tmp_path: Path) -> None:
    log = write_log(tmp_path / "app.log")
    code, _ = run(
        "export", str(log), "--taxonomy", "shop.telemetry", "--format", "xes", "--case", "nope"
    )
    assert code == 2


def test_audit_lists_plain_string_calls() -> None:
    code, text = run("audit", "brokenshop")
    assert code == 0
    lines = text.splitlines()
    assert lines[-1].startswith("6 plain-string calls in 1 files (1 ERROR, 4 INFO, 1 WARNING)")
    assert all("brokenshop/app.py:" in line for line in lines[:-1])


def test_check_reports_findings_and_fails_on_errors() -> None:
    code, text = run("check", "brokenshop", "--taxonomy", "brokenshop.events")
    assert code == 1
    assert "EL201 error" in text
    assert text.splitlines()[-1].endswith("warnings")


def test_check_passes_with_warnings_unless_strict(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)  # away from this repository's own [tool.storylog]
    args = (
        "check",
        "shop",
        "--taxonomy",
        "shop.telemetry",
        "--unlogged",
        "payment.authorization.attempt_failed=logged by the stamina retry hook",
    )
    assert run(*args)[0] == 0
    assert run(*args, "--strict")[0] == 1


def test_check_rejects_an_unlogged_entry_without_a_reason() -> None:
    assert run("check", "shop", "--taxonomy", "shop.telemetry", "--unlogged", "x")[0] == 2


def test_check_reads_tool_storylog(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[tool.storylog]\npackage = "brokenshop"\ntaxonomy = "brokenshop.events"\n',
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    code, text = run("check")
    assert code == 1
    assert "EL201 error" in text


def test_check_without_package_or_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    assert run("check")[0] == 2
    assert "or set package in storylog.toml or [tool.storylog]" in capsys.readouterr().err


def test_check_reports_a_bad_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "pyproject.toml").write_text("[tool.storylog]\npackge = 'x'\n")
    monkeypatch.chdir(tmp_path)
    assert run("check")[0] == 2
    assert "[tool.storylog]: unknown keys: packge" in capsys.readouterr().err


def test_check_annotates_for_github(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    code, text = run("check", "brokenshop", "--taxonomy", "brokenshop.events", "--format", "github")
    assert code == 1
    lines = text.splitlines()
    assert lines[-1].endswith("warnings")
    annotations = lines[:-1]
    assert all(line.startswith(("::error ", "::warning ")) for line in annotations)
    string_message = next(line for line in annotations if "title=EL201" in line)
    assert string_message.startswith("::error file=")
    assert "brokenshop/app.py,line=" in string_message


def test_audit_annotates_for_github() -> None:
    code, text = run("audit", "brokenshop", "--format", "github")
    assert code == 0
    assert text.splitlines()[0].startswith("::notice file=")
    assert "title=plain-string log call::" in text.splitlines()[0]


def test_version() -> None:
    with pytest.raises(SystemExit) as stopped:
        run("--version")
    assert stopped.value.code == 0


def test_config_shows_the_defaults_without_a_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    code, text = run("config")
    assert code == 0
    assert text.startswith("# No storylog.toml or [tool.storylog] found")
    assert 'granularity = "detail"' in text


def test_config_shows_the_file_in_effect(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "storylog.toml").write_text('package = "shop"\n[report]\ntop = 3\n')
    monkeypatch.chdir(tmp_path)
    code, text = run("config")
    assert code == 0
    assert text.splitlines()[0] == "# Settings from storylog.toml, with defaults for the rest."
    assert 'package = "shop"' in text
    assert "top = 3" in text


def test_a_given_config_file_wins(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "pyproject.toml").write_text('[tool.storylog]\npackage = "nearest"\n')
    other = tmp_path / "ci" / "storylog.toml"
    other.parent.mkdir()
    other.write_text('package = "given"\n')
    monkeypatch.chdir(tmp_path)
    assert 'package = "nearest"' in run("config")[1]
    assert 'package = "given"' in run("--config", "ci/storylog.toml", "config")[1]
    assert run("--config", "missing.toml", "config")[0] == 2


def test_report_uses_the_report_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    log = write_log(tmp_path / "app.log", keep=2)
    (tmp_path / "storylog.toml").write_text(
        'taxonomy = "shop.telemetry"\n[report]\ngranularity = "step"\nstrict = true\n'
    )
    monkeypatch.chdir(tmp_path)
    # The broken rule is about details, so checking at step passes.
    code, text = run("report", str(log), "--flow", "payment")
    assert text.splitlines()[0] == "2 events read, checked at step granularity"
    assert code == 0
    detail = ("report", str(log), "--flow", "payment", "--granularity", "detail")
    assert run(*detail)[0] == 1  # strict from the settings
    assert run(*detail, "--no-strict")[0] == 0


def test_logs_keys_come_from_the_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    standard = write_log(tmp_path / "app.log").read_text(encoding="utf-8")
    renamed = standard.replace('"message":', '"event":').replace('"time":', '"timestamp":')
    log = tmp_path / "structlog.log"
    log.write_text(renamed, encoding="utf-8")
    (tmp_path / "storylog.toml").write_text(
        'taxonomy = "shop.telemetry"\n[logs]\nmessage-key = "event"\ntime-key = "timestamp"\n'
    )
    monkeypatch.chdir(tmp_path)
    assert run("report", str(log))[1].splitlines()[0].startswith("4 events read")
    flags = ("--message-key", "message", "--time-key", "time")
    assert run("report", str(log), *flags)[1].splitlines()[0].startswith("0 events read")


def test_export_case_comes_from_the_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = write_log(tmp_path / "app.log")
    settings = 'taxonomy = "shop.telemetry"\n[export]\ncase = "order_id"\n'
    (tmp_path / "storylog.toml").write_text(settings)
    monkeypatch.chdir(tmp_path)
    code, text = run("export", str(log), "--format", "csv")
    assert code == 0
    assert "case:concept:name" in text


def test_check_ignores_codes_from_settings_and_flags(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "storylog.toml").write_text(
        'package = "brokenshop"\ntaxonomy = "brokenshop.events"\n[check]\nignore = ["EL301"]\n'
    )
    monkeypatch.chdir(tmp_path)
    text = run("check")[1]
    assert "EL301" not in text
    assert "EL201" in text
    assert "EL201" not in run("check", "--ignore", "EL201")[1]
    assert run("check", "--ignore", "EL999")[0] == 2


def test_report_counts_lines_that_do_not_fit(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    log = write_log(tmp_path / "app.log")
    with log.open("a", encoding="utf-8") as file:
        file.write("Traceback (most recent call last):\n")
        file.write('{"message": "payment.refunded.twice", "order_id": "o-1"}\n')
    code, text = run("report", str(log), "--taxonomy", "shop.telemetry")
    lines = text.splitlines()
    assert lines[0] == "4 events read, checked at detail granularity"
    assert lines[1] == "2 lines did not match the taxonomy:"
    assert "payment.refunded.twice: not in the taxonomy" in text
    capsys.readouterr()
    code, text = run("export", str(log), "--taxonomy", "shop.telemetry", "--format", "ocel")
    assert code == 0
    json.loads(text)  # the summary goes to stderr, so the export stays valid
    assert "2 lines did not match" in capsys.readouterr().err


def test_several_files_are_merged_in_time_order(tmp_path: Path) -> None:
    lines = write_log(tmp_path / "all.log").read_text(encoding="utf-8").splitlines()
    prefixes = ('"payment.', '"order.', '"cart.')
    events = [line for line in lines if any(prefix in line for prefix in prefixes)]
    # Two processes, each with its own file: odd events in one, even ones in the other.
    (tmp_path / "a.log").write_text("\n".join(events[1::2]) + "\n", encoding="utf-8")
    (tmp_path / "b.log").write_text("\n".join(events[::2]) + "\n", encoding="utf-8")
    flags = ("--taxonomy", "shop.telemetry", "--flow", "checkout")
    merged = run("report", str(tmp_path / "a.log"), str(tmp_path / "b.log"), *flags)[1]
    single = run("report", str(tmp_path / "all.log"), *flags)[1]
    assert merged.splitlines()[1:] == single.splitlines()[1:]


def test_a_reader_that_leaves_early_is_not_an_error() -> None:
    class Closed(io.StringIO):
        def write(self, text: str) -> int:
            raise BrokenPipeError(32, "Broken pipe")

    assert main(["config", "--defaults"], stdout=Closed()) == 1  # as in: ... | head


@pytest.mark.skipif(sys.platform == "win32", reason="Windows reports a closed pipe differently")
def test_a_real_pipe_that_closes_early_prints_no_traceback() -> None:
    # Without -u, Python writes only at its exit, after storylog has finished
    command = [sys.executable, "-u", "-m", "storylog", "config", "--defaults"]
    reader, writer = os.pipe()
    os.close(reader)
    try:
        result = subprocess.run(
            command, stdout=writer, stderr=subprocess.PIPE, text=True, check=False
        )
    finally:
        os.close(writer)
    assert (result.returncode, result.stderr) == (1, "")


def test_the_version_is_unknown_without_an_installed_package(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def missing(name: str) -> str:
        raise PackageNotFoundError(name)

    monkeypatch.setattr("importlib.metadata.version", missing)
    with pytest.raises(SystemExit):
        main(["--version"])
    assert "unknown" in capsys.readouterr().out


def test_report_needs_a_flow(tmp_path: Path) -> None:
    log = write_log(tmp_path / "app.log")
    code, text = run("report", str(log), "--taxonomy", "shop.telemetry", "--flow", "refund")
    assert (code, text.splitlines()[-1]) == (1, "no flows to report on")
