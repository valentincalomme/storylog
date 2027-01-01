from __future__ import annotations

import re
from pathlib import Path

import pytest

from storylog.checks import check_package, check_project
from storylog.config import CheckSettings, Config
from storylog.findings import CODES, Finding, Severity, github_annotation

FIXTURES = Path(__file__).parent / "fixtures" / "brokenshop"
EXPECT = re.compile(r"# expect: (EL\d{3})")


def expected_markers() -> set[tuple[str, int, str]]:
    markers: set[tuple[str, int, str]] = set()
    for path in sorted(FIXTURES.glob("*.py")):
        for number, text in enumerate(path.read_text().splitlines(), start=1):
            if match := EXPECT.search(text):
                markers.add((path.name, number, match.group(1)))
    return markers


def located(findings: tuple[Finding, ...]) -> set[tuple[str, int, str]]:
    return {(Path(f.path).name, f.line, f.code) for f in findings if f.path and f.line}


def test_reports_every_marked_problem_and_nothing_else() -> None:
    report = check_package("brokenshop", taxonomy="brokenshop.events")

    found = {finding for finding in located(report.findings) if finding[2] != "EL301"}
    assert found == expected_markers(), report.format()
    assert not report.ok


def test_reports_events_that_are_never_logged() -> None:
    report = check_package("brokenshop", taxonomy="brokenshop.events")

    unlogged = {f.message.split("'")[1] for f in report.findings if f.code == "EL301"}
    assert unlogged == {
        "order.cancelled",
        "order.noted",
        "order.updated",
        "order.archived",
        "order.referenced",
        "shipment.booked",
    }
    assert all(f.severity is Severity.WARNING for f in report.findings if f.code == "EL301")


def test_unlogged_allowance_silences_and_goes_stale() -> None:
    report = check_package(
        "brokenshop",
        taxonomy="brokenshop.events",
        unlogged={
            "order.noted": "written by the notes service",
            "order.created": "this one is logged, so the entry is stale",
            "order.vanished": "no such event",
        },
    )

    messages = [f.message for f in report.findings if f.code in {"EL301", "EL302"}]
    assert not any("'order.noted'" in m and "never logged" in m for m in messages)
    assert any("stale" in m and "order.created" in m for m in messages)
    assert any("unknown event" in m and "order.vanished" in m for m in messages)


def test_unlogged_needs_a_reason() -> None:
    with pytest.raises(ValueError, match="reason"):
        check_package("brokenshop", taxonomy="brokenshop.events", unlogged={"order.noted": " "})


def test_name_pattern_is_configurable() -> None:
    report = check_package("brokenshop", taxonomy="brokenshop.events", name_pattern=r"[A-Za-z.]+")
    assert "EL101" not in report.codes()


def test_report_format_is_readable() -> None:
    report = check_package("brokenshop", taxonomy="brokenshop.events")
    first_line = report.format().splitlines()[0]
    assert re.match(r".+\.py:\d+: EL\d{3} (error|warning): ", first_line)


def test_ignored_codes_are_left_out() -> None:
    full = check_package("brokenshop", taxonomy="brokenshop.events")
    assert "EL301" in full.codes()
    report = check_package("brokenshop", taxonomy="brokenshop.events", ignore={"EL301", "EL201"})
    assert not {"EL301", "EL201"} & set(report.codes())
    assert len(report.findings) == len(
        [f for f in full.findings if f.code not in {"EL301", "EL201"}]
    )


def test_every_documented_code_is_known() -> None:
    page = Path(__file__).parents[1] / "docs" / "check-codes.md"
    assert set(re.findall(r"EL\d{3}", page.read_text(encoding="utf-8"))) == CODES


def test_check_project_uses_the_settings() -> None:
    config = Config(
        package="brokenshop",
        taxonomy="brokenshop.events",
        check=CheckSettings(ignore=("EL301",), logger_pattern=r"nothing_matches"),
    )
    report = check_project(config)
    assert "EL301" not in report.codes()
    # No receiver matches the pattern, so only calls on logging.getLogger(...) are seen.
    assert not {"EL202", "EL203", "EL204", "EL205", "EL206"} & set(report.codes())
    with pytest.raises(ValueError, match="set package and taxonomy"):
        check_project(Config(package="brokenshop"))


def test_events_built_in_a_local_name_are_resolved(tmp_path: Path) -> None:
    from storylog.callsites import scan_module

    source = tmp_path / "jobs.py"
    source.write_text(
        "from shop.telemetry.events import OrderPlaced, PaymentDeclined\n"
        "def once(logger, order_id):\n"
        "    placed = OrderPlaced(order_id=order_id)\n"
        "    logger.info(placed)\n"
        "def twice_the_same(logger, order_id, again):\n"
        "    placed = OrderPlaced(order_id=order_id)\n"
        "    if again:\n"
        "        placed = OrderPlaced(order_id=order_id)\n"
        "    logger.info(placed)\n"
        "def two_kinds(logger, order_id, declined):\n"
        "    event = OrderPlaced(order_id=order_id)\n"
        "    if declined:\n"
        "        event = PaymentDeclined(order_id=order_id)\n"
        "    logger.info(event)\n"
        "def from_a_loop(logger, events):\n"
        "    for event in events:\n"
        "        logger.info(event)\n"
        "def a_parameter(logger, event):\n"
        "    logger.info(event)\n"
        "def nested(logger, order_id):\n"
        "    placed = OrderPlaced(order_id=order_id)\n"
        "    def inner():\n"
        "        logger.info(placed)\n"
    )
    calls = scan_module(source, "jobs")
    placed = "shop.telemetry.events.OrderPlaced"
    assert [(call.line, call.constructor) for call in calls] == [
        (4, placed),
        (9, placed),
        (14, None),  # two different classes
        (17, None),  # bound by a loop
        (19, None),  # a parameter
        (23, None),  # built in the enclosing function: not followed
    ]


@pytest.mark.parametrize(
    "constructor",
    [
        pytest.param("shop.telemetry.events.NoSuchEvent", id="a class that is gone"),
        pytest.param("no_such_package.Event", id="a package that is not installed"),
    ],
)
def test_an_event_that_cannot_be_found_does_not_stop_the_checks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, constructor: str
) -> None:
    name = f"caller_of_{constructor.partition('.')[0]}"
    module, _, _ = constructor.rpartition(".")
    source = f"import {module}\nlogger.info({constructor}())\n"
    (tmp_path / f"{name}.py").write_text(source, encoding="utf-8")
    monkeypatch.syspath_prepend(tmp_path)
    report = check_package(name, taxonomy="shop.telemetry")
    found = [finding.code for finding in report.findings if name in (finding.path or "")]
    assert found == ["EL203"], "the call can't be verified, and nothing else is wrong"


def test_a_finding_about_a_whole_file_has_no_line() -> None:
    finding = Finding("EL101", Severity.ERROR, "wrong name", path="events.py")
    assert github_annotation(finding) == "::error file=events.py,title=EL101::wrong name"
