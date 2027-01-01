# Coding agents

storylog ships with three agent skills: instructions and reference files that teach a coding agent to use the library in your code. They follow the [Agent Skills](https://agentskills.io) format, which Claude Code, Codex, Gemini CLI, GitHub Copilot, Cursor and many other agents read.

| Skill | The agent uses it to |
| --- | --- |
| `storylog-adopt` | Introduce storylog into a codebase: audit the existing logging, design a first taxonomy, configure logging, convert call sites in small steps, and add the checks |
| `storylog-design` | Add or change events, dimensions, contexts and flows, and apply the cookbook patterns: retries, timeouts, fallbacks, duplicates, queues, batches, timed steps, rejections |
| `storylog-analyze` | Read logs back: flow reports, sampling-aware checks, and exports for process mining |

## Installing them

The skills are inside the installed package. Copy them into your project's skills folder:

```text
storylog skills list
storylog skills install                        # into .agents/skills
storylog skills install --dest .claude/skills  # for Claude Code
storylog skills check --dest .claude/skills    # still current?
```

With the folder in the project's settings, as below, it looks like this:

![storylog skills install copies three skills into the project, and storylog skills check says that they match the installed version](https://valentincalomme.github.io/storylog/assets/recordings/skills.gif)

`.agents/skills` is read by Codex, Gemini CLI, GitHub Copilot, OpenCode, goose and Amp; Claude Code reads `.claude/skills`. To skip `--dest` every time, set the folder once in the project's [settings](configuration.md):

```toml
[tool.storylog.skills]
dest = ".claude/skills"
```

 To install for every project, use the user-level folder instead, such as `~/.claude/skills`. After upgrading storylog, run the install again with `--force` to replace the copies.

The `storylog-skills` hook (see [Pre-commit and CI](ci.md)) does that for you: it notices when the installed skills no longer match the installed storylog, and replaces them.

As with any skill, read it before you trust it: a skill changes how an agent works in your repository. These contain Markdown only, no scripts.

## Why their examples can be trusted

The skills' reference files are generated from these docs, with the code included from the usage test suite. An example an agent copies from a skill is code that ran in storylog's own tests, with the imports it needs.

## What the agent runs

The skills lean on the command line, which gives an agent fast, precise feedback without writing throwaway scripts:

- `storylog audit myapp`: every logger call that still logs a plain string.
- `storylog check` (or `storylog check myapp --taxonomy myapp.telemetry` without `[tool.storylog]`): the static checks, with codes and locations.
- `storylog report app.log --taxonomy myapp.telemetry`: flow conformance and variants on a log file.
