# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Build & Development Commands

```bash
# Install dependencies
uv sync              # Production dependencies only
uv sync --all-extras # Everything: recorder, mcp, quickcapture, dev tools, docs
                     # (these are extras, not dependency groups: `--dev` installs none
                     # of them and uninstalls the ones present)

# Run tests
.venv/Scripts/python.exe -m pytest        # All tests
.venv/Scripts/python.exe -m pytest tests/test_cli.py                  # Single file
.venv/Scripts/python.exe -m pytest tests/test_cli.py::test_today -v   # Single test, verbose

# Code quality
.venv/Scripts/python.exe -m ruff check nb/ --fix    # Lint and auto-fix
.venv/Scripts/python.exe -m black nb/               # Format
.venv/Scripts/python.exe -m mypy nb/                # Type check

# Run CLI locally
.venv/Scripts/nb.exe --help
```

## Architecture

```
nb/cli/         CLI commands (Click framework)
nb/core/        Business logic (note/todo operations)
nb/index/       SQLite database, file scanning, FTS5 full-text search
nb/tui/         Interactive terminal UI (Rich)
nb/quickcapture/ Windows global-hotkey quick-capture tray app
nb/phone/       Phone capture: Cloudflare Worker (worker/), pull client, deploy
nb/utils/       Date parsing, markdown, hashing utilities
nb/models.py    Data models (Note, Todo, Attachment)
nb/config.py    Configuration management
```

**Data flow**: CLI commands → Core logic → Index layer → SQLite DB + markdown files

**Key principle**: Markdown files are the source of truth. The SQLite database (`notes_root/.nb/index.db`) is a cache that can be rebuilt anytime with `nb index --force`.

**Schema** (`nb/index/db.py`): one flat schema, no migration chain. `CACHE_SCHEMA` tables are
derived from files; `STATE_SCHEMA` tables (`inbox_items` = Raindrop clip history, `note_views`,
`phone_items`) are not. When `SCHEMA_VERSION` changes, `init_db` drops only the cache tables, so bump it
freely, but never put non-derivable data in a cache table or drop a state table. `STATE_SCHEMA` is
applied on every open (all `IF NOT EXISTS`), so a new state table needs no version bump; tests start
from fresh databases, so they won't catch a table missing from an existing index.

## Key Patterns

- **Todo extraction**: Parses `- [ ]`, `- [^]`, `- [x]` checkboxes with metadata (`@due()`, `@priority()`, `#tags`).
  In a file, `@due()` counts only as a real date (`YYYY-MM-DD[ HH:MM]`, `DUE_DATE_PATTERN`); the
  add functions in `nb/core/todos.py` turn relative input (`@due(friday)`) into a date when writing
  (`resolve_due_input`). Indexing never rewrites a file. The one rewrite after hand editing is
  `sync_note_after_edit` (`nb today` / `open` / `todo edit`): `resolve_due_in_file` dates the todo
  lines that were not in the file when the editor opened, and no others (older ones would drift).
- **Change detection** (`needs_reindex`): an unchanged mtime means unchanged content, because
  the indexer stats a file *before* reading it; only a changed mtime costs a SHA256 compare. So a
  no-change scan is a stat per file, and `nb search` / `nb last` refresh their scope before
  querying (edits made in an IDE show up). Keep the stat-before-read order in the index paths.
- **Todo IDs**: First 8 chars of SHA256(path:content) - stable but changes if content/path changes (displayed as 6 chars in CLI for brevity)
- **Dailies** (`nb/core/daily.py`): every notebook has its own, flat:
  `<notebook>/daily/YYYY-MM-DD.md`. The notebook named `daily` holds them at its root
  (`notes_root/daily/2026-11-21.md`). There are no date modes (`date_based` in old configs is
  ignored) and no week or year folders. `notebook=None` means the context notebook
  (`resolve_context`), so CLI commands follow the working directory; the tray app passes the
  default notebook explicitly, since its working directory means nothing. Go through
  `daily_path` / `ensure_daily` / `append_daily` (or the `nb.core.notes` wrappers
  `get_daily_note_path` / `ensure_daily_note` / `append_to_daily_note`); don't build the
  path by hand. `carry_over_todos` is the read-time "open from earlier days" view that
  `nb -s today` prints (not when the editor opens: it would cover the list): every earlier daily
  of the notebook, no cutoff, so nothing unfinished gets lost. It parses those dailies directly
  (skipping files with no open checkbox) and copies nothing.
