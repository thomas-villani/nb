# nb simplification design

Status: draft, 2026-11-20

## Why

`nb` grew to ~51k lines of Python across 27 CLI modules, most of which go unused. Day-to-day use
has narrowed to two things:

1. **Project notebooks** — a handful of notebooks mixing hand-written notes, `nb record`
   transcripts, and agent-derived material.
2. **Daily notes** that track whatever projects are active.

Todos fell out of use because collection was global: every notebook's todos landed in one list, and
the only control was opting *out* (`todo_exclude`). This redesign makes everything **scoped to the
project you are in by default**, with global views as an explicit opt-in.

Goals:

- One notebook model: every notebook is a project notebook with its own dailies.
- Any file (markdown or not) can be added to a notebook, by reference or by copy.
- Context comes from the working directory; `-n` overrides it everywhere.
- Lexical search only. The MCP-connected agent is the semantic layer.
- A first-class MCP server; Anthropic is the only in-app LLM provider (meeting summaries).
- Capture from an Android phone without a home server.
- `nb todo` in under ~250 ms (currently ~880 ms for `nb todo --help`).

Non-goal for now: a rewrite in a compiled language. Revisit after the cuts, with measurements.

## Starting fresh

There is no automatic migration. The new layout, config format and DB schema start clean; still-active
notebooks are moved over by hand (`nb init` in the directory, `nb add` for external files). This lets
us delete compatibility code outright: the DB migration chain, weekly mode, nested daily paths, and
legacy config parsing.

The DB keeps a single `SCHEMA_VERSION`. On mismatch it is dropped and rebuilt — it is a cache, so
there is no migration chain to maintain.

## Data model

### `notes_root` is home base, not the parent of all notebooks

Notebooks can live anywhere on disk. `notes_root` holds:

```
notes_root/
  .nb/
    config.yaml     # global settings + notebook registry (name -> path)
    index.db        # search/todo cache, rebuildable with `nb index --force`
    .env            # API keys
  todo.md           # the general todo list (see Todos)
  <default notebook>/  # optional; where context-free commands land
```

### A notebook is a directory with `.nb.toml`

`nb init [name]` writes `.nb.toml` in the current directory and registers it in
`notes_root/.nb/config.yaml`. Re-running it in an existing notebook reports the notebook and does
nothing. Nested notebooks are not allowed (`nb init` refuses inside an existing notebook).

`.nb.toml` is the **source of truth for membership**. Today linked files live only in the
`linked_notes` DB table, so wiping the index loses them; that breaks the "DB is a cache" rule. The
manifest fixes it.

```toml
name = "python-projects"

# Extra ignore globs on top of the defaults (.git, node_modules, .venv, build dirs, .gitignore'd paths)
ignore = ["scratch/**"]

# Files and directories added by reference with `nb add`
[[members]]
path = "~/repos/vizier/TODO.md"   # stored with ~ so the manifest stays portable-ish
section = "vizier"
sync = true                       # write todo completions back to the source

[[members]]
path = "~/repos/vizier/docs"
section = "vizier"
recursive = true
```

Membership rules:

- **Native members**: every `*.md` under the notebook directory, minus ignores. No registration
  needed. Respecting `.gitignore` matters because `nb init` inside a code repo is a normal use.
- **Reference members**: entries in `[[members]]`. The default for `nb add`.
- **Copied members**: `nb add --copy` places the file in the notebook directory (in the section
  folder if `-s` is given). It is then a native member; no manifest entry.

Non-markdown files (PDF, DOCX, …) are converted with all2md **at index time**. The extracted text
goes into the FTS index; the original file is never modified, and no converted copy is written next
to it.

### Sections

A section is a subdirectory of the notebook, or the `section` field of a reference member. There is
no per-section config anymore (`todo_exclude` is gone; scoping replaces it).

### Context resolution

Every command that needs a notebook resolves it in this order:

1. Explicit `-n notebook[/section]` (fuzzy-matched notebook name, as today).
2. The current directory is inside a registered notebook → that notebook, and the section from the
   path.
