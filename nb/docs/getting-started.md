# Getting started

## Install

`nb` needs Python 3.13 or newer and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/thomas-villani/nb.git
cd nb
uv build
uv tool install "dist/nb_cli-<version>-py3-none-any.whl[all]"
```

`[all]` installs every optional part. To pick, use extras instead:

| Extra | For |
|---|---|
| `recorder` | `nb record` and `nb transcribe` |
| `mcp` | the MCP server (`nb mcp`, `nb-mcp`) |
| `quickcapture` | the Windows tray app |
| `phone` | the QR code `nb phone link` prints |

## Home base

The first command creates `~/notes` (or `NB_NOTES_ROOT`), the home base:

```bash
nb today
```

This opens today's daily note in your editor (`EDITOR` if set, else the `editor`
setting: `nb config set editor code`). Home base holds the config (`.nb/config.yaml`), the index, API
keys (`.nb/.env`), the general todo list (`todo.md`) and the `daily` notebook, which is
where commands go when you're not inside any other notebook.

## Your first notebook

Pick a directory you work in, such as a code repository, and make it a notebook:

```bash
cd ~/repos/vizier
nb init
```

That writes `.nb.toml` there and registers the notebook as `vizier`. Every markdown file in it
is now a note (hidden, build and `.gitignore`d paths are skipped). From inside this directory:

```bash
nb today                 # vizier's own daily: vizier/daily/2026-11-25.md
nb log "Profiled the importer: 40% in YAML parsing"
nb ta "Cache parsed front matter @due(friday)"   # into vizier/todo.md
nb todo                  # the general list, then vizier's todos
nb search importer       # searches vizier only
```

Outside it, the same commands use the default notebook.

## A day

```bash
nb today            # the day's note (nb -s today prints it, with todos open from earlier days)
nb todo             # what's open here
nb todo done 3fa2   # finish one (an id prefix is enough)
nb todo triage      # sort the general list into notebooks
nb week             # what happened this week
```

Next: [Notebooks](notebooks.md) for how directories, sections and added files fit together,
or [Todos](todos.md).
