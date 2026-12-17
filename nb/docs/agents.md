# Agents (MCP)

`nb` includes an MCP server, so Claude Code, Claude Desktop and other MCP clients can search
and read your notes, check todos, and write notes and todos where you'd put them yourself. It
needs the `mcp` extra.

## Setup

**Claude Code**, in every project:

```bash
claude mcp add -s user nb -- nb-mcp
```

Then `/mcp` in Claude Code should list `nb` as connected. Leave out `-s user` to add it to the
current project only.

**Claude Desktop and other clients**: `nb mcp print-config` prints a JSON block for the
client's config file, with the full path to `nb-mcp`:

```bash
nb mcp print-config
nb mcp print-config --name notes --profile memory
```

`nb mcp` with no subcommand runs the server too.

## Which notebook it uses

The same as the CLI: a `notebook` argument if the agent passes one, else the directory the
client started the server in, else the default notebook. Started by Claude Code in a project
that is a notebook, `todos` shows the general list and that project's todos, `add_todo` writes
to its `todo.md`, and `search` stays inside it unless asked for all notebooks.

## Tools

| Read | |
|---|---|
| `search` | ranked full-text search, scoped like `nb search` |
| `read` | a note by name, path, date or id, matched like `nb open` |
| `list_notebooks`, `list_notes` | what's there |
| `today`, `week` | dailies, with the open todos carried over |
| `todos` | open todos, grouped like `nb todo` |
| `recordings`, `get_transcript` | meetings and their transcripts |

| Write | |
|---|---|
| `append_daily` | a line in today's daily |
| `add_todo` | a todo, placed like `nb todo add` |
| `complete_todo`, `move_todo` | by id |
| `new_note` | a note (marked `source: agent` in its front matter) |
| `add_file` | add a file to a notebook, like `nb add` |
| `remember` | a memory in the memory notebook's daily (`mcp.memory_notebook`) |

Every write is logged. `nb mcp log` shows the log (`-f` follows it).

## Profiles

`full` (the default) has every tool. `memory` has the read tools plus `remember`, and can't
change notes or todos. Choose one with `mcp.profile` in the config, `NB_MCP_PROFILE`, or
`--profile` on the server command.

## Limiting what it reads

`mcp.readable_notebooks` in the config limits every tool, writes included, to the listed
notebooks.