3. The current directory is inside a directory that contains a reference member → that member's
   notebook and section. Example: working in `~/repos/vizier` resolves to `python-projects/vizier`.
4. Otherwise → the default notebook.

The MCP server applies the same rules using the client's working directory, plus an optional
`notebook` argument on each tool.

## Commands

### Kept / reshaped

| Command | Notes |
|---|---|
| `nb init [name]` | New. Makes the current directory a notebook. |
| `nb add <path> [-s section] [--copy] [--no-recursive] [--no-sync]` | Replaces `nb link add`. Writes to `.nb.toml`. |
| `nb remove <path\|alias>` | Removes a reference member (never deletes the source). |
| `nb notebooks` | Lists registered notebooks with paths and member counts. |
| `nb today [--all]` / `nb y` / `nb open friday` | Per-notebook dailies; `--all` shows every notebook's entry for the date. |
| `nb week [-1] [--all]` | New. Concatenated view of the week's dailies. |
| `nb new <title>` | Arbitrary note in the current notebook/section. |
| `nb open <ref>` | Partial-path matching (see below). |
| `nb list` | Notes in the current notebook (`-s` section, `--all`). |
| `nb search <query>` | Ranked FTS5/BM25; scoped to the context notebook unless `--all`. |
| `nb grep <pattern>` | Exact/regex matching over files, same scoping. |
| `nb todo …` | Scoped listing, general list, triage (see Todos). |
| `nb record …` | Unchanged capture path; the transcript and summary note go into `-n` or the context notebook. With neither (e.g. started from the tray), it prompts for a notebook when the recording stops. |
| `nb transcribe <file>` | Kept for audio not recorded by `nb record`; output goes into the context notebook. |
| `nb inbox …` | Raindrop (unchanged) **plus** phone-captured items. |
| `nb clip <url>` | Kept. |
| `nb mcp` | First-class MCP server (see MCP). |
| `nb index [--force]` | Rebuild the cache. |
| `nb config …` | Kept, trimmed to the remaining settings. |
| TUI (`nb todo -i`, etc.) | Kept; todo view regrouped by scope, plus a triage mode. |
| quickcapture tray app | Kept; starts with Windows and also polls the phone queue. |

### Cut

