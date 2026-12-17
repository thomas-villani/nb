# The nb manual

`nb` keeps notes and todos as plain markdown files and works from the terminal. Everything
is scoped to the project you're in: run `nb` inside a notebook's directory and every command
applies there, with `-n` to point somewhere else.

You're reading this with `nb help`. Use the outline on the left to jump between pages (Tab
moves between panels, `?` lists the keys). `nb help todos` opens a single page, and
`nb help todos | less` prints its markdown.

## Pages

- [Getting started](getting-started.md): install, your first notebook, your first day
- [Notebooks](notebooks.md): what a notebook is, sections, adding files, which notebook a
  command uses
- [Dailies](dailies.md): `nb today`, `nb log`, `nb week`, and the todos still open from
  earlier days
- [Todos](todos.md): the syntax, what `nb todo` shows where, adding, moving, triage
- [Notes](notes.md): creating, opening, finding and moving notes
- [Search](search.md): ranked full-text search and grep
- [Meetings](meetings.md): recording, transcripts, meeting notes
- [Capture](capture.md): from your phone, the Windows tray, the web, Raindrop
- [Sync](sync.md): the same notes on several devices, through git
- [Agents (MCP)](agents.md): Claude Code and other agents working with your notes
- [AI](ai.md): summaries
- [Configuration](configuration.md): the config file, API keys, where things live
- [Migrating from 0.8](migrating.md): moving from the old layout
- [Command reference](commands.md): every command and option

## Three ideas

1. **Markdown is the source of truth.** Notes are files you can edit with anything, keep in
   git, or read without `nb`. The index in `.nb/` is a cache; `nb index --force` rebuilds it.
2. **Notebooks live where the work is.** A notebook is any directory with a `.nb.toml`, such as
   a code repo, a client folder or a research directory. `nb init` makes one.
3. **Context comes from where you are.** Commands use the notebook (and section) of the
   current directory, then the default notebook. Global views are opt-in (`--all`).