- **Search**: lexical only. `notes_fts` is an external-content FTS5 table over
  `notes(title, content)` kept in sync by triggers (see `CACHE_SCHEMA`), so anything written to
  `notes` is searchable. BM25 ranking, title weighted 5x. The triggers rely on
  `PRAGMA recursive_triggers = ON` (set in `Database.connect`) so `INSERT OR REPLACE`
  removes the old FTS row; don't drop it. `nb grep` is the exact/regex counterpart.
- **Lazy CLI loading**: `LAZY_COMMANDS` in `nb/cli/__init__.py` maps each command to the
  module that registers it, so a command imports only its own module. When adding a
  command, add it to the table; `tests/test_cli_lazy.py` fails otherwise, and also fails
  if heavy modules (httpx, all2md, rich.markdown, recorder, AI) load at startup.
- **Notebooks, members and context**: see "Notebooks" below.
- **Note references** (`nb/core/resolve.py`): `resolve_ref` is the one matcher behind `nb open`,
  `show`, `edit`, `where`, `delete`, `mv`, the todo `--note` filter and MCP `read_note`. Stages in
  order, first stage with any hit decides (several hits -> picker, never a looser stage): alias,
  exact path, exact stem, *date* (strict: digits, weekdays or named days; a bare month is not a
  date), path prefix, stem prefix, substring, segments (`clients/acme`), exact title, title
  substring; nothing -> fuzzy `suggestions`. Scope: `-n` or a leading notebook name alone; else the
  cwd notebook, then everything. Candidates come from the index after an incremental refresh.
  It never prompts: `nb.cli.utils.resolve_note_ref` adds the picker and "did you mean".
- **Summaries** (`nb/core/ai/summarize.py`): one request per `nb summarize`, not per note.
  Notebook/tag targets read note content from the index (so members and converted documents
  are included, after an incremental reindex); `fit_notes` keeps short notes whole and trims
  only the longest to beginning + end (`excerpt`) to fit `CHAR_BUDGET`, dropping the oldest
  notes only as a last resort.

## API Key Configuration

API keys are **never stored in config.yaml** (which may be committed to VCS). They are loaded exclusively from environment variables.

**Priority order** (first found wins):
1. Shell environment variables (already set in your terminal)
2. Custom `.env` file (if `env_file` is set in config.yaml)
3. Default `.nb/.env` file in notes_root

**Supported API keys**:
| Environment Variable | Service | Used By |
|---------------------|---------|---------|
| `ANTHROPIC_API_KEY` | LLM (Claude, the only provider) | `nb summarize`, meeting notes after `nb record`, inbox summaries |
| `DEEPGRAM_API_KEY` | Transcription | `nb transcribe` command |
| `RAINDROP_API_KEY` | Inbox | `nb inbox` command |
| `NB_CAPTURE_URL` / `NB_CAPTURE_TOKEN` | Phone capture Worker | `nb phone` (written by `nb phone deploy`) |

**Example `.nb/.env` file**:
```
ANTHROPIC_API_KEY=sk-ant-...
DEEPGRAM_API_KEY=...
```

**Useful commands**:
- `nb config api-keys` - Show detected API keys (masked) and their sources
- `nb config set env_file ~/secrets/nb.env` - Use a custom .env file path

## Testing

### Running Tests

```bash
# Fast tests (no API keys required) - default for CI
.venv/Scripts/python.exe -m pytest

# Contract tests (requires API keys in .env)
.venv/Scripts/python.exe -m pytest -m contract

# Exclude contract tests
.venv/Scripts/python.exe -m pytest -m "not contract"

# Run specific test file
.venv/Scripts/python.exe -m pytest tests/test_cli.py -v
```

