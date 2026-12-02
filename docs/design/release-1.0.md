# Releasing the simplification as 1.0

Status: plan, 2026-11-24. Covers the version, the docs overhaul, and moving from the installed
0.8.2 to the new layout. The design itself is in `docs/design/simplification.md`.

## Version: 1.0.0

The `simplify` branch breaks almost everything a 0.8 user touches: the daily layout, config keys,
commands (around twenty cut), search (no embeddings), the MCP tool names (`recall` -> `search`,
`read_note` -> `read`) and its default profile. That is a major version. Since the project is
pre-1.0, the jump to 1.0.0 also says what is true: this is the design we intend to keep.

- 0.8.2 stays the last of the old line. No `0.8.x` maintenance branch: the old notes stay plain
  markdown, readable without `nb`, and the 0.8.2 wheel in `dist/` reinstalls it if needed.
- Release candidates (decided 2026-12-02, while the repo is private): the first 1.0.0 build is
  rc1 (tag `v1.0.0rc1`; its wheel and `nb --version` say 1.0.0), then rc2 and so on from daily
  use. Name the version explicitly: `bump-my-version bump --new-version 1.0.0rc3`, and 1.0.0
  for the release. Building 1.0.0 overwrites rc1's wheel in `dist/`.
- Merge `simplify` into `main` with `--no-ff`, so the stage commits stay readable in history.

### Release steps

1. ~~Finish "Before 1.0" below.~~ The rest of the checklist continues in daily use.
2. (Done 2026-12-02.) The CHANGELOG entry: a short "what changed" summary, **Breaking**
   (layout, config, the cut commands, MCP names and profile default), **New** (notebooks
   anywhere, context, scoped todos, triage, `nb week`, phone capture, the MCP tool set, the
   recording screen), and a pointer to the migration notes. The 0.8.0–0.8.2 entries are missing
   too; fill them in briefly from `git log v0.7.0..v0.8.2`.
3. (Done.) Drop the "In progress" block from CLAUDE.md, the `nb-daemon` mentions, and the stale
   `localvectordb` entry in `[tool.uv.sources]`.
4. `bump-my-version bump --new-version 1.0.0` (commits and tags `v1.0.0`). It doesn't touch `uv.lock`:
   bump with `--no-commit --no-tag`, run `uv lock`, then commit and tag.
5. `git checkout main && git merge --no-ff simplify`, push `main` and the tag.
6. `uv build`, then the cutover in "Migration" below.

Don't run `uv build` before the bump: at 0.8.2 it overwrites the rollback wheel in `dist/`
(it happened once, 2026-11-25; the wheel was rebuilt from the `v0.8.2` tag).

### Before 1.0

- ~~The `@due` date bug~~, ~~`nb notebooks create/merge`~~, ~~`nb history` scoping~~: done
  2026-11-24 (see "Resolved" in `simplification.md`).
- ~~A last audit of the command set~~: done 2026-11-24.
- ~~`nb help` opening a browser~~: it reads the manual in the terminal now.
- Run the rest of `test-checklist.md`, including MCP from Claude Code.
- ~~Re-measure the startup times~~: 2026-12-02, `nb --version` ~145 ms, `nb todo --help` ~290 ms.

## Docs overhaul (done 2026-11-25)

The 0.8 docs (about 2,150 lines of README, 9,000 of Sphinx, a 1,460-line TECHNICAL-OVERVIEW)
were mostly about cut features. What replaced them:

- `README.md`: rewritten, about 270 lines.
- **The manual is markdown in `nb/docs/`**, shipped in the wheel. `nb help` reads it in the
  terminal with all2md's viewer (`nb/cli/manual.py`): the pages joined into one document, so
  links between pages are jumps and the outline lists every page; `nb help todos` shows one page;
  piped, it prints the markdown. The browser-based `nb help` is gone.
- **`nb/docs/commands.md` is generated** from the Click help (`python -m nb.cli.docs_ref`), and
  `tests/test_docs.py` fails when it's stale, when a page is missing from `manual.PAGES` or the
  mkdocs nav, or when a link between pages doesn't land.
- **mkdocs** (`mkdocs.yml`, the `docs` extra) builds a site from the same folder; publishing is
  on the roadmap. `mkdocs build --strict` is clean.
- Sphinx (`docs/source`, `generate_examples.py`), TECHNICAL-OVERVIEW.md are deleted; CLAUDE.md
  is the developer reference. The design records moved to `docs/design/`, and the 0.8 brainstorm
  roadmap to `docs/design/roadmap-0.8-brainstorm.md`; `roadmap.md` is now the short list.
- Dependencies: all2md >= 1.19 (with `tui`, for the viewer), rich >= 15 (all2md's viewer needs
  its `markdown.table.border` style, though all2md declares `rich>=14.2`), fastmcp >= 3.4.10
  (all2md's floor; the lock has 4.2.6, checked over stdio).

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