Semantic embeddings and `localvectordb`; hybrid search; OpenAI provider; in-app AI commands other than
meeting summaries (`ask`, `assistant`, `research`, `planning`, agentic ask); web viewer (FastAPI and
uvicorn); daemon; graph / related / stats; `links` / `backlinks` (and the `note_links` index
table) and `stream` (cut 2026-11-24; the search TUI's Ctrl+O pager stays); `nb git` and
auto-commit (the `git:` config section); `nb cp`; `nb todo review/cp/all-done/completed`;
`nb notebooks list` (plain `nb notebooks`) and `nb yesterday` (`nb y` = `nb open yesterday`); share / team and `@owner` / `--mine`; templates; export;
attachments; aliases and pinned notes (`nb open` partial matching covers this); weekly date mode;
nested daily paths; `todo_exclude` and per-section config; `nb link` (replaced by `nb add`).

## Dailies

- Layout: `<notebook>/daily/YYYY-MM-DD.md`. One flat folder, no year or week nesting.
- `nb today` creates the file on first use. Appends still go through one helper so formatting is
  consistent.
- `nb week` provides the "what happened earlier this week" view that weekly files used to give.
- **Carry-over**: `nb today` shows open todos from all earlier dailies of the notebook, under the
  day's note. There is no cutoff: an unfinished item keeps showing until it is done or moved. This is a read-time view, not a copy, so completing an item marks it in its original file.

## Todos

### Scoping

`nb todo` shows, in order:

1. **General (N)** — the general todo list, always pinned at the top regardless of scope, so it never
   goes unseen again.
2. **The current section** (if the directory resolves to one), expanded.
3. **The rest of the context notebook**, grouped by section and collapsed to counts by default
   (`-e/--expand` shows them).

`nb todo --all` shows every notebook. `-n` sets the scope explicitly. Due-date and priority filters
work as today within the chosen scope.

### The general todo list

`notes_root/todo.md` (already exists as `config.todo.inbox_file`, with `move_todo` in
`nb/core/todos.py`). It is the landing spot for anything you want to capture now and file later.

`nb todo add "text"`:

- inside a notebook context → that notebook/section (the todo file for the section, or the daily
  with `--today`)
- outside any context → the general list
- `-g/--general` forces the general list; `-n` targets a specific notebook or section

### Triage

`nb todo triage` walks the general list one item at a time: **m**ove (fuzzy pick a notebook/section),
**p** in progress (stays on the list), **d**one, **x** delete, **s**kip. It is built on the existing `move_todo` / `move_todos_batch`. The TUI
gets the same flow as a mode.

## `nb open` resolution

`nb open tomato/meeting-about-gr` → `tomato/meeting-about-growing-them.md`.

The reference is split into an optional notebook prefix and a path relative to the notebook root.
If there is no recognizable notebook prefix, the context notebook is used. Candidates are tried in
order, and the first stage that yields **exactly one** match wins:

1. A date expression (`friday`, `nov 26`, `today`) → that day's daily.
2. Exact relative path (with or without `.md`).
3. Exact filename stem anywhere in the notebook.
4. Prefix match on the relative path (`sec/meet` matches `sec/meeting-notes.md`).
5. Prefix match on the stem.
6. Substring match on the relative path.

If a stage yields several matches, it shows a picker limited to those matches rather than falling
through. If no stage matches anything, it falls back to fuzzy matching over every file in the notebook
and offers the top candidates ("did you mean…"). The same resolver backs `nb show`, `nb edit` and the
MCP `read` tool, replacing `resolve_note` / `resolve_note_ref` in `nb/cli/utils.py`.

## Search

- SQLite FTS5 with BM25 ranking over native, reference and converted (all2md) content.
- Optional trigram index for substring matching, if plain-token search turns out too strict.
- Scoped to the context notebook by default; `--all` for everything.

## AI

- Anthropic only, over httpx (the official SDK costs ~2.5 s to import; see Stage 1 notes).
- Used for: meeting summaries after `nb record` / `nb transcribe`, and optional Raindrop clip summaries.
- Everything conversational moves to the MCP-connected agent (Claude Code, Claude Desktop).

## MCP server

`nb mcp` (stdio). Tools resolve the notebook from the client's working directory unless `notebook` is
given.

| Tool | Purpose |
|---|---|
| `search(query, notebook?, all?)` | FTS search; returns paths, snippets, line numbers |
| `read(ref)` | Read a note using the `nb open` resolver |
| `list_notes(notebook?, section?)` | Members of a notebook |
| `today(notebook?)` / `append_daily(text, notebook?)` | Daily note access |
| `week(notebook?, offset?)` | Week view |
| `todos(scope?)` | Same scoping as `nb todo` |
| `add_todo(text, target?)` / `complete_todo(id)` / `move_todo(id, target)` | Todo writes, including triage |
| `add_file(path, notebook?, section?, copy?)` | `nb add` |
| `new_note(title, content, notebook?, section?)` | Agent-derived material goes straight into the project |
| `recordings(notebook?)` / `get_transcript(id)` | Meeting material |

Writes made through MCP keep the existing provenance and audit trail (`nb/mcp/provenance.py`,
`audit.py`).

## Phone capture (Cloudflare Worker + D1)

### Pieces

- **Worker** (`nb/phone/worker/`, deployed by `nb phone deploy` through wrangler):
  - `GET /` — a small mobile web form, installable as a PWA. The manifest declares a **Web Share
    Target**, so on Android any app's share sheet can send text or a URL to it.
  - `POST /items` — accepts `{id?, text, kind?}` from the form (targets are `@` in the text).
  - `GET /items?pending=1` — returns items not yet acknowledged (for `nb`).
  - `POST /items/ack` — `{ids: [...]}` marks items pulled.
  - `GET /items` (recent, for the form) and `DELETE /items/<id>` (an unpulled item).
- **D1 table** `items(id TEXT PK, created_at, text, kind, acked_at)`. A table with an ack flag
  is enough at this volume; no queue product needed. Acked rows are purged after 30 days.
- **Auth**: one bearer token, stored as a Worker secret and in `notes_root/.nb/.env`
  (`NB_CAPTURE_TOKEN`). The form saves the token in localStorage after a one-time setup URL
  (`/#token=…`). Cloudflare Access is an optional upgrade if a login screen is wanted.

Expected cost: within the free tiers (Workers + D1), with no domain required (`*.workers.dev`).

### Message syntax

Parsed client-side in `nb` (the Worker just stores text), so it can change without a redeploy:

- `buy pruning shears` → todo in the general list
- `n: idea about the irrigation schedule` → note appended to the default notebook's daily
- `@tomato fix the trellis` / `@python-projects/vizier …` → todo routed directly to that
  notebook/section (fuzzy-matched; falls back to the general list if unresolved)
- a bare URL → handed to the clip pipeline, like a Raindrop item

### Pulling

All three, sharing one `pull_phone_items()` function that is idempotent (it writes first, then acks;
already-seen IDs are skipped):

1. `nb inbox pull` pulls phone items alongside Raindrop.
2. The quickcapture tray app polls every few minutes. It is registered to start with Windows.
3. An opportunistic pull at the start of `nb todo` / `nb today`, at most every 10 minutes, with a
   ~1 s timeout and silent failure, so it never noticeably slows a command.

## Performance

- Lazy command loading (a Click `LazyGroup`), so `nb todo` imports only the todo modules.
- Heavy imports (anthropic, httpx, all2md, rich.markdown, deepgram, numpy) happen only inside the
  commands that use them.
- A test asserts that importing `nb.cli` does not pull in any of those modules, so regressions get
  caught.
- Target: `nb todo` < 250 ms on this machine. Measure after stage 1 and before any rewrite discussion.

## Staged plan

Each stage is its own commit (or PR) with passing tests.

1. **Cuts and startup** — delete the cut modules and dependencies (including embeddings and hybrid
   search → FTS only), add lazy command loading, and add the import-guard test. Measure.
2. **Notebook model** — `.nb.toml`, the registry in `config.yaml`, `nb init`, `nb add` / `nb remove`,
   context resolution, `-n` everywhere. Remove the `linked_notes` table; reset the DB schema.
3. **Dailies** — flat layout, `nb today --all`, `nb week`, carry-over; delete weekly mode.
4. **Todos** — scoped listing, pinned general list, context-aware `todo add`, `nb todo triage`; remove
   `todo_exclude`; TUI regrouping and triage mode.
5. **`nb open` resolver** — the staged matcher, shared with `show` / `edit` / MCP.
6. **Recording and transcribe** — route output into the context notebook.
7. **MCP** — the tool set above.
8. **Phone capture** — Worker, D1, PWA form, the pull client, quickcapture polling, and Windows
   startup registration.

## Stage 1 notes (done 2026-11-20)

Startup after stage 1: `nb --version` ~150 ms, `nb todo --help` ~315 ms (was ~880 ms);
importing `nb.cli` dropped from ~315 ms to ~47 ms. Search is FTS5 in `index.db` (schema v21).

Carried into later stages:

- **`nb add` name clash**: `nb add` currently appends text to a note. Stage 2 repurposes it
  for adding files to a notebook, so the append behavior needs a new home (`nb log` already
  covers most of it).
- **`@owner` leftovers**: `--owner`/`--mine` are gone, but `Todo.owner`, `OWNER_PATTERN` and
  the `todos.owner` column remain until the todo rewrite (stage 4) and the schema reset.
- **`Attachment` model** fields remain on `Note`/`Todo` (always empty); remove with the
  stage 2 model changes.
- **LLM client**: stays on raw httpx. The official `anthropic` SDK (2.12) measured ~2.5 s
  to import versus ~0.27 s for httpx, mostly its pydantic type tree, which is too slow
  for a CLI even when imported lazily. Default models are `claude-sonnet-5-5` (smart) and
  `claude-haiku-5-5` (fast). `temperature` is no longer sent by default, because current
  models reject custom sampling, and `max_tokens` defaults to 16000 (thinking counts
  toward it).
- **Sphinx docs** (`docs/source`) still describe removed commands; rewrite once the
  command set settles.
- An existing `.nb/vectors/` directory is no longer used and can be deleted by hand.

## Stage 2 notes (done 2026-11-21)

- **Registry + manifest**: `config.yaml` maps name -> directory; `.nb.toml` holds `name`,
  `ignore` and `[[members]]`. A registered notebook without a manifest still works (it just has
  no members); `nb init` in it writes one. `nb init` next to an unregistered `.nb.toml`
  re-registers it, which recovers from a lost config.
- **`nb add` / `nb log --plain`**: `nb add` is now the file command. The old text-append is
  `nb log --plain` (`nb log` already did the same thing with a timestamp). `nb add "some text"`
  fails with a hint pointing there.
- **Members are first-class in the incremental index**: `index_all_notes` (run by `nb todo`)
  picks up changed member files, so editing `~/repos/vizier/TODO.md` shows up in `nb todo`
  without `nb index`. Before, linked notes were only rescanned by `nb index`.
- **Non-markdown members** are converted with all2md at index time and carry no todos.
  Directory members contribute markdown only; add other files individually.
- **Ignore rules** (hidden dirs, `node_modules`/`venv`/`build`/..., `.gitignore`, `.nbignore`,
  manifest `ignore`) apply to scanning, `nb grep` and notebook listings. Only the notebook root's
  `.gitignore` is read, not nested ones.
- **Search scope**: `nb search` / `nb grep` search the working directory's notebook, and
  everything when run outside any notebook (not the default notebook); `--all` widens.
  `nb new` / `nb add` fall back to the default notebook.
- **Schema v22**: one flat schema, no migration chain. A version change drops only cache tables;
  `inbox_items` (Raindrop clip history) and `note_views` survive, so collections without
  auto-archive aren't re-clipped. Checked against a copy of a real v20 database.
- **Removed**: `nb link`, the `linked_notes` / `linked_files` / `attachments` / `note_aliases` /
  `pinned_notes` tables, the `Attachment` model and `@attach:` parsing, `shared`/`subdir`
  notebook fields.
- **Deferred**: `todo_exclude` (notebook, section, frontmatter) still filters `nb todo` until
  stage 4. `nb notebooks create/merge` still exist alongside `nb init`. (Weekly mode, nested
  daily paths and the context-free `nb today` went in stage 3.)
- **Startup**: `nb todo --help` ~340 ms, `nb --version` ~165 ms (stage 1: ~315 / ~150; within
  noise of each other on this machine).

## After stage 2

- `nb tldr` removed; `nb summarize` is the only summary command.
- `nb summarize` sends all target notes in one request (was: one request per note, then a
  merge request). Notebook and tag targets come from the index, so `nb add` members and
  converted documents are included. Over the ~100k-token budget, the longest notes are
  excerpted (beginning and end with an omission marker); the oldest are dropped only if even
  short excerpts don't fit. `--front-matter` now applies to single notes only.

## Stage 3 notes (done 2026-11-21)

- **Layout**: `<notebook>/daily/YYYY-MM-DD.md` for every notebook, in `nb/core/daily.py`. The
  notebook named `daily` keeps its dailies at its root (`notes_root/daily/2026-11-21.md`) rather
  than `daily/daily/`. The `date_based` setting is gone (ignored in old configs, dropped on the
  next config save), along with weekly files, week/year folders, `nb notebooks create
  --date-based/--weekly` and the week-folder date helpers.
- **Which notebook**: `nb today`, `yesterday`, `week`, `log`, `open <date>` and `new` (with no
  path) use the context: `-n`, else the working directory's notebook, else the default notebook.
  Quick capture uses the default notebook, not its working directory. The MCP `remember` tool
  writes to the memory notebook's daily.
- **`nb today --all`** prints every notebook's daily for the day and creates nothing.
  **`nb week [-1]`** prints the week's dailies (Monday to Sunday, per `week_start_day`), oldest
  first; `--all` covers every notebook.
- **Carry-over**: `nb today` lists open (`[ ]` and `[^]`) todos from that notebook's earlier
  dailies this week, with their IDs, above the editor launch (or under the note with `-s`). It is
  read-only and parses those files directly, so it is current without an index pass.
- **Recordings and clips** in a formerly date-based notebook now land flat in the notebook root,
  named by the recording ID or the title slug. Stage 6 routes them properly.
- **Existing notes are not migrated.** Old nested dailies are still ordinary notes (searchable,
  todos indexed), but `nb today`/`week` won't find them. The plan is to trial the new layout in a
  blank notes root first and later move over only the notebooks worth keeping.

## Trial feedback (2026-11-23)

- `nb open NAME` and `nb last` look in the working directory's notebook first (`nb last --all`
  for everywhere); `nb search` refreshes its scope's index first, so edits made in an IDE are
  found. Change detection trusts an unchanged mtime (recorded before the file is read) and
  hashes only when it moved. `nb serve` is gone; MCP clients run `nb-mcp`.