### Test Categories

| Marker | Description | API Keys Required |
|--------|-------------|-------------------|
| (none) | Fast unit/integration tests | None |
| `contract` | Tests against real APIs | ANTHROPIC_API_KEY |
| `slow` | Long-running tests | Varies |

### Key Fixtures (`tests/conftest.py`)

- `temp_notes_root` - Creates temp directory with `.nb` folder
- `temp_config` - Config with 3 test notebooks (daily, projects, work)
- `mock_config` - Points `nb.config` at the temp config (sets `_config` and patches
  `load_config`; it deliberately does not replace `get_config`, because a module first
  imported mid-test would capture the lambda and keep it for later tests)
- `mock_cli_config` - Like mock_config, patched into the CLI modules
- `create_note` - Factory for creating test notes
- `indexed_note` - Factory that creates AND indexes a note
- `fixed_today` - Fixes `date.today()` to 2025-11-28 for deterministic tests

### Skip Decorators

```python
from conftest import requires_anthropic_key

@pytest.mark.contract
@requires_anthropic_key
def test_real_llm_call():
    # Skipped if ANTHROPIC_API_KEY not set
    ...
```

### Golden File Tests

API response parsing is tested against real captured responses in `tests/fixtures/`:
- `anthropic_response.json` - Standard Claude response
- `anthropic_tool_response.json` - Tool-calling response

## Inbox (Raindrop.io Integration)

The `nb inbox` command pulls bookmarks from Raindrop.io and clips them as notes.

### Multi-Collection Support

Configure multiple Raindrop collections, each mapping to a specific notebook:

```yaml
inbox:
  default_notebook: bookmarks
  auto_summarize: true
  raindrop:
    sync_tags: true        # Sync tag changes from Raindrop to notes
    sync_notes: true       # Sync note changes from Raindrop to notes
    push_summary: true     # Push AI summaries to empty Raindrop notes
    collections:
      - name: nb-inbox
        notebook: bookmarks
      - name: research
        notebook: research
        auto_archive: false
      - name: work-reading
        notebook: work
        extra_tags: [work]
```

When running `nb inbox pull`, all configured collections are processed automatically.

### Syncing Changes

The `nb inbox sync` command checks previously-clipped items for changes in Raindrop:

- **Tag sync**: Updates note frontmatter tags (preserves user-added tags)
- **Note sync**: Updates the Raindrop note section in the note content

```bash
nb inbox sync              # Sync up to 50 items
nb inbox sync -l 100       # Sync up to 100 items
nb inbox sync --dry-run    # Preview changes without applying
```

### Key Commands

```bash
nb inbox list              # Show pending items from all collections
nb inbox pull              # Interactive: clip from all collections
nb inbox pull --auto       # Clip all without prompting
nb inbox pull -c research  # Only pull from 'research' collection
nb inbox sync              # Sync tag/note changes from Raindrop
nb inbox clear             # Mark what's pending as handled in nb (Raindrop unchanged)
nb inbox history           # Show clipping history
```

## Notebooks

A notebook is a directory, registered by name in `config.yaml` (`path:`; omitted means
`notes_root/<name>`). It can live anywhere, e.g. inside a code repo. `notes_root` is home base
(config, index, the general `todo.md`), not the parent of every notebook.

- **Manifest** (`nb/core/manifest.py`): `.nb.toml` in the notebook directory holds `name`,
  `ignore` globs and `[[members]]`. It is the source of truth for membership, so membership
  survives an index rebuild. Written by `nb init` / `nb add` / `nb remove`.
- **Native members**: every `*.md` under the directory, walked by `nb/core/walk.py`, which
  skips hidden and build/dependency dirs plus `.gitignore`, `.nbignore` and manifest `ignore`
  patterns (gitignore syntax via `pathspec`). Use `walk.notebook_markdown_files`, never a raw
  `rglob`, or a notebook in a repo crawls `node_modules`/`.venv`.
