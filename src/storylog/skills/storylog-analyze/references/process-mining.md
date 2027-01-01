<!-- Generated from docs/cookbook/process-mining.md by scripts/snippets.py. Do not edit: change the page or the usage tests, then run `python scripts/snippets.py sync`. -->

# Process mining

A log written with storylog has what process mining needs for every event: an activity (the event name), a timestamp, and the objects it belongs to (the object dimensions). This recipe reads a log back and exports it in the formats process mining tools read: first in Python, with the password reset from the tutorial, then from the command line, with the shop example from the repository. storylog writes the files; tools such as PM4Py, ProM or Disco do the mining.

The code uses these imports:

```python
import io
import json
import xml.etree.ElementTree as ET
from contextlib import suppress
from datetime import timedelta
from pathlib import Path

import pytest
import stamina

from storylog import bind_context
from storylog.cli import main
from storylog.export import to_ocel, to_rows, to_xes
from storylog.parse import EventParser
```

## Three formats from one log

```python
def test_three_formats_from_one_log(json_log: JsonLog) -> None:
    done, token = request_reset("u-1", channel="email", now=NOW)
    complete_reset(done, token, now=NOW + timedelta(minutes=4))
    late, token = request_reset("u-2", channel="sms", now=NOW)
    complete_reset(late, token, now=NOW + timedelta(hours=3))

    logged = list(EventParser(registry).iter_logged(json_log.lines()))

    # Flat rows with the column names PM4Py and most tools expect.
    rows = to_rows(logged, case=ResetId)
    assert [(row["case:concept:name"], row["concept:name"]) for row in rows] == [
        (done, "password_reset.requested"),
        (done, "password_reset.link_sent"),
        (done, "password_reset.completed"),
        (late, "password_reset.requested"),
        (late, "password_reset.link_sent"),
        (late, "password_reset.expired"),
    ]

    # XES: one trace per reset.
    xes = ET.fromstring(to_xes(logged, case=ResetId))
    assert len(xes.findall("{http://www.xes-standard.org/}trace")) == 2

    # OCEL 2.0: no single case; every object dimension becomes an object.
    ocel = to_ocel(logged, registry)
    assert {t["name"] for t in ocel["objectTypes"]} == {"password_reset", "user"}
    assert len(ocel["objects"]) == 4  # two resets, two users
```

- **Rows** (`to_rows`) use the column names `case:concept:name`, `concept:name` and `time:timestamp`. Put them in a pandas DataFrame and PM4Py reads it directly.
- **XES** (`to_xes`), IEEE 1849, is what classic process mining tools import. Like rows, it needs one case dimension and leaves out events without it.
- **OCEL 2.0** (`to_ocel`) needs no case. Every object dimension becomes an object and every event keeps all its relations, so one log gives a story per reset, per user or per request, chosen at analysis time.

## From the command line

The command line reads JSON log files and needs the taxonomy as an importable package. Here it runs on the shop example from the repository:

```python
@pytest.fixture
def shop_log(tmp_path: Path, json_log: JsonLog) -> Path:
    """Four checkouts of the shop example: a smooth one, two retried, one given up."""
    install_retry_hooks()
    with stamina.set_testing(True, attempts=3):
        for n, outages in enumerate([0, 1, 2, 5]):
            with bind_context(RequestContext(correlation_id=f"req-{n}")), suppress(CheckoutError):
                checkout(f"c-{n}", ["book"], Gateway("adyen", limit_cents=10_000, outages=outages))
    stamina.instrumentation.set_on_retry_hooks(None)
    path = tmp_path / "shop.log"
    path.write_text("\n".join(json_log.lines()) + "\n", encoding="utf-8")
    return path


def test_report_and_export_from_the_command_line(shop_log: Path, tmp_path: Path) -> None:
    out = io.StringIO()
    code = main(
        ["report", str(shop_log), "--taxonomy", "shop.telemetry", "--flow", "payment"],
        stdout=out,
    )
    assert code == 0
    assert out.getvalue().splitlines()[2] == "flow payment: 4 cases, 4 conforming (100%)"

    ocel_path = tmp_path / "shop.jsonocel"
    args = ["export", str(shop_log), "--taxonomy", "shop.telemetry", "--format", "ocel"]
    assert main([*args, "-o", str(ocel_path)]) == 0
    ocel = json.loads(ocel_path.read_text(encoding="utf-8"))
    assert {t["name"] for t in ocel["objectTypes"]} == {"customer", "order", "request"}
```

In a shell:

```text
python -m storylog report app.log --taxonomy myapp.telemetry
python -m storylog report app.log --taxonomy myapp.telemetry --granularity step --strict
python -m storylog export app.log --taxonomy myapp.telemetry --format ocel -o app.jsonocel
python -m storylog export app.log --taxonomy myapp.telemetry --format xes --case order_id -o app.xes
python -m storylog report api.log worker.log --taxonomy myapp.telemetry
```

The report says how many cases followed the rules of the flow, and lists the different ways they went.

The exports are files for other tools. Without `-o`, they go to standard output.

`--strict` makes `report` exit with 1 when a rule is broken, which turns it into a check for CI or a canary.

Give both commands several files, one per process or service, and they merge them in time order before grouping the cases, so a story that crosses a queue is told whole. Each file alone tells half of it: the worker's log has no `order.placed`, so every case of the flow would start in the wrong place. The demo runs an API and a worker this way.

Both commands read JSON lines and the text lines of `TextFormatter`, even mixed in one file. Lines that do not fit the taxonomy do not stop either command: a line that is neither, a name that looks like an event but is not in the taxonomy, or an event whose fields do not validate is counted and listed by kind, under the report's first line or on standard error for exports. In Python, `EventParser.read()` yields a `Mismatch` for each such line, next to the events.

## With PM4Py

PM4Py reads the exports with `pm4py.read_xes`, `pm4py.read_ocel2_json`, or a DataFrame of the rows; from there, `pm4py.get_variants`, `pm4py.discover_performance_dfg` and `pm4py.ocel_flattening` give variants, waiting times and per-object stories. PM4Py is licensed under the AGPL v3, which is why storylog does not depend on it. The repository's `tests/test_export_pm4py.py` round-trips all three exports through it.