## Stage 4 notes (done 2026-11-23)

- **No `todo_exclude`**: notebook, section and frontmatter settings, `SectionConfig`, `nb config
  exclude/include` and `nb notebooks create --todo-exclude` are gone (old keys are ignored).
  `@owner(...)` / `@for(...)` parsing and the `owner` column are gone too.
- **Listing** (`nb/core/todo_scope.py`): General first, always; then the current section, with
  the notebook's other sections collapsed to counts (`-e` expands). Two choices the design left
  open: at a notebook's root the whole notebook is shown expanded (collapsing everything there
  would show only counts), and outside any notebook the default notebook is shown with one count
  line for the others. `daily/` is not a section; dailies belong to the notebook. `--all` gives
  every notebook a group, `-n` picks one and wins over `--all`. `--note`, several `-n`, `-S` and
  `-xs` keep the flat listing. The old `-x/--expand` (wide rows) is now `-w/--wide`.
- **`nb todo add`**: inside a notebook it writes to that directory's todo file, an existing
  `todo.md`/`TODO.md` or a new `todo.md`; outside, and with `-g`, to General; `--today` to the
  context's daily; `-n nb/section`. In the `daily` notebook, adds go to today's daily.
- **`nb todo triage`** walks General: move (to `notebook[/section]`, defaulting to the
  directory's notebook; a missing section is confirmed before it is created), done, delete,
  skip, quit. The TUI (`nb todo -i`) opens on the context notebook, pins General in the
  Notebooks panel, groups rows (All: General then each notebook; a notebook: then each
  section), and `m` moves the selected todo, which with `d`/`x` on General is triage.
- `move_todo` / `move_todos_batch` now drop the moved todos' old index rows (they used to linger
  until the next reindex).

