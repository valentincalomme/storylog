"""The ``storylog`` command line.

Installed as the ``storylog`` command; ``python -m storylog`` is the same. Examples::

    storylog audit myapp
    storylog check myapp --taxonomy myapp.telemetry
    storylog check                      # package and taxonomy from the settings file
    storylog check --format github      # annotations on pull requests
    storylog report app.log --granularity step
    storylog report api.log worker.log  # merged in time order; JSON or text lines
    storylog export app.log --format ocel -o app.jsonocel
    storylog export app.log --format xes --case order_id
    storylog catalog --output docs/events.md
    storylog catalog --check            # fails when the committed catalog is stale
    storylog skills install --dest .claude/skills
    storylog skills check --fix
    storylog config                     # the settings in effect, and where they come from
    storylog config --defaults          # every setting with its default

Options fall back to the nearest storylog.toml or ``[tool.storylog]`` table, then to
the defaults; ``--config PATH`` reads a given file instead. ``report`` and ``export``
read logs, which needs ``storylog[pydantic]``.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import logging
import os
import sys
from collections import Counter
from collections.abc import Iterator, Sequence
from contextlib import ExitStack
from pathlib import Path
from typing import TYPE_CHECKING, TextIO, TypeVar

from storylog.config import Config, ConfigError, load_config
from storylog.granularity import Granularity

if TYPE_CHECKING:
    from storylog.parse import LoggedEvent
    from storylog.registry import EventRegistry

__all__ = ["main"]

T = TypeVar("T")


def main(argv: Sequence[str] | None = None, *, stdout: TextIO | None = None) -> int:
    """Run the command line. Returns the exit code."""
    out = stdout if stdout is not None else sys.stdout
    args = _parser().parse_args(argv)
    try:
        config = load_config(path=Path(args.config) if args.config else None)
    except (ConfigError, OSError) as error:
        print(error, file=sys.stderr)
        return 2
    try:
        match args.command:
            case "config":
                return _config(args, config, out)
            case "skills":
                return _skills(args, config, out)
            case _:
                config.extend_sys_path()
                return _COMMANDS[args.command](args, config, out)
    except _UsageError as error:
        print(error, file=sys.stderr)
        return 2
    except BrokenPipeError:
        # The reader left early, as in ``storylog report app.log | head``. Point stdout
        # at devnull so that the interpreter does not complain again when it flushes.
        if out is sys.stdout:
            devnull = os.open(os.devnull, os.O_WRONLY)
            os.dup2(devnull, sys.stdout.fileno())
        return 1


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="storylog",
        description="Check a codebase's logging, and report on and export its logs.",
        epilog="Options fall back to storylog.toml or [tool.storylog] in pyproject.toml.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {_version()}")
    parser.add_argument(
        "--config", metavar="PATH", help="settings file to read instead of the nearest one"
    )
    commands = parser.add_subparsers(dest="command", required=True)

    audit = commands.add_parser(
        "audit", help="list logger calls that log plain strings, to plan a taxonomy"
    )
    audit.add_argument("package", nargs="?", help="package to scan; default: settings")
    audit.add_argument("--format", choices=["text", "github"], default="text")

    check = commands.add_parser("check", help="static checks of the taxonomy and logger calls")
    check.add_argument("package", nargs="?", help="package to scan; default: settings")
    check.add_argument("--taxonomy", help="package with events and flows; default: settings")
    check.add_argument(
        "--format",
        choices=["text", "github"],
        default="text",
        help="github: workflow commands that annotate pull requests",
    )
    check.add_argument(
        "--unlogged",
        action="append",
        default=[],
        metavar="NAME=REASON",
        help="an event with no call site in the package, and why; repeatable",
    )
    check.add_argument(
        "--ignore", action="append", default=[], metavar="CODE", help="leave out a code; repeatable"
    )
    check.add_argument(
        "--strict", action=argparse.BooleanOptionalAction, help="exit 1 on warnings too"
    )

    report = commands.add_parser("report", help="check every flow of the taxonomy against logs")
    export = commands.add_parser("export", help="write logs as OCEL 2.0, XES or CSV")
    for command in (report, export):
        command.add_argument(
            "logs",
            nargs="+",
            help="log files, JSON lines or storylog text; several are merged in time order",
        )
        command.add_argument("--taxonomy", help="package with events and flows; default: settings")
        command.add_argument("--message-key", help="JSON key of the event name; default: message")
        command.add_argument("--time-key", help="JSON key of the timestamp; default: time")
        command.add_argument(
            "--log-format",
            choices=["auto", "json", "text"],
            help="how the logs are written; default: auto, which reads both",
        )

    report.add_argument("--flow", help="only this flow")
    report.add_argument(
        "--granularity",
        choices=[g.name.lower() for g in Granularity],
        help="finest tier to check (default: detail); use step on logs whose details are sampled",
    )
    report.add_argument("--top", type=int, help="variants and violations to show (default: 5)")
    report.add_argument(
        "--strict", action=argparse.BooleanOptionalAction, help="exit 1 when a rule is broken"
    )

    export.add_argument("--format", choices=["ocel", "xes", "csv"], required=True)
    export.add_argument("--case", help="case dimension name, needed for xes and csv")
    export.add_argument("-o", "--output", help="output file; standard output when left out")

    catalog = commands.add_parser(
        "catalog", help="write a markdown catalog of the events, dimensions, contexts and flows"
    )
    catalog.add_argument("--taxonomy", help="package with events and flows; default: settings")
    catalog.add_argument(
        "-o", "--output", help="file to write; default: [catalog] output, else standard output"
    )
    catalog.add_argument(
        "--check", action="store_true", help="exit 1 when the file is missing or out of date"
    )
    catalog.add_argument(
        "--fix", action="store_true", help="with --check, rewrite a stale file (still exits 1)"
    )

    skills = commands.add_parser("skills", help="list, install or check the bundled agent skills")
    skill_commands = skills.add_subparsers(dest="skills_command", required=True)
    skill_commands.add_parser("list", help="show the bundled skills")
    install = skill_commands.add_parser("install", help="copy skills into a skills folder")
    install.add_argument("names", nargs="*", help="skills to install; all when left out")
    install.add_argument("--force", action="store_true", help="replace installed copies")
    check_skills = skill_commands.add_parser(
        "check", help="fail when installed skills differ from this storylog version's"
    )
    check_skills.add_argument("names", nargs="*", help="skills to check; default: installed ones")
    check_skills.add_argument(
        "--fix", action="store_true", help="replace stale copies (still exits 1, like formatters)"
    )
    for command in (install, check_skills):
        command.add_argument(
            "--dest",
            help="skills folder; default: settings, else .agents/skills (Claude Code reads"
            " .claude/skills)",
        )

    settings = commands.add_parser("config", help="show the settings in effect, as TOML")
    settings.add_argument(
        "--defaults", action="store_true", help="every setting with its default and what it does"
    )
    return parser


def _version() -> str:
    from importlib.metadata import PackageNotFoundError, version

    try:
        return version("storylog")
    except PackageNotFoundError:
        return "unknown"


def _required(value: str | None, what: str, flag: str) -> str:
    if value is None:
        msg = f"no {what}: pass {flag}, or set {what} in storylog.toml or [tool.storylog]"
        raise _UsageError(msg)
    return value


def _pick(flag: T | None, setting: T) -> T:
    return setting if flag is None else flag


class _UsageError(Exception):
    pass


def _audit(args: argparse.Namespace, config: Config, out: TextIO) -> int:
    from storylog.callsites import scan_package
    from storylog.findings import display_path

    package = _required(args.package or config.package, "package", "PACKAGE")
    calls = scan_package(package, logger_pattern=config.check.logger_pattern)
    strings = [call for call in calls if call.is_string]
    for call in strings:
        level = logging.getLevelName(call.level) if call.level is not None else "?"
        where = f"{display_path(call.path)}:{call.line}"
        if args.format == "github":
            print(
                f"::notice file={display_path(call.path)},line={call.line},"
                f"title=plain-string log call::{level} {call.source}",
                file=out,
            )
        else:
            print(f"{where}: {level} {call.source}", file=out)
    events = sum(1 for call in calls if call.constructor is not None and not call.is_string)
    files = len({call.path for call in strings})
    levels = Counter(
        logging.getLevelName(call.level) if call.level is not None else "?" for call in strings
    )
    by_level = ", ".join(f"{count} {name}" for name, count in sorted(levels.items()))
    print(
        f"{len(strings)} plain-string calls in {files} files ({by_level or 'none'}); "
        f"{events} calls construct an object, {len(calls)} logger calls in total",
        file=out,
    )
    return 0


def _check(args: argparse.Namespace, config: Config, out: TextIO) -> int:
    from storylog.checks import check_package
    from storylog.findings import CODES, github_annotation

    unlogged = dict(config.unlogged)
    for entry in args.unlogged:
        name, sep, reason = entry.partition("=")
        if not sep or not reason.strip():
            msg = f"--unlogged takes NAME=REASON, got {entry!r}"
            raise _UsageError(msg)
        unlogged[name.strip()] = reason.strip()
    unknown = sorted(set(args.ignore) - CODES)
    if unknown:
        msg = f"--ignore takes check codes such as EL203, got {', '.join(unknown)}"
        raise _UsageError(msg)
    package = _required(args.package or config.package, "package", "PACKAGE")
    taxonomy = _required(args.taxonomy or config.taxonomy, "taxonomy", "--taxonomy")
    report = check_package(
        package,
        taxonomy=taxonomy,
        unlogged=unlogged,
        name_pattern=config.check.name_pattern,
        logger_pattern=config.check.logger_pattern,
        ignore={*config.check.ignore, *args.ignore},
    )
    if args.format == "github":
        for finding in report.findings:
            print(github_annotation(finding), file=out)
    else:
        print(report.format(), file=out)
    print(f"{len(report.errors)} errors, {len(report.warnings)} warnings", file=out)
    strict = _pick(args.strict, config.check.strict)
    failed = bool(report.errors) or (strict and bool(report.warnings))
    return 1 if failed else 0


def _skills(args: argparse.Namespace, config: Config, out: TextIO) -> int:
    from storylog.agent_skills import bundled_skills, install_skills

    if args.skills_command == "list":
        for skill in bundled_skills():
            print(f"{skill.name}: {skill.description}", file=out)
        return 0
    dest = Path(args.dest) if args.dest else config.skills.dest
    if args.skills_command == "check":
        return _check_skills(args, dest, out)
    try:
        written = install_skills(dest, args.names, force=args.force)
    except (FileExistsError, ValueError) as error:
        print(error, file=sys.stderr)
        return 2
    for path in written:
        print(f"installed {_shown(path)}", file=out)
    return 0


def _check_skills(args: argparse.Namespace, dest: Path, out: TextIO) -> int:
    from storylog.agent_skills import install_skills, installed_skills, skill_differences

    names: list[str] = args.names or installed_skills(dest)
    if not names:
        print(
            f"no storylog skills in {_shown(dest)}; "
            f"install them with: storylog skills install --dest {_shown(dest)}",
            file=out,
        )
        return 1
    try:
        stale = {name: skill_differences(dest, name) for name in names}
    except ValueError as error:
        print(error, file=sys.stderr)
        return 2
    stale = {name: files for name, files in stale.items() if files}
    if not stale:
        print(f"storylog skills in {_shown(dest)} match storylog {_version()}", file=out)
        return 0
    for name, files in stale.items():
        shown = ", ".join(files[:5]) + (f" and {len(files) - 5} more" if len(files) > 5 else "")
        print(f"{_shown(dest / name)} differs from storylog {_version()}: {shown}", file=out)
    if args.fix:
        for path in install_skills(dest, list(stale), force=True):
            print(f"updated {_shown(path)}", file=out)
    else:
        print(f"update them with: storylog skills check --dest {_shown(dest)} --fix", file=out)
    return 1


def _shown(path: Path) -> str:
    from storylog.findings import display_path

    return display_path(path)


def _logs(args: argparse.Namespace, config: Config, out: TextIO) -> int:
    from storylog.parse import EventParser, Mismatch, format_mismatches
    from storylog.registry import EventRegistry

    taxonomy = _required(args.taxonomy or config.taxonomy, "taxonomy", "--taxonomy")
    parser = EventParser(
        EventRegistry.from_package(taxonomy),
        message_key=_pick(args.message_key, config.logs.message_key),
        time_key=_pick(args.time_key, config.logs.time_key),
        name_pattern=config.check.name_pattern,
        log_format=_pick(args.log_format, config.logs.format),
    )
    logged: list[LoggedEvent] = []
    mismatches: list[Mismatch] = []
    with ExitStack() as stack:
        files = [stack.enter_context(Path(p).open(encoding="utf-8")) for p in args.logs]
        for item in parser.read(_lines(files)):
            if isinstance(item, Mismatch):
                mismatches.append(item)
            else:
                logged.append(item)
    if len(args.logs) > 1:
        # One file per process: merge them into one story, in time order. Events
        # without a time keep their place after the timed ones.
        logged.sort(key=lambda e: (e.time is None, e.time.timestamp() if e.time else 0.0))
    summary = format_mismatches(
        mismatches, top=_pick(getattr(args, "top", None), config.report.top)
    )
    if args.command == "report":
        return _report(parser.registry, logged, summary, args, config, out)
    if summary:
        print(summary, file=sys.stderr)
    return _export(parser.registry, logged, args, config, out)


def _lines(files: Sequence[TextIO]) -> Iterator[str]:
    for file in files:
        yield from file


def _report(
    registry: EventRegistry,
    logged: list[LoggedEvent],
    mismatches: str,
    args: argparse.Namespace,
    config: Config,
    out: TextIO,
) -> int:
    flows = [flow for flow in registry.flows if args.flow in (None, flow.name)]
    if not flows:
        print("no flows to report on", file=out)
        return 1
    granularity = (
        Granularity[args.granularity.upper()] if args.granularity else config.report.granularity
    )
    top = _pick(args.top, config.report.top)
    print(f"{len(logged)} events read, checked at {granularity.name.lower()} granularity", file=out)
    if mismatches:
        print(mismatches, file=out)
    broken = False
    for flow in flows:
        report = flow.check(logged, granularity=granularity)
        broken = broken or not report.ok
        print(file=out)
        print(report.format(top=top), file=out)
    return 1 if broken and _pick(args.strict, config.report.strict) else 0


def _export(
    registry: EventRegistry,
    logged: list[LoggedEvent],
    args: argparse.Namespace,
    config: Config,
    out: TextIO,
) -> int:
    from storylog.export import to_ocel, to_rows, to_xes

    if args.format == "ocel":
        text = json.dumps(to_ocel(logged, registry), indent=2)
    else:
        case = _pick(args.case, config.export.case)
        dimension = registry.dimensions().get(case) if case else None
        if dimension is None:
            msg = f"{args.format} needs a case: a dimension of the taxonomy, in --case or [export]"
            raise _UsageError(msg)
        if args.format == "xes":
            text = to_xes(logged, case=dimension)
        else:
            rows = to_rows(logged, case=dimension)
            buffer = io.StringIO()
            columns = list(dict.fromkeys(key for row in rows for key in row))
            writer = csv.DictWriter(buffer, fieldnames=columns, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
            text = buffer.getvalue()
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
    else:
        out.write(text)
    return 0


def _catalog(args: argparse.Namespace, config: Config, out: TextIO) -> int:
    from storylog.catalog import render_catalog
    from storylog.registry import EventRegistry

    taxonomy = _required(args.taxonomy or config.taxonomy, "taxonomy", "--taxonomy")
    registry = EventRegistry.from_package(taxonomy, name_pattern=config.check.name_pattern)
    text = render_catalog(registry, source=taxonomy)
    output = Path(args.output) if args.output else config.catalog.output
    if not (args.check or args.fix):
        if output is None:
            out.write(text)
        else:
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(text, encoding="utf-8")
            print(f"wrote {_shown(output)}", file=out)
        return 0
    if output is None:
        msg = "--check needs a file: pass --output, or set output in [catalog]"
        raise _UsageError(msg)
    current = output.read_text(encoding="utf-8") if output.is_file() else None
    if current is not None and current.replace("\r\n", "\n") == text:
        print(f"{_shown(output)} is up to date", file=out)
        return 0
    state = "is missing" if current is None else "is out of date"
    print(f"{_shown(output)} {state}", file=out)
    if args.fix:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(text, encoding="utf-8")
        print(f"updated {_shown(output)}", file=out)
    else:
        print(f"update it with: storylog catalog --output {_shown(output)}", file=out)
    return 1


def _config(args: argparse.Namespace, config: Config, out: TextIO) -> int:
    from storylog.config import render_config

    out.write(render_config(Config() if args.defaults else config, comments=args.defaults))
    return 0


_COMMANDS = {
    "audit": _audit,
    "check": _check,
    "report": _logs,
    "export": _logs,
    "catalog": _catalog,
}