- **Reference members**: `[[members]]` entries (`nb add <path>`). `nb/core/links.py` exposes them
  as `LinkedNoteConfig` with absolute paths (the old `linked_notes` table is gone). Files of any
  type can be members: `.md`/`.txt` are indexed as-is, other formats (PDF, DOCX, HTML, ...) are
  converted with all2md at index time (`nb/utils/convert.py`, extension check only, so scanning
  stays cheap) and carry no todos. Directory members contribute their markdown files.
  `index_all_notes` indexes changed members incrementally alongside native notes.
- **Index paths**: `notes.path` is relative to `notes_root` when under it, else absolute
  (`scanner.db_path`). Notebook and sections come from the registry
  (`Config.notebook_for_path`, innermost directory wins), falling back to the first path
  component for unregistered folders under `notes_root`.
- **Sections** are subdirectories of the notebook, or a member's `section`.

### Context resolution (`nb/core/context.py`)

Which notebook a command applies to: explicit `-n notebook[/section]`, else the working
directory inside a notebook (section from the path), else inside a member's directory, else the
default notebook (`default_notebook` in config, else `daily`, else the first). CLI commands use
`nb.cli.utils.resolve_cli_context(notebook_opt)`, which fuzzy-matches `-n` first. `nb new` and
`nb add` write to the context; `nb search` / `nb grep` search only the directory's notebook
(not the default one) unless `-n` or `--all`.

### Commands

```bash
nb init [name]                     # make the current directory a notebook (.nb.toml + register)
nb add <path>... [-n nb/section] [-s section] [--copy] [--alias] [--no-recursive] [--no-sync]
nb remove <name|path>              # drop a reference member (never deletes the file)
nb notebooks                       # registry: path, member count, default, current (*)
nb log --plain "text"              # append text without a timestamp (the old `nb add TEXT`)
nb today [-n nb] [--all]           # the context notebook's daily (-s: + open todos from earlier dailies)
nb week [-1] [-n nb] [--all]       # this (or an earlier) week's dailies, oldest first
```

`nb init` refuses inside an existing notebook (no nesting) and in `notes_root`; re-running it is
a no-op; in a directory with an unregistered `.nb.toml` it re-registers it.

### Todo scoping (`nb/core/todo_scope.py`)

There is no `todo_exclude` (old config keys are ignored): what `nb todo` shows follows the
context. `plan_groups` gives **General** (the general list, `notes_root/todo.md`, source type
`inbox`) first; then the current section, with the notebook's other sections collapsed
to counts (`-e` expands); at a notebook's root, the whole notebook. Outside any notebook it shows
the default notebook plus per-notebook counts; `--all` gives each notebook a group. A todo's
section is its first directory below the notebook (`todo_section`), and `daily/` is not a
section. `--note`, several `-n`, `-S` and `-xs` give the old flat listing (`_list_todos`).
The CLI (`_list_scoped`'s `general`) drops the General group for an explicit `-n` and shows
it alone for `-g`; `plan_groups` itself always returns it (the MCP `list_todos` keeps it).
`-F` / `--files` prints either listing by source file instead of due-date buckets.

`nb todo add` (`add_target`): `-g` -> General; `--today` -> the context's daily; inside a
notebook (cwd or `-n nb/section`) -> that directory's todo file (`todo_file_for`: an existing
`todo.md`/`TODO.md`, else a new `todo.md`); outside any notebook -> General. In the `daily`
notebook, adds go to today's daily.

`nb todo triage` (`nb/cli/todos/triage.py`) walks General one item at a time (move / in progress / done /
delete / skip), or with `-n notebook[/section]` that scope's open todos; it re-reads the list
after every action. The TUI (`nb/tui/todos.py`) pins
General in its Notebooks panel, groups rows by scope, and `m` moves a todo. Moving goes through
`move_todo` / `move_todos_batch`, which also drop the old index rows.

## MCP server (`nb mcp` / `nb-mcp`, `nb/mcp/`)

Stdio server for Claude Code and other MCP clients. `tools.py` holds the tool functions (thin
adapters over `nb.core`), `register.py` the per-profile registration and the docstrings the
agent reads, `tools_memory.py` the context plus `remember` / `read_note` / `list_notebooks`.