## Stage 5 notes (done 2026-11-23)

- **One resolver**, `nb/core/resolve.py` (`resolve_ref`, never prompts); the CLI wrapper
  `resolve_note_ref` adds the picker. `nb open`, `show`, `edit` (now matched like `open`, never
  creating), `where`, `delete`, `mv`, `cp`, the todo `--note` filter and MCP `read_note` (after
  ids and paths) use it; `resolve_note` and `find_notes_by_title` are gone.
- **Stages** as designed, plus three: an exact-stem stage before dates (a note named `friday`
  beats the date), `segments` (`clients/acme` -> `clients/2026-11-02_acme-kickoff`), and titles
  (exact, then substring) before the fuzzy fallback. Dates are strict: digits, weekday or named
  day; `may`/`march` name notes. Outside any notebook a date means the default notebook's daily.
- **Scope**: `-n` or a leading notebook name searches that notebook alone. Otherwise the cwd
  notebook first, then every notebook. A leading name that is also a folder of the cwd notebook
  (`daily/...` in a repo with a `daily/` folder) means the folder.
- **Candidates** come from the index after an incremental refresh, so members, converted
  documents and titles are covered. To keep that cheap the refresh now loads stored mtimes in one
  query and `db_path` uses a string prefix: a no-change refresh of 3,000 notes went from 180 ms
  to 66 ms (this also speeds up `nb search` and `nb last`), and a lookup across all notebooks
  from 240 ms to ~95 ms (one notebook: ~35 ms).
