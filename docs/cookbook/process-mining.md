# Process mining

A log written with storylog has what process mining needs for every event: an activity (the event name), a timestamp, and the objects it belongs to (the object dimensions). This recipe reads a log back and exports it in the formats process mining tools read: first in Python, with the password reset from the [tutorial](../tutorial.md), then from the command line, with the shop example from the repository. storylog writes the files; tools such as PM4Py, ProM or Disco do the mining.

The code uses these imports:

```python
--8<-- "tests/usage/test_recipe_process_mining.py:imports"
```

## Three formats from one log

```python
--8<-- "tests/usage/test_recipe_process_mining.py:python"
```

- **Rows** (`to_rows`) use the column names `case:concept:name`, `concept:name` and `time:timestamp`. Put them in a pandas DataFrame and PM4Py reads it directly.
- **XES** (`to_xes`), IEEE 1849, is what classic process mining tools import. Like rows, it needs one case dimension and leaves out events without it.
- **OCEL 2.0** (`to_ocel`) needs no case. Every object dimension becomes an object and every event keeps all its relations, so one log gives a story per reset, per user or per request, chosen at analysis time.

## From the command line

The command line reads JSON log files and needs the taxonomy as an importable package. Here it runs on the shop example from the repository:

```python
--8<-- "tests/usage/test_recipe_process_mining.py:cli"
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

![storylog report reads the log of the shop. Every checkout followed the rules, and it lists the different ways they went](https://valentincalomme.github.io/storylog/assets/recordings/report.gif)

The exports are files for other tools. Without `-o`, they go to standard output.

![storylog export writes the log of the shop as OCEL, and then as CSV with a case, an activity and a time on each line](https://valentincalomme.github.io/storylog/assets/recordings/export.gif)

`--strict` makes `report` exit with 1 when a rule is broken, which turns it into a check for CI or a canary.

Give both commands several files, one per process or service, and they merge them in time order before grouping the cases, so a story that crosses a queue is told whole. Each file alone tells half of it: the worker's log has no `order.placed`, so every case of the flow would start in the wrong place. The [demo](../demo.md) runs an API and a worker this way.

Both commands read JSON lines and the text lines of `TextFormatter`, even mixed in one file. Lines that do not fit the taxonomy do not stop either command: a line that is neither, a name that looks like an event but is not in the taxonomy, or an event whose fields do not validate is counted and listed by kind, under the report's first line or on standard error for exports. In Python, `EventParser.read()` yields a `Mismatch` for each such line, next to the events.

## With PM4Py

PM4Py reads the exports with `pm4py.read_xes`, `pm4py.read_ocel2_json`, or a DataFrame of the rows; from there, `pm4py.get_variants`, `pm4py.discover_performance_dfg` and `pm4py.ocel_flattening` give variants, waiting times and per-object stories. PM4Py is licensed under the AGPL v3, which is why storylog does not depend on it. The repository's `tests/test_export_pm4py.py` round-trips all three exports through it.
