# Releasing the simplification as 1.0

Status: plan, 2026-11-24. Covers the version, the docs overhaul, and moving from the installed
0.8.2 to the new layout. The design itself is in `docs/simplification.md`.

## Version: 1.0.0

The `simplify` branch breaks almost everything a 0.8 user touches: the daily layout, config keys,
commands (around twenty cut), search (no embeddings), the MCP tool names (`recall` -> `search`,
`read_note` -> `read`) and its default profile. That is a major version. Since the project is
pre-1.0, the jump to 1.0.0 also says what is true: this is the design we intend to keep.

- 0.8.2 stays the last of the old line. No `0.8.x` maintenance branch: the old notes stay plain
  markdown, readable without `nb`, and the 0.8.2 wheel in `dist/` reinstalls it if needed.
- No release candidates. The trial (`~/notes-trial` with the venv's `nb`) is the pre-release.
  `bump-my-version`'s `parse` doesn't handle `rc` suffixes anyway.
- Merge `simplify` into `main` with `--no-ff`, so the stage commits stay readable in history.

### Release steps

1. Finish "Before 1.0" below.
2. Docs (next section), then the CHANGELOG entry: a short "what changed" summary, **Breaking**
   (layout, config, the cut commands, MCP names and profile default), **New** (notebooks
   anywhere, context, scoped todos, triage, `nb week`, phone capture, the MCP tool set, the
   recording screen), and a pointer to the migration notes. The 0.8.0–0.8.2 entries are missing
   too; fill them in briefly from `git log v0.7.0..v0.8.2`.
3. Drop the "In progress" block from CLAUDE.md, the `nb-daemon` mentions, and the stale
   `localvectordb` entry in `[tool.uv.sources]`.
4. `bump-my-version bump major` (0.8.2 -> 1.0.0; commits and tags `v1.0.0`). Note that it
   rewrites `docs/source/conf.py` too.
5. `git checkout main && git merge --no-ff simplify`, push `main` and the tag.
6. `uv build`, then the cutover in "Migration" below.

### Before 1.0

- The date bug: a bare weekday in `@due(friday)` resolves to the past Friday, and "next
  monday" on a Monday gives today. It surfaced through phone capture, so it'll bite daily.
- Decide `nb notebooks create/merge` (recommend: `create` goes, `nb init` replaces it; `merge`
  goes too unless you use it) and scope `nb history` to the context notebook. The docs should
  describe the final command set, so this comes first.
- Run the rest of `test-checklist.md`, including MCP from Claude Code.
- Re-measure the startup times in "Performance" for the release notes.

## Docs overhaul

The docs still describe 0.8: about 2,150 lines of README, 9,000 of Sphinx, plus a 1,460-line
TECHNICAL-OVERVIEW. Most of it is about cut features. The aim is less, and harder to let go stale.

| File | Plan |
|---|---|
| `README.md` | Rewrite to roughly 300 lines: what nb is, install, the model (home base, notebooks anywhere, context from the cwd), a day with it (today/todo/triage/week), search and open, meetings, phone capture, MCP, config and API keys. Link to the docs for the rest. |
| `docs/source/commands/*.rst` | Generate the command reference from the Click help with `sphinx-click`, one page per group, so it can't drift from the code. The hand-written pages become short guides around it. |
| `daemon.rst`, `sharing.rst` | Delete (cut features). |
| `ai.rst` | Shrink to `nb summarize` and meeting summaries. |
| `management.rst` | Becomes "Notebooks": `init`, `add`, `remove`, members, `.nb.toml`, context resolution. |
| `inbox.rst` | Raindrop plus phone capture (fold in `nb/phone/README.md`'s user parts). |
| `mcp.rst` | Rewrite: setup in Claude Code / Desktop, scoping, the tools, profiles, the log. |
| `git.rst`, `recording.rst`, `search.rst`, `todos.rst`, `notes.rst` | Rewrite against the new behavior. |
| `reference/*.rst` | Check config keys against `Config` (drop `date_based`, `todo_exclude`, embeddings, web, daemon); note format and todo syntax mostly stand. |
| `best-practices.rst` | Becomes "Workflows": a notebook in a code repo, meetings, capture from the phone, working with an agent. |
| `docs/generate_examples.py` | Drop the kanban and stats renders (cut), regenerate the rest. |
| `TECHNICAL-OVERVIEW.md` | Delete. Move what's still true into a short `docs/source/architecture.rst`; CLAUDE.md covers the rest for development. |
| `roadmap.md` | Trim to what's still wanted, and move the "Later" list from `simplification.md` into it. |
| `docs/simplification.md` | Freeze as the design record (move it to `docs/design/`). |

Order: README first (it's what you and anyone else reads), then the Sphinx restructure, then the
reference pages. Building the Sphinx docs with warnings as errors (`-W`) catches dead references
to removed pages.

Hosting: nothing publishes the Sphinx docs today (no Read the Docs config, no CI). Decide
whether 1.0 should, or whether the README plus a local `make html` is enough.

## Migration (moving your notes)

There's no automatic migration, by design. You bring over only what's still active, and the old
tree stays as an archive.

### Plan

1. **Keep the old tree as is, renamed.** After installing 1.0, rename `~/notes` to
   `~/notes-0.8`. The new root then lives at the default `~/notes`, so nothing needs
   `NB_NOTES_ROOT` (the tray app and Claude Code's MCP entry start without your shell's
   env). Install first, because the 0.8.2 `nb` would recreate `~/notes` the next
   time it runs.
2. **Start the new root.** Either start fresh (`nb today` creates it) or promote
   `~/notes-trial` if its contents are worth keeping. Start fresh unless you've
   been using the trial for real.
3. **Bring over the secrets.** Copy `.nb/.env` (API keys; the phone capture URL and token are in
   the trial's `.nb/.env`). Run `nb config api-keys` to check.
4. **Project notebooks.** For each active one:
   - It already lives in a repo or folder: `cd` there and run `nb init`. Its markdown is native
     at once; `nb add` the outside files it should include.
   - It lived under `~/notes/<name>`: copy (don't move) the folder into the new root or wherever
     it belongs now, then `nb init` in it.
   - Its dailies used the old nested layout (`daily/2026/Nov18-Nov24/...`): copy only the
     recent ones you want, flat, into `<notebook>/daily/`. File names are already
     `YYYY-MM-DD.md`. A short script can do it per notebook if there are many; probably not
     worth adding to `nb`.
5. **The general todo list.** Copy the open items from the old `~/notes/todo.md` into the new
   one, or start empty and let `nb todo triage` sort what comes in.
6. **Recordings.** Leave them. The transcripts are notes; copy a note if a project needs it.
7. **Re-point the integrations.**
   - Claude Code: `claude mcp remove` the trial entry, then `claude mcp add -s user nb -- nb-mcp`.
     Check for any old `nb-memory` or similar entry from 0.8.
   - Tray app: restart it (`nb quickcapture`), and check its startup entry points at the
     new `nb`.
   - Shell completion: regenerate with `nb completion`.
   - Raindrop: nothing to move. The clip history (`inbox_items`) stays in the old index, so
     `nb inbox history` starts empty.
   - Phone: nothing to move as long as the `.env` comes along. The Worker doesn't care which
     root pulls.
8. **Reindex** (`nb index`) and look around: `nb notebooks`, `nb todo --all`, `nb search` for
   something you know is there.

### Rollback

`uv tool install --force "dist/nb_cli-0.8.2-py3-none-any.whl[all]"` (with the `wheels/`
localvectordb and wijjit wheels, as now), then rename `~/notes-0.8` back. Keep that wheel and
those two wheels around until 1.0 has run for a few weeks.

### Install

1.0 installs the same way as now, from the built wheel:

```
uv build
uv tool install --force "dist/nb_cli-1.0.0-py3-none-any.whl[all]"
```

The `nb-daemon` entry point disappears, and localvectordb is no longer needed. wijjit now
comes from PyPI.
