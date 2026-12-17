# `nb sync`: notes on several devices through git

Agreed 2026-12-17. Replaces the old `nb git` (cut in 1.0), which wrapped git in eight subcommands
and committed from inside each note operation, so it missed every edit made outside `nb`.

## One command

`nb sync` commits what changed, fetches, merges, pushes, and refreshes the index.
`nb sync init <url>` sets a device up, the first or the next one. `nb sync --dry-run` shows what
would be synced and what is left out. Anything else is plain `git` in `notes_root`.

It runs the system `git` (2.38 or later, for `merge-tree --write-tree`), so credentials are the
user's own. No GitPython.

## What is synced

Home base also holds data dumps, recordings and built files (11 GB, of which a few hundred MB
is text), so files are opted in, never `git add -A`:

- **By type**: markdown, plain text, common source and config extensions, text data (JSON, CSV, HTML,
  XML, SVG, BibTeX; it compresses about 8:1), lockfiles, and a few files by name (`Makefile`), up to
  10 MB each.
- **Exceptions**: `sync = ["My Library.bib", "!drafts/*.txt"]` in a notebook's `.nb.toml`,
  gitignore syntax, last match wins. A match adds a file whatever its type or size; `!` leaves it out.
- **Never**: hidden folders (`.nb` with its keys, index and recordings), dependency and build
  folders, virtualenvs, nested git repositories, `.env` and key files, files over 100 MB (GitHub's
  limit), and whatever `.gitignore`, `.nbignore` or the manifest's `ignore` excludes.
- **Once synced, a file stays synced** until it is deleted. Dropping it because a rule changed
  would delete it on the other devices.

Changed files are checked for things that look like API keys before they are committed. A hit stops
the sync; `--allow-secrets` continues after a false alarm.

`.git/info/exclude` holds `*`, so a stray `git add -A` in home base can't pick up the rest. Git
treats excluded files as expendable in a merge, so `nb sync` first checks that no incoming file
would replace a different, unsynced one.

## Merging

- `todo.md` and dailies use git's `union` driver: both sides' lines are kept. A todo completed on
  one device next to a line added on the other can come out twice; the files changed on both sides
  are listed so it gets noticed.
- Any other conflict stops the sync before a single file is touched (`git merge-tree` works in
  the object database). The local commit stays, the files are listed, and the user merges with git.
- Offline, the commit is kept and the next sync sends it.
- Line endings are normalized to LF, so an editor writing CRLF can't make a whole file conflict.

The merge rules live in `.git/info/attributes`, rewritten on every sync, so they don't depend on
a file in the repository.

## Notebooks

The registry (`config.yaml`) stays local: it has paths and device settings. Instead, `nb sync`
writes the missing `.nb.toml` of registered notebooks under home base, and registers notebooks
whose manifest arrives from another device.

Not synced: notebooks outside home base and reference members (only the reference travels), and
the state tables in the index (clip history, note views), which are per device.

## Later

Automatic syncing, once the manual command has proved itself: a throttled pull at the start of
`nb today` / `nb todo` (like `maybe_pull` in `nb/phone`), and a periodic sync from the tray app.
