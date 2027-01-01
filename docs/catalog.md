# Event catalog

`storylog catalog` writes the taxonomy as a markdown page: every event with its level, granularity and fields, every dimension and where it is used, the contexts, and each flow with its rules and a diagram. [The shop's events](examples/shop-events.md) is the catalog of the example in this repository.

```console
$ storylog catalog                           # to standard output
$ storylog catalog --output docs/events.md   # to a file
$ storylog catalog --check                   # exit 1 when that file is out of date
```

## Why commit it

The taxonomy changes slowly, but when it changes, people who read the logs care: a renamed event breaks a dashboard query, a new field is worth knowing about. With the catalog committed, every change to the taxonomy shows up in the pull request as a diff of a readable page, next to the code that changed it. That is all the versioning a taxonomy needs. Old log lines that no longer fit are still read: `storylog report` counts them instead of failing.

The page is plain markdown, so it can also be published with the project's docs.

## Keep it current

Set the file once in the [settings](configuration.md), relative to the settings file:

```toml
[tool.storylog.catalog]
output = "docs/events.md"
```

Then `storylog catalog` writes there, and `storylog catalog --check` fails when the file is missing or stale. With `--fix` as well, it rewrites the file and still fails, the way a formatter does in a git hook. The `storylog-catalog` hook runs exactly that:

```yaml
repos:
  - repo: https://github.com/OWNER/storylog
    rev: v0.1.0
    hooks:
      - id: storylog-catalog
        entry: uv run storylog catalog --check --fix
```

When someone renames an event and forgets the catalog, the check says how to update it.

![storylog catalog with the option check says that the page is out of date, until storylog catalog writes it again](https://valentincalomme.github.io/storylog/assets/recordings/catalog.gif)

See [Pre-commit and CI](ci.md) for the other hooks and the GitHub Action.

## Reading the diagrams

Each flow gets a [Mermaid](https://mermaid.js.org) flowchart. GitHub and GitLab draw them in markdown files, and so do most docs generators once Mermaid is enabled.

| In the diagram | Rule | Meaning |
| --- | --- | --- |
| A circle into an event | `init` | Every case starts with it |
| An event into a double circle | `end` | Every case ends with it |
| `A --> B`, "eventually" | `response(A, B)` | Every A is followed, at some point, by a B |
| `A -.-> B`, "before" | `precedence(A, B)` | No B without an earlier A |
| `A ==> B`, "then" | `succession(A, B)` | Both of the above |
| `A x--x B`, "not both" | `not_coexistence(A, B)` | A case never has both |
| A box around events, "exactly one of" | `exactly_one`, `at_most`, `at_least` | How many of those events a case has |
| A note under an event, "at most 2" | the same, for one event | How often it occurs in a case |

"One of" on an arrow means the rule names several events, and any one of them satisfies it. The list of rules under each diagram is the exact statement; the diagram is the overview.

To draw them in a site built with Zensical or MkDocs Material, enable the Mermaid fence, as this site does:

```yaml
markdown_extensions:
  - pymdownx.superfences:
      custom_fences:
        - name: mermaid
          class: mermaid
          format: !!python/name:pymdownx.superfences.fence_code_format
```

## What goes in

| Section | From |
| --- | --- |
| Events | Name, level and granularity from the class, fields as they are written in records, and the first paragraph of the class docstring |
| Dimensions | Type, object type, alias, high cardinality and description from the `Dimension`, and how many events and contexts use it |
| Contexts | The fields and the docstring of each `LogContext` |
| Flows | The case, a diagram, and every rule |

So the catalog is as good as the docstrings and dimension descriptions. Writing them is the cheapest documentation a taxonomy gets.
