# Migrating from 0.8

1.0 changed the layout, the config and many commands, and there is no automatic migration. The
idea is to start a clean home base and bring over only what's still active. Your old notes are
markdown files, so nothing is lost: they stay readable as they are.

## What changed

- **Notebooks live anywhere**, as directories with a `.nb.toml` (`nb init`). `nb link` became
  `nb add`, and `nb notebooks create` became `nb init`.
- **Dailies are per notebook and flat**: `<notebook>/daily/YYYY-MM-DD.md`. Week folders, year
  folders and weekly mode are gone.
- **Todos are scoped** to where you are, with the general list first; `todo_exclude` is gone.
- **`@due()` needs a real date** in a note. Relative dates still work when adding a todo.
- **Search is full-text only**: no embeddings, no Ollama.
- **Anthropic is the only AI provider**, used by `nb summarize`, meeting notes and bookmark
  summaries. The other AI commands are gone; an agent over MCP covers them.
- **Removed**: the web viewer, the daemon, `nb git`, `nb stream`, `nb links` and
  `nb backlinks`, `nb cp`, graph and stats, sharing and teams, templates, export, attachments,
  aliases and pinned notes, `nb todo review/cp/all-done/completed`.
- **Renamed**: `nb notebooks remove` is `nb notebooks forget`; `nb show` and `nb edit` are
  `nb open -s` and `nb open --no-prompt` (both names still work); `nb yesterday` is `nb y`.
- **MCP**: `recall` is now `search` and `read_note` is `read`, there are many more tools, and
  the default profile is `full`.

## Moving over

1. **Install 1.0**, then rename the old home base so the new one can take its place:
   `~/notes` to `~/notes-0.8`. Do it in that order, because 0.8 would recreate `~/notes` the
   next time it ran.
2. **Start the new home base** with `nb today`, and copy `.nb/.env` from the old one (API keys).
   `nb config api-keys` checks them.
3. **For each active project**:
   - If it already lives in a repository or folder, `cd` there and run `nb init`. `nb add` the
     outside files it should include.
   - If it lived under the old `~/notes/<name>`, copy the folder to where it belongs now (or into
     the new `~/notes`), then `nb init` in it.
   - Copy the recent dailies you want into `<notebook>/daily/`. The file names are already
     `YYYY-MM-DD.md`; only the folders change.
4. **The general list**: copy the open items from the old `todo.md`, or start empty and let
   `nb todo triage` sort what arrives.
5. **Recordings** can stay behind. Their transcripts are notes; copy the ones a project needs.
6. **Integrations**:
   - Claude Code: remove any old `nb` or memory server entry, then
     `claude mcp add -s user nb -- nb-mcp`.
   - The tray app: restart it (`nb quickcapture install` again if it starts at login).
   - Shell completion: regenerate it with `nb completion`.
   - Raindrop and phone capture move with the `.env`. (`nb inbox history` starts empty.)
7. Run `nb index`, then look around: `nb notebooks`, `nb todo --all`, a search for something
   you know is there.

## Going back

Reinstall the 0.8 wheel (`uv tool install --force "nb_cli-0.8.2-py3-none-any.whl[all]"`) and
rename `~/notes-0.8` back to `~/notes`.