- `nb open NEW` creates the note in the current notebook and section (it used to refuse
  outside notes_root).

## Stage 6 notes (done 2026-11-23)

- **One routing rule** for `nb record start`, `nb record transcribe`, `nb record recover` and
  `nb transcribe`: `-n notebook[/section]`, else the working directory's notebook and section,
  else a prompt (Enter = default notebook). `nb record start` asks after the recording stops
  (and prints where the transcript will go when it starts); the others ask before uploading, so
  nothing waits on you mid-way. Without a terminal the default notebook is used.
- The note lands in the section folder when there is one, named `<recording id>.md`. Audio and
  JSON stay in `.nb/recordings/`.
- `nb transcribe`: any format Deepgram reads, including video (MP4, WebM); dated by the file's
  mtime instead of today; `--summarize` (default on, like `nb record`); a second run writes
  `-2` instead of overwriting. `nb record transcribe` gained `--summarize` too.
- `nb record recover` (listing) finds notes in every notebook via the index, including ones
  outside notes_root (it used to `rglob` notes_root only), and the "saved" messages no longer
  crash for notebooks outside notes_root.
- `nb clip -n notebook[/section]` fuzzy-matches the notebook and writes into the section folder;
  without `-n` it still appends to the context notebook's daily.
- There is no tray entry point for recording, so "started from the tray" is covered by the
  prompt.

