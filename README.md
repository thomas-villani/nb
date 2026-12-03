# nb

Plain-text notes and todos from the terminal, scoped to the project you're in.

- **Notebooks live anywhere.** `nb init` in a code repo or any folder makes it a notebook; its
  markdown files are the notes. Run `nb` from inside it and every command applies there.
- **Every notebook has its own dailies.** `nb today` opens the day's note for the notebook
  you're in; `nb -s today` prints it with the todos still open from earlier days.
- **Todos follow you.** `nb todo` shows the general list plus the current project's todos, not
  everything at once. `nb todo add` files a todo where you are.
- **Meetings, phone, browser.** Record and transcribe meetings with speaker labels and an AI
  summary, send todos from your phone, clip pages and bookmarks.
- **An MCP server**, so Claude Code (or another agent) can search, read and write your notes.

Markdown files are the source of truth. The SQLite index in `.nb/` is a cache, rebuilt any time
with `nb index --force`.

## Install

Requires Python 3.13+ and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/thomas-villani/nb.git
cd nb
uv build
uv tool install "dist/nb_cli-<version>-py3-none-any.whl[all]"
```

`[all]` brings every optional part. Pick extras instead if you prefer: `recorder` (meetings),
`mcp`, `quickcapture` (Windows tray app), `phone` (QR codes for phone setup).

For development: `uv sync --all-extras`, then run `.venv/Scripts/nb` (or `.venv/bin/nb`).

## The model

```
~/notes/                     home base (notes_root): config, index, the general todo list
  .nb/config.yaml
  .nb/.env                   API keys
  todo.md                    the general todo list
  daily/2026-11-24.md        the "daily" notebook's dailies
~/repos/vizier/              a notebook inside a code repo (nb init)
  .nb.toml                   name, ignore patterns, added files
  daily/2026-11-24.md        its own dailies
  todo.md                    its todos
  design/                    a section
    storage.md
```

- **A notebook is a directory** with a `.nb.toml`, registered by name. Every `*.md` under it is
  a note, minus hidden, build and `.gitignore`d paths, so a repo with `node_modules` is fine.
- **Sections** are subdirectories (`vizier/design`). Address them as `-n vizier/design`.
- **Context**: commands act on the notebook (and section) of the directory you're in. Outside any
  notebook they use the default notebook (`daily` unless configured). `-n` overrides everywhere.
- **Other files** can join a notebook without moving: `nb add ~/papers/attention.pdf`. PDFs, Word
  and PowerPoint files and the like are converted to text for search; the file is never changed.

```bash
cd ~/repos/vizier && nb init      # make this a notebook
nb add ~/Downloads/spec.docx      # include a document (or --copy it in)
nb remove spec                    # drop it again (the file stays)
nb notebooks                      # the registry; * marks the one you're in
nb notebooks forget vizier        # unregister (files stay)
```

## A day with nb

```bash
nb today                          # today's daily here (-s: print it, with todos open from earlier days)
nb log "Fixed the flaky upload test"   # append a timestamped line to it
nb todo                           # what's open: General, then this project
nb ta "Review Sam's PR @due(friday) #review"   # add a todo here (ta = todo add)
nb todo done a3f2c1               # by the id shown in the list (a prefix is enough)
nb todo triage                    # file the general list one item at a time (-n: a notebook's)
nb week                           # this week's dailies, oldest first (-1: last week)
```

`nb today --all` and `nb week --all` cover every notebook. `nb open friday` opens Friday's daily,
`nb y` yesterday's.

## Todos

Any checkbox in any note is a todo:

```markdown
- [ ] Draft the storage design @due(2026-12-04) @priority(1) #design
- [^] In progress
- [x] Done
    - [ ] Subtasks are indented
```

- `@due()` takes a real date (`2026-12-04`, or `2026-12-04 14:00`). When you *add* a todo you can
  write `@due(friday)`, `@due(tomorrow)` or `@due(+3)`; it's saved as the date that means. A
  relative word typed into a note by hand isn't a due date, since it would drift as the note ages.
- `@priority(1|2|3)` or `high|medium|low`; `#tags` anywhere.

