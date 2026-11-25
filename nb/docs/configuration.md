# Configuration

The config is `~/notes/.nb/config.yaml`. `nb config` opens it in your editor.

```bash
nb config list                 # the settings you can set from the command line
nb config get editor
nb config set editor code
nb config set todo.default_sort priority
nb config api-keys             # which API keys were found, and where (masked)
```

## The main settings

| Setting | Default | |
|---|---|---|
| `editor` | `micro` | the editor notes open in (`EDITOR` in the environment wins) |
| `default_notebook` | `daily` | where commands go outside every notebook (set in the file) |
| `date_format`, `time_format` | `%Y-%m-%d`, `%H:%M` | how dates and times are shown, and the stamp `nb log` writes |
| `daily_title_format` | `%A, %B %d, %Y` | the heading of a new daily |
| `week_start_day` | `monday` | for `nb week` and "this week" |
| `todo.inbox_file` | `todo.md` | the general list's file name |
| `todo.default_sort` | `source` | `source`, `tag`, `priority` or `created` |
| `todo.auto_complete_children` | `true` | completing a todo completes its subtasks |
| `search.recency_decay_days` | `30` | how fast the recency boost in search fades |
| `recorder.mic_speaker_label` | `You` | your name in transcripts |
| `clip.timeout`, `clip.auto_tag_domain` | | `nb clip` |
| `inbox.default_notebook`, `inbox.auto_summarize` | `bookmarks`, `true` | Raindrop and phone links |
| `llm.models.smart`, `llm.models.fast` | | the Claude models |
| `mcp.profile` | `full` | `full` or `memory` |
| `mcp.memory_notebook` | `memory` | where `remember` writes |
| `mcp.readable_notebooks` | all | notebooks the MCP server may touch |

## Notebooks in the config

`nb init` and `nb notebooks forget` maintain the registry; it looks like this:

```yaml
notebooks:
  - name: daily
  - name: vizier
    path: ~/repos/vizier
  - name: research
    path: ~/Dropbox/research
    color: green
    icon: books
```

A notebook without `path` lives in `~/notes/<name>`. What a notebook contains is in its own
`.nb.toml` (see [Notebooks](notebooks.md)), not here.

## API keys

API keys are never read from `config.yaml`, which you might commit. They come from, in order:

1. the environment
2. the file named by `env_file` in the config (`nb config set env_file ~/secrets/nb.env`)
3. `~/notes/.nb/.env`

```
ANTHROPIC_API_KEY=...     # nb summarize, meeting notes, bookmark summaries
DEEPGRAM_API_KEY=...      # nb record, nb transcribe
RAINDROP_API_KEY=...      # nb inbox
NB_CAPTURE_URL=...        # phone capture; nb phone deploy writes these two
NB_CAPTURE_TOKEN=...
```

## Environment variables

| Variable | |
|---|---|
| `NB_NOTES_ROOT` | home base (default `~/notes`) |
| `EDITOR` (or `VISUAL`) | the editor; `EDITOR` overrides the `editor` setting |
| `NB_MCP_PROFILE` | the MCP profile, overriding the config |

## Shell completion

`nb completion` prints a completion script for your shell; its help says where to put it.