### Follow-up (2026-11-23)

- Fixed a crash when the transcript prompt appeared: Rich parsed "notebook[/section]" as markup.
- The recording screen was reworked (`RecordingScreen`): the title shows the recording's name, plus live
  mic/system meters with a "no signal" warning, the setup details, an autofocused notes box, and Ctrl+S to stop.
  Notes are saved while typing to `.nb/recordings/<id>.notes.md` and go into the note verbatim;
  `record transcribe` / `recover` read them back, so a failed upload no longer loses them.
- wijjit comes from PyPI (`>=0.1.3`, which has the `wijjit.testing` headless harness) instead of
  the vendored 0.1.0a0 wheel.

## Stage 8 notes (done 2026-11-23, ahead of stage 7)

- `nb/phone/`: the Worker (`worker/src`: API, form, manifest, service worker, PNG icons; Node
  tests with `node --test`), `client` (urllib, imported lazily), `items` (the message syntax),
  `pull` (`pull_phone_items`, `maybe_pull`), `deploy`. See `nb/phone/README.md`.
- `nb phone deploy | link | pull | status`. Deploy runs `npx wrangler@4`: whoami, finds or creates
  the D1 database, writes `.nb/phone/wrangler.json` (`main` points into the package), uploads the
  token with `--secrets-file` and saves `NB_CAPTURE_URL` / `NB_CAPTURE_TOKEN` to the env file.
  The table is created by the Worker on first use, so there is no schema step. `cf deploy` was
  tried first: it delegates to wrangler and fails on Windows (`spawn EFTYPE`, cf 0.15).
- `nb phone link` prints the `/#token=` link, a QR code (`segno`, the `phone` extra) and copies
  it to the clipboard.
- Idempotence: the `phone_items` state table; claim (atomic `INSERT OR IGNORE`), write, mark
  done, then ack. Done items are only re-acked; stale claims (10 min) are retried; failed writes
  drop the claim.