- Scope like the CLI: the `notebook` argument, else the server's working directory, else the
  default notebook (`tools._where`). Keep new tools on that helper.
- `readable_notebooks` must apply to every tool, writes included.
- Profiles: `full` (default) and `memory` (read tools + `remember`). A new write tool goes in
  `WRITE_TOOLS`.
- Return text for expected failures (raise `tools.ToolProblem`; `register._guard` turns it into
  text). Log writes with `tools._log` (`.nb/mcp.log`).
- stdout is the protocol: never print to it from server code paths.
- Tests: `tests/test_mcp_tools.py` (including the real protocol through `fastmcp.Client`) and
  `tests/test_mcp.py`.

## Phone capture (`nb phone`, `nb/phone/`)

A Cloudflare Worker + D1 inbox (`nb/phone/worker`, plain JS, `node --test` there) holding text
sent from a PWA form on the phone; `nb` pulls it and decides what each item becomes
(`nb/phone/items.py`: plain -> General todo, `@nb[/section]` -> that todo file via
`match_destination`, `n:`/Note -> the capture day's daily, bare link -> clip). Details in
`nb/phone/README.md`.

- **Write first, then ack** (`nb/phone/pull.py`), with a claim row in the `phone_items` state table
  per item, so overlapping pulls (tray + CLI) never write twice. Keep that order.
- `maybe_pull` runs at the start of `nb todo` / `nb today`: throttled (10 min), bounded (~1 s,
  fetch in a thread), silent, and it leaves links alone. Keep it stdlib-only and cheap:
  `client.py` imports urllib inside `_request`.
- `nb phone deploy` drives `npx wrangler@4` (its own login) with a generated config in
  `.nb/phone/`; the token goes up via `--secrets-file` and is saved to the env file.
- Tests never reach a real Worker: `conftest.py` clears `NB_CAPTURE_*` for every test.

## Sync (`nb sync`, `nb/core/sync.py`)

`notes_root` as a git repository shared by several devices; design in `docs/design/sync.md`.

- Files are opted in by `select_files` (type, size, the manifest's `sync` patterns), never
  `git add -A`: home base also holds gigabytes of data. A tracked file stays tracked whatever the
  rules say, since untracking it would delete it on the other devices.
- `.git/info/exclude` is `*`, and git overwrites excluded files in a merge without asking, so keep
  `_check_collisions` before every merge.
- Conflicts are found with `git merge-tree` before the working tree is touched. Only `todo.md` and
  dailies merge with `union`.
- Tests (`tests/test_sync.py`) use two roots and a local bare repository, never a network remote.

## Audio Recording (`nb record`)

**Where transcripts go** (`nb/cli/record.py`): `resolve_transcript_target(-n)` gives a
`TranscriptTarget` (notebook + optional section) from `-n notebook[/section]`, else the working
directory's notebook and section, else None, and the caller asks (`ask_transcript_target`, Enter =
default notebook; without a terminal the default is used silently). `nb record start` resolves it
before recording and asks only after it stops; `record transcribe`/`recover` and `nb transcribe`
ask before uploading. All four write through `_write_transcript_note`. The note is
`<target dir>/<recording id>.md`; audio and JSON stay in `.nb/recordings/`. `nb transcribe` takes
any format Deepgram reads (audio or video), dates the note by the file's mtime, never overwrites
(`-2`, `-3`), and summarizes by default like `nb record`.

**Recording screen** (`nb/tui/recording.py`, `RecordingScreen`): timer, live mic/system meters
(`RecordingSession.live_levels()`, which only peeks at the newest buffered chunk; never do audio
math under `_buffer_lock`), a "no signal" warning, the setup details, and the notes box (autofocused,
Ctrl+S stops). Notes are saved while typing to `.nb/recordings/<id>.notes.md`, and
`_write_transcript_note` reads that file when it isn't handed notes, so `record transcribe`,
`recover` and a retry after a failed upload keep them. They go into the note verbatim (only blank
lines at the ends are trimmed). Test the screen headlessly with `wijjit.testing.WijjitHarness`
(`tests/test_recording_widget.py`); anything printed before the screen opens is hidden behind it.

`nb/recorder/audio.py` captures the mic and system audio into a stereo WAV
(**left = mic, right = system audio**), which `nb record start` then sends to Deepgram.

### System audio: WASAPI loopback, not Stereo Mix

System audio is captured with **WASAPI loopback** via the `soundcard` package, which taps
whichever output device Windows is *currently* using. The legacy Stereo Mix path is kept only as
a fallback.

This matters: Stereo Mix only taps the **onboard** audio chip. The moment playback moves to USB
headphones or Bluetooth, Stereo Mix records digital silence and every meeting participant is
lost — silently, with no error. Prefer loopback; it works identically with and without headphones.

- `_start_wasapi_loopback()` tries loopback and returns False to fall back to Stereo Mix.
- An explicit `--loopback <index>` opts back into the Stereo Mix path.
- `session.loopback_method` is `"wasapi-loopback"`, `"stereo-mix"`, or `"none"`; the CLI prints it
  at start and warns when a channel records nothing.
- `nb record test` must never save a `loopback_device` while loopback is available — pinning an
  index is precisely what opts you back into the broken Stereo Mix path.

**A loopback client is bound to one endpoint.** If Windows changes the default output mid-recording
(headphones plugged in during a meeting), that client keeps capturing the now-idle device — silence
for the remainder. The worker therefore polls `sc.default_speaker()` every `_DEVICE_POLL_INTERVAL`
and re-binds on change, counting them in `session.loopback_switches`. Measured cost of a re-bind is
~0.15 s of audio. Reopen failures after the first successful open are retried rather than raised:
losing the rest of a meeting to a transient enumeration blip is far worse than a short gap.

**COM threading gotcha**: `soundcard` initializes COM once, on whichever thread imported it.
PortAudio calls `CoUninitialize()` when tearing down streams (device detection does this a lot),
which drops the refcount to zero and makes every later soundcard call fail with
`CO_E_NOTINITIALIZED` (`0x800401f0`). `_init_com_for_thread()` initializes COM on the loopback
worker thread so it's immune to whatever PortAudio does on the main thread. Don't remove it —
the failure is order-dependent and looks like flakiness.

### Sample rate and WASAPI

`recorder.sample_rate` defaults to 16000 (speech), but WASAPI shared mode only accepts the
device's native mix rate (usually 48 kHz). Every WASAPI mic stream must therefore pass
`_wasapi_extra_settings()` (`WasapiSettings(auto_convert=True)`), or it fails to open and device
detection silently falls through to the lower-quality DirectSound/MME backends.

### Level normalization

`normalize_recording()` runs as a **second pass over the finished WAV** in `stop_recording()`,
scaling each channel independently. Two deliberate choices:

- **Post-pass, not during capture** — a crash mid-meeting still leaves a valid, recoverable file
  (see `nb record recover`).
- **Percentile reference, not true peak** — a real capture measured `peak=1.0` from 31 stray USB
  glitch samples while `p99.9` was only `0.179`; peak normalization would have made it *quieter*.

Channels below `_SILENT_RMS` are left untouched — amplifying a dead source by 20× produces
full-scale hiss that wrecks transcription.

## Docs (`nb/docs/`, `nb help`)

The manual is markdown in `nb/docs/`, shipped in the package; `nb help` shows it with all2md's
terminal viewer (`nb/cli/manual.py`), and `mkdocs.yml` builds a site from the same folder.

- A new page goes in `manual.PAGES` and the mkdocs `nav`, in the same order.
- Link between pages as `[text](page.md)` or `page.md#heading-slug`; the fragment must name one
  heading in the whole manual, since `nb help` joins the pages into one document.
- `nb/docs/commands.md` is generated: after changing any command's help, run
  `.venv/Scripts/python.exe -m nb.cli.docs_ref`. `tests/test_docs.py` checks all of this.
- The design records (`simplification.md`, `release-1.0.md`) are in `docs/design/`.

## Code Style

- Line length: 120 (configured in pyproject.toml)
- Python 3.13+ required