**What `nb todo` shows** depends on where you are:

| Where | Shows |
|---|---|
| inside a notebook's section | General, that section, then counts for the other sections (`-e` expands them) |
| at a notebook's root | General, then the whole notebook |
| outside any notebook | General, the default notebook, then counts per notebook |
| `--all` | General, then every notebook |
| `-n work[/section]` | only that notebook or section |
| `-g` | only General |

Each group is split by due date: overdue, in progress, today, tomorrow, this week, next week,
later, no date.
Filters work within the scope: `-t tag`, `-xt tag`, `-p 1`, `--today`, `-f` (focus), `-c`
(completed too). `-F` is a simple view: each file with its todos. `nb todo -i` opens the interactive viewer, and `nb todo -k` a kanban board.

**Where `nb todo add` puts things**: inside a notebook, that notebook's (or section's) `todo.md`;
outside any notebook, the general list (`notes_root/todo.md`). `-g` forces the general list,
`-n work/clients` picks a place, `--today` uses today's daily, `--note NOTE[::Heading]` a note.

```bash
nb todo start ID / pause ID / done ID / undone ID
nb todo due ID friday             # or "none" to clear
nb todo mv ID work/clients        # move to another notebook's todo file
nb todo show ID / edit ID / delete ID
```

## Notes

```bash
nb new ideas                      # ideas.md here (or -n work/clients)
nb open storage                   # open a note by name, path, date or title
nb show storage                   # print it instead (nb open -s)
nb edit storage                   # open only if it exists (nb open --no-prompt)
nb last                           # the last note edited here (--all: anywhere)
nb history                        # recently edited notes here (--all, --viewed)
nb list                           # notes, grouped by notebook
nb where storage                  # print the path
nb mv storage design/storage      # move or rename
nb delete storage
```

`nb open` tries, in order: exact name or path, a date (`friday`, `2026-11-20`, `last monday`), a
prefix of the path or name, part of the path (`clients/acme`), the title. Several matches give a
picker, none a "did you mean". The current notebook is searched first.

## Search

```bash
nb search "storage engine"        # ranked full-text search (BM25), this notebook
nb search '"design review"' --all # exact phrase, every notebook
nb search meet* --since "last monday"
nb search -i                      # interactive, filters as you type
nb grep "TODO.*urgent" -C 2       # exact strings and regexes
```

Inside a notebook, search covers only that notebook; outside one it covers everything. Edits made
in other editors are picked up before each search.

## Meetings

```bash
nb record start                   # records mic + system audio, 30-minute auto-stop (-t 60, -t 0)
nb record start --name standup -n work/clients
nb transcribe call.mp4            # any audio or video file
nb record list / recover / purge
```

While recording, a screen shows the timer, live levels for both channels and a box for your own
notes (saved as you type; Ctrl+S stops). When it stops, the recording is transcribed with
Deepgram (speakers labeled) and Claude writes meeting notes. The note goes into `-n`, else the
notebook you're in, else you're asked. System audio uses WASAPI loopback on Windows, so it works
with headphones and Bluetooth. `nb record test` checks your devices.

Needs `DEEPGRAM_API_KEY`, and `ANTHROPIC_API_KEY` for the meeting notes.

## Capture

**From your phone.** A tiny Cloudflare Worker (free tier) holds what you send from a web page
installed on the phone; `nb` pulls it in at the start of `nb todo` and `nb today`, from the tray
app, or with `nb phone pull`.

```bash
npx wrangler login                # once; needs Node.js
nb phone deploy                   # creates the database, deploys, saves the URL and token
nb phone link                     # the link (and a QR code) to open on the phone
```