- Notes go to the daily of the day they were sent (the Worker's UTC time, converted to local).
  A failed clip becomes a "read <url>" todo in General, so nothing is lost.
- Opportunistic pull (`pull_from_phone_quietly` in `nb todo` / `nb today`): every 10 min, the
  fetch in a thread joined after ~1 s (DNS isn't covered by socket timeouts), links left for a full
  pull. `nb inbox pull` pulls the phone first and no longer needs Raindrop when the phone is set
  up. The tray app polls every 5 min (first after 20 s) and notifies.
- `match_destination` (prefix/fuzzy `notebook[/section]`) moved from the todo TUI to
  `nb.core.todo_scope`; phone `@targets` use it.
- Verified locally with `wrangler dev` and a scratch `NB_NOTES_ROOT`: post, pull into General /
  `work/todo.md` / the daily, clip, ack. Not yet deployed to a real account.

## Stage 7 notes (done 2026-11-24)

- Tools (`nb/mcp/tools.py`, registered in `register.py`): `search`, `read`, `list_notebooks`,
  `list_notes`, `today`, `week`, `todos`, `recordings`, `get_transcript`, `remember`, and the writes
  `append_daily`, `add_todo`, `complete_todo`, `move_todo`, `new_note`, `add_file`. `recall` became
  `search` and `read_note` became `read`. `week(offset)` and `todos(notebook, all_notebooks)` as in the
  CLI; `add_todo(target)` takes `general` / `today` / `notebook[/section]`, default as `nb todo add`.
- Scope: a `notebook` argument ("name" or "name/section", prefix/fuzzy via `match_destination`),
  else the server's working directory (Claude Code starts it in the project), else the default
  notebook. `search` outside a notebook covers everything, like `nb search`. Reads refresh the
  index for their scope first. `readable_notebooks` limits every tool, writes included.
- Profiles: `full` (default now) and `memory` (read tools + `remember`, no edits), via
  `mcp.profile`, `NB_MCP_PROFILE` or `--profile`.
- `nb mcp` with no subcommand runs the server (`nb-mcp` too); `nb mcp print-config` writes the
  full path of `nb-mcp`. The FastMCP banner is off; the memory notebook is registered on the
  first `remember`, not at every start.
- Provenance: notes from `new_note` get `source: agent`, `nb_managed: mcp`, `agent_client`
  frontmatter; every write goes to `.nb/mcp.log`. Expected failures (unknown notebook, bad id)
  come back as text, not tool errors.
- Tested through the real protocol (fastmcp `Client`, in memory) and over stdio with `nb-mcp`
  in a scratch notes root.

## Next

- Release as 1.0: version, docs overhaul and migration are planned in `docs/release-1.0.md`.
- Try the MCP server from Claude Code in a project, with the venv's `nb-mcp` (the one on PATH
  is the installed 0.8.2).
- The "Later" list below.

## Later (ideas and deferred items)

- **Meeting notes from notes + transcript**: pass the notes typed during a recording to
  `generate_meeting_notes` along with the transcript, so the summary follows what the user
  thought mattered.
- **Speaker names**: let the user list the meeting's attendees (at start, or after), have the
  model assign them to Deepgram's speaker numbers from the transcript, and when it can't, let
  the user assign them by listening to a short sample of each speaker. Ambitious; check for
  simpler diarization or naming options first. (`-s 0:Alice,1:Bob` and `-a` exist today.)
- README and Sphinx docs are stale after stages 1–6.
- Phone capture: the form could offer the notebook names for `@` (nb could post them on pull).

## Resolved

- `nb todo add` inside a project goes to the project; the general list is for context-free adds
  and `-g`.
- `nb record` without `-n` and without a notebook context (e.g. started from the tray) asks for the
  destination notebook when the recording stops, not when it starts.
- `nb grep` stays: it is the exact-match/regex tool, complementary to ranked FTS `nb search`.
- `nb notebooks create/merge` are gone (2026-11-24): `nb init` makes a notebook.
- `nb show` / `nb edit` are aliases: `nb open -s` and `nb open --no-prompt`; `nb open` with no
  argument opens today's daily.
- `nb notebooks remove` is now `nb notebooks forget` (it unregisters; `nb remove` drops a member).
- `nb history` follows the context notebook like `nb last`, `--all` for every notebook.
- Due dates (2026-11-24): a note's `@due()` must be a real date (`YYYY-MM-DD`, optionally
  `HH:MM`). `@due(friday)` in a file is plain text, since a relative word would drift as the note
  ages. The add paths (`nb todo add`, tray, phone, MCP) write relative input as the date it means
  then, the next such day (`resolve_due_input`). The indexer no longer rewrites files: it used to
  normalize relative dates in place, backward, which turned a captured "friday" into last Friday.
  "next monday" said on a Monday now means a week out.