| Send | Becomes |
|---|---|
| `buy pruning shears` | a todo in the general list |
| `@work/clients call Bob` | a todo in that notebook (names match by prefix) |
| `n: idea about irrigation` | a line in the default notebook's daily |
| a link | a clipped note |

Details in [`nb/phone/README.md`](nb/phone/README.md).

**From anywhere on Windows.** `nb quickcapture` runs a tray app: Ctrl+Alt+N opens a small popup
that adds a todo or a line to today's daily. `nb quickcapture install` starts it at login.

**From the web.** `nb clip <url or file>` saves a page (or a PDF, DOCX, ...) as markdown.
`nb inbox pull` clips your [Raindrop.io](https://raindrop.io) bookmarks into notebooks, one
collection per notebook (`RAINDROP_API_KEY`; see `nb inbox --help`).

## Claude Code and other agents (MCP)

```bash
claude mcp add -s user nb -- nb-mcp     # Claude Code, in every project
nb mcp print-config                     # JSON for Claude Desktop and other clients
nb mcp log                              # what agents wrote
```

The server acts on the notebook of the directory the client starts in, like the CLI; the agent
can name another. Its tools: `search`, `read`, `list_notebooks`, `list_notes`, `today`, `week`,
`todos`, `recordings`, `get_transcript` to read; `append_daily`, `add_todo`, `complete_todo`,
`move_todo`, `new_note`, `add_file`, `remember` to write. Notes an agent creates carry
`source: agent` in their frontmatter. With `mcp.profile: memory` the server is read-only apart
from `remember`.

## AI

`nb summarize` sends notes to Claude: today's daily by default, or a note, a notebook (`nb
summarize work --days 7`), or a tag (`--tag project-x`). `-p` adds instructions, `-o today`
appends the summary to today's daily. Meeting notes after `nb record` and summaries of clipped
bookmarks use the same setup. Anthropic is the only provider (`ANTHROPIC_API_KEY`).

## Configuration

`nb config` opens `notes_root/.nb/config.yaml`; `nb config list` shows the settings and
`nb config set editor code` changes one. The ones you're most likely to want:

| Setting | |
|---|---|
| `editor` | the editor `nb` opens notes in |
| `default_notebook` | where commands go outside any notebook (edit with `nb config`) |
| `date_format`, `time_format`, `daily_title_format`, `week_start_day` | |
| `todo.default_sort`, `todo.auto_complete_children` | |
| `llm.models.smart`, `llm.models.fast` | the Claude models used |
| `mcp.profile` | `full` (default) or `memory` |

`notes_root` defaults to `~/notes`; set `NB_NOTES_ROOT` to use another.

**API keys** never go in `config.yaml`. They come from the environment, then `env_file` (if
set), then `notes_root/.nb/.env`:

```
ANTHROPIC_API_KEY=...      # nb summarize, meeting notes, bookmark summaries
DEEPGRAM_API_KEY=...       # nb record, nb transcribe
RAINDROP_API_KEY=...       # nb inbox
NB_CAPTURE_URL=...         # written by nb phone deploy
NB_CAPTURE_TOKEN=...
```

`nb config api-keys` shows which are found and where (masked).

## More

- `nb help` reads the full manual in the terminal (`nb help todos` for one page); the pages
  are in [`nb/docs/`](nb/docs/index.md).
- `nb <command> --help` for every option. Shortcuts: `t` today, `y` yesterday, `o` open,
  `s` search, `l` last, `ls` list, `td` todo, `ta` todo add, `tdd` todo done, `now` todo
  --today, `nbs` notebooks, `rec` record, `c` clip, and `nbt` as a command for `nb todo`.
- `nb completion` prints a shell completion script.
- `nb -s <command>` prints notes instead of opening the editor.

## Development

```bash
uv sync --all-extras
.venv/Scripts/python.exe -m pytest           # tests (no API keys needed)
.venv/Scripts/python.exe -m ruff check nb/   # lint; black and mypy too
```

`CLAUDE.md` describes the architecture and the conventions to keep.
