# Command reference

Every command and option, as `nb <command> --help` prints it. This page is generated
from the code (`python -m nb.cli.docs_ref`); the other pages explain how the pieces fit.


Commands:

- [`nb add`](#nb-add)
- [`nb clip`](#nb-clip)
- [`nb completion`](#nb-completion)
- [`nb config`](#nb-config)
- [`nb config api-keys`](#nb-config-api-keys)
- [`nb config edit`](#nb-config-edit)
- [`nb config get`](#nb-config-get)
- [`nb config list`](#nb-config-list)
- [`nb config set`](#nb-config-set)
- [`nb delete`](#nb-delete)
- [`nb grep`](#nb-grep)
- [`nb help`](#nb-help)
- [`nb history`](#nb-history)
- [`nb inbox`](#nb-inbox)
- [`nb inbox clear`](#nb-inbox-clear)
- [`nb inbox history`](#nb-inbox-history)
- [`nb inbox list`](#nb-inbox-list)
- [`nb inbox pull`](#nb-inbox-pull)
- [`nb inbox sync`](#nb-inbox-sync)
- [`nb index`](#nb-index)
- [`nb init`](#nb-init)
- [`nb last`](#nb-last)
- [`nb list`](#nb-list)
- [`nb log`](#nb-log)
- [`nb mcp`](#nb-mcp)
- [`nb mcp log`](#nb-mcp-log)
- [`nb mcp print-config`](#nb-mcp-print-config)
- [`nb mv`](#nb-mv)
- [`nb new`](#nb-new)
- [`nb notebooks`](#nb-notebooks)
- [`nb notebooks forget`](#nb-notebooks-forget)
- [`nb open`](#nb-open)
- [`nb phone`](#nb-phone)
- [`nb phone deploy`](#nb-phone-deploy)
- [`nb phone link`](#nb-phone-link)
- [`nb phone pull`](#nb-phone-pull)
- [`nb phone status`](#nb-phone-status)
- [`nb quickcapture`](#nb-quickcapture)
- [`nb quickcapture install`](#nb-quickcapture-install)
- [`nb quickcapture status`](#nb-quickcapture-status)
- [`nb quickcapture uninstall`](#nb-quickcapture-uninstall)
- [`nb record`](#nb-record)
- [`nb record devices`](#nb-record-devices)
- [`nb record list`](#nb-record-list)
- [`nb record purge`](#nb-record-purge)
- [`nb record recover`](#nb-record-recover)
- [`nb record start`](#nb-record-start)
- [`nb record stop`](#nb-record-stop)
- [`nb record test`](#nb-record-test)
- [`nb record transcribe`](#nb-record-transcribe)
- [`nb remove`](#nb-remove)
- [`nb search`](#nb-search)
- [`nb summarize`](#nb-summarize)
- [`nb sync`](#nb-sync)
- [`nb sync init`](#nb-sync-init)
- [`nb tags`](#nb-tags)
- [`nb today`](#nb-today)
- [`nb todo`](#nb-todo)
- [`nb todo add`](#nb-todo-add)
- [`nb todo delete`](#nb-todo-delete)
- [`nb todo done`](#nb-todo-done)
- [`nb todo due`](#nb-todo-due)
- [`nb todo edit`](#nb-todo-edit)
- [`nb todo mv`](#nb-todo-mv)
- [`nb todo pause`](#nb-todo-pause)
- [`nb todo show`](#nb-todo-show)
- [`nb todo start`](#nb-todo-start)
- [`nb todo triage`](#nb-todo-triage)
- [`nb todo undone`](#nb-todo-undone)
- [`nb transcribe`](#nb-transcribe)
- [`nb week`](#nb-week)
- [`nb where`](#nb-where)

## nb

```text
Usage: nb [OPTIONS] COMMAND [ARGS]...

  A plaintext-first note-taking and todo management CLI.

  Run 'nb' without arguments to open today's daily note. Use -s to print the note to
  console instead. Use -n to specify a notebook for the default action.

Options:
  --version            Show the version and exit.
  -A, --about
  -s, --show           Print note to console instead of opening editor
  -n, --notebook TEXT  Notebook for default today action
  --help               Show this message and exit.

Commands:
  add           Add files or directories to a notebook.
  clip          Clip content from URL or file to a note.
  completion    Generate shell completion script.
  config        Manage configuration settings.
  delete        Delete a note from the filesystem and database.
  grep          Search notes with regex pattern matching.
  help          Read the manual in the terminal (TOPIC: one page, e.g.
  history       Show recently modified notes.
  inbox         Manage inbox items from Raindrop.io.
  index         Rebuild the notes and todos index.
  init          Make the current directory a notebook.
  last          Open the most recently modified (or viewed) note.
  list          List notes.
  log           Append to a note with a timestamp (defaults to today's daily note).
  mcp           The MCP server: your notes, todos and meetings for Claude Code,...
  mv            Move a note to a new location.
  new           Create a new note in the current notebook.
  notebooks     List the registered notebooks (`nb init` adds one, `forget`...
  open          Open a note by date or name (today's daily when omitted).
  phone         Capture todos, notes and links from your phone.
  quickcapture  Global quick-capture tray app (Windows).
  record        Record meetings and transcribe audio.
  remove        Remove a member added with `nb add` (by name or path).
  search        Full-text search over notes, ranked by relevance (BM25).
  summarize     Summarize notes with AI.
  sync          Sync your notes with your other devices, through a git repository.
  tags          List all tags with usage counts.
  today         Open today's daily note.
  todo          Manage todos.
  transcribe    Transcribe an audio or video file using Deepgram.
  week          Show this week's dailies, oldest first.
  where         Print the full path to a notebook, note, or alias.
```

## nb add

```text
Usage: nb add [OPTIONS] PATHS...

  Add files or directories to a notebook.

  By default the file stays where it is and is recorded in the notebook's .nb.toml (a
  reference); --copy puts a copy in the notebook directory instead. Non-markdown files
  (PDF, DOCX, PPTX, HTML, ...) are converted to text for search; the original is never
  modified. Directories contribute their markdown files.

  Examples:
    nb add ~/repos/vizier/TODO.md -s vizier
    nb add ~/papers/attention.pdf -n research
    nb add ~/Downloads/spec.docx --copy
    nb add ~/repos/vizier/docs -n python-projects/vizier

  To append text to a note, use: nb log --plain "text"

Options:
  -n, --notebook TEXT  Target notebook[/section] (default: the current directory's
                       notebook)
  -s, --section TEXT   Section to file it under
  -c, --copy           Copy into the notebook instead of referencing it
  -a, --alias TEXT     Short name for the member (single path only)
  --no-recursive       For directories, don't include subdirectories
  --no-sync            Don't write todo completions back to the source
  --help               Show this message and exit.
```

## nb clip

```text
Usage: nb clip [OPTIONS] SOURCE

  Clip content from URL or file to a note.

  Fetches content from URL or converts local file to markdown and saves as a note. By
  default appends to today's daily note.

  Supported file types: PDF, DOCX, DOC, PPTX, XLSX, ODT, EPUB, RTF, HTML, and more.

  Examples:
    nb clip https://example.com/article
    nb clip https://example.com/article -n bookmarks
    nb clip https://example.com/article --to projects/research.md
    nb clip https://example.com/article --tag research --tag python
    nb clip https://example.com/article --section "Installation"
    nb clip ~/Documents/report.pdf
    nb clip ./meeting-notes.docx -n work
    nb clip presentation.pptx --title "Q4 Presentation"

Options:
  -n, --notebook TEXT  Create a new note in this notebook[/section] (default: append to
                       today's daily)
  --to TEXT            Append to specific note (path, alias, or notebook/note)
  -t, --tag TEXT       Additional tags (repeatable)
  -s, --section TEXT   Extract only this section from the page (supports wildcards)
  -T, --title TEXT     Custom title (overrides extracted title)
  --no-domain-tag      Don't auto-tag with source domain
  --help               Show this message and exit.
```

## nb completion

```text
Usage: nb completion [OPTIONS]

  Generate shell completion script.

  Generates completion scripts for both 'nb' and 'nbt' commands.

  For PowerShell, add this to your $PROFILE:
      nb completion | Out-String | Invoke-Expression

  Or save to a file and source it:
      nb completion > ~/.nb-completion.ps1
      . ~/.nb-completion.ps1

  For Bash, add to ~/.bashrc:
      eval "$(nb completion -s bash)"

  For Zsh, add to ~/.zshrc:
      eval "$(nb completion -s zsh)"

  For Fish, add to ~/.config/fish/completions/nb.fish:
      nb completion -s fish > ~/.config/fish/completions/nb.fish

Options:
  -s, --shell [powershell|bash|zsh|fish]
                                  Shell to generate completion for
  --help                          Show this message and exit.
```

## nb config

```text
Usage: nb config [OPTIONS] COMMAND [ARGS]...

  Manage configuration settings.

  When called without a subcommand, opens the config file in the editor.

  Subcommands:
    get <key>           Get a configuration value
    set <key> <value>   Set a configuration value
    list                List all configurable settings
    api-keys            Show detected API keys (masked)

  Examples:
    nb config              # Open config file in editor
    nb config get editor   # Show current editor setting
    nb config set editor code  # Set editor to 'code'
    nb config list         # Show all configurable settings
    nb config api-keys     # Show which API keys are detected

Options:
  --help  Show this message and exit.

Commands:
  api-keys  Show detected API keys and their sources.
  edit      Open the config file in your editor.
  get       Get a configuration value.
  list      List all configurable settings.
  set       Set a configuration value.
```

## nb config api-keys

```text
Usage: nb config api-keys [OPTIONS]

  Show detected API keys and their sources.

  API keys are loaded from environment variables (never from config.yaml).

  Priority order (first found wins):
    1. Shell environment variables
    2. Custom env_file (if configured)
    3. Default .nb/.env file

  Supported API keys:
    ANTHROPIC_API_KEY   - For AI summaries (meeting notes, nb summarize)
    DEEPGRAM_API_KEY    - For audio transcription
    RAINDROP_API_KEY    - For inbox/bookmark integration

Options:
  --help  Show this message and exit.
```

## nb config edit

```text
Usage: nb config edit [OPTIONS]

  Open the config file in your editor.

  Same as running 'nb config' without a subcommand.

Options:
  --help  Show this message and exit.
```

## nb config get

```text
Usage: nb config get [OPTIONS] KEY

  Get a configuration value.

  Common keys:
    editor, date_format, time_format, week_start_day
    search.recency_decay_days
    todo.default_sort, todo.inbox_file
    clip.auto_tag_domain, clip.timeout

  Notebook-specific keys (notebook.<name>.<setting>):
    color, icon

  Run 'nb config list' for the full set of configurable settings.

Options:
  --help  Show this message and exit.
```

## nb config list

```text
Usage: nb config list [OPTIONS]

  List all configurable settings.

Options:
  --help  Show this message and exit.
```

## nb config set

```text
Usage: nb config set [OPTIONS] KEY VALUE

  Set a configuration value.

  Common keys:
    editor, date_format, time_format, week_start_day
    search.recency_decay_days
    todo.default_sort, todo.inbox_file
    clip.auto_tag_domain, clip.timeout

  Notebook-specific keys (notebook.<name>.<setting>):
    color, icon

  Examples:
    nb config set editor code
    nb config set notebook.work.color blue
    nb config set notebook.projects.icon wrench

  Run 'nb config list' for the full set of configurable settings.

Options:
  --help  Show this message and exit.
```

## nb delete

```text
Usage: nb delete [OPTIONS] NOTE_REF

  Delete a note from the filesystem and database.

  NOTE_REF can be a note path, name, alias, or date (for daily notes). Use --notebook/-n
  to specify which notebook the note is in.

  This will also delete all todos from that note.

  Files added with `nb add` are not deleted: `nb remove` drops them from the notebook.

  Examples:
    nb delete friday                 # Delete Friday's daily note
    nb delete myproject -n work      # Delete work/myproject.md
    nb delete work/myproject         # Delete using notebook/note format
    nb delete friday -f              # Skip confirmation

Options:
  -n, --notebook TEXT  Notebook containing the note
  -f, --force          Skip confirmation
  --help               Show this message and exit.
```

## nb grep

```text
Usage: nb grep [OPTIONS] PATTERN

  Search notes with regex pattern matching.

  Unlike 'search', this performs raw regex matching on the files. Useful for finding
  exact strings, code snippets, or patterns. Scoped like 'search': the current
  directory's notebook unless -n or --all.

  Examples:
      nb grep "TODO.*urgent"
      nb grep "def\s+\w+" -C 5
      nb grep "API_KEY" --case-sensitive
      nb grep "config" -n nbcli
      nb grep "setup" --note features

Options:
  -C, --context INTEGER           Context lines
  -i, --ignore-case / --case-sensitive
                                  Case sensitivity
  -n, --notebook TEXT             Notebook[/section] to search (default: the current
                                  directory's)
  -a, --all                       Search every notebook, not just the current
                                  directory's
  -N, --note TEXT                 Filter by specific note (path or alias)
  -S, --section TEXT              Filter by path section/subdirectory (repeatable)
  -xs, --exclude-section TEXT     Exclude notes from this section (repeatable)
  -l, --files-only                Only output file paths with matches (no content)
  --help                          Show this message and exit.
```

## nb help

```text
Usage: nb help [OPTIONS] [TOPIC]

  Read the manual in the terminal (TOPIC: one page, e.g. todos).

  Pages: getting-started, notebooks, dailies, todos, notes, search, meetings,
  capture, sync, agents, ai, configuration, migrating, commands.

  Examples:
    nb help                # the whole manual, with an outline to jump around
    nb help todos          # one page
    nb help todos | less   # piped: the markdown itself

Options:
  --help  Show this message and exit.
```

## nb history

```text
Usage: nb history [OPTIONS]

  Show recently modified notes.

  Displays a list of recently modified notes with timestamps. Inside a notebook (or a
  member's directory) it shows only that notebook; elsewhere, and with --all, every
  notebook. Each entry is numbered so you can open one with --open. Use --viewed to see
  view history instead. Use --group to organize entries by notebook. Use --copy to copy
  the list to clipboard.

  Examples:
    nb history             # Show last 10 modified notes
    nb history --viewed    # Show view history instead
    nb history --open 2    # Open the 2nd note in history list
    nb history -l 50       # Show last 50 notes
    nb history -o 10       # Skip first 10, show next 10
    nb history -n work     # Show recently modified notes in 'work' notebook
    nb history --all       # Every notebook, wherever you are
    nb history -F          # Show full paths instead of filenames
    nb history -g          # Group entries by notebook
    nb history -C          # Copy history list to clipboard

Options:
  -l, --limit INTEGER   Number of entries to show
  -o, --offset INTEGER  Skip first N entries
  -n, --notebook TEXT   Notebook (default: the current directory's)
  -a, --all             Across every notebook
  -F, --full            Show full paths instead of filenames
  -g, --group           Group entries by notebook
  --open INTEGER        Open note at index N from history
  -v, --viewed          Show view history instead of modification history
  -C, --copy            Copy history list to clipboard
  --help                Show this message and exit.
```

## nb inbox

```text
Usage: nb inbox [OPTIONS] COMMAND [ARGS]...

  Manage inbox items from Raindrop.io.

  Pull bookmarks from your Raindrop collections and clip them as notes. Supports
  multiple collections mapped to different notebooks.

  Setup:
    1. Get a Raindrop API token from https://app.raindrop.io/settings/integrations
    2. Set RAINDROP_API_KEY environment variable
    3. Configure collections in config.yaml (or use default "nb-inbox")

  Examples:
    nb inbox list                    # Show pending items
    nb inbox pull                    # Interactive: clip from all collections
    nb inbox pull --auto             # Clip all to configured notebooks
    nb inbox pull -c research        # Only pull from 'research' collection
    nb inbox sync                    # Sync tag/note changes from Raindrop
    nb inbox clear                   # Drop what's pending without clipping

Options:
  --help  Show this message and exit.

Commands:
  clear    Drop what's pending from the list, without clipping it.
  history  Show history of clipped inbox items.
  list     List pending items in the Raindrop inbox.
  pull     Pull and clip items from Raindrop inbox.
  sync     Sync tag and note changes from Raindrop to local notes.
```

## nb inbox clear

```text
Usage: nb inbox clear [OPTIONS]

  Drop what's pending from the list, without clipping it.

  Marks every pending bookmark (in all configured collections, or just -c) as handled in
  nb, so `nb inbox list` and `nb inbox pull` no longer offer it. Nothing changes in
  Raindrop. Use --all on those commands to see cleared items again.

  Examples:
    nb inbox clear              # Clear everything pending (with confirmation)
    nb inbox clear -f           # Without confirmation
    nb inbox clear -l 10        # Only the 10 newest per collection
    nb inbox clear -c reading   # Only the 'reading' collection

Options:
  -c, --collection TEXT  Raindrop collection name
  -l, --limit INTEGER    Clear at most this many per collection, newest first
  -f, --force            Skip confirmation
  --help                 Show this message and exit.
```

## nb inbox history

```text
Usage: nb inbox history [OPTIONS]

  Show history of clipped inbox items.

  Lists items that have been previously processed from the inbox.

  Examples:
    nb inbox history              # Show last 20 clipped items
    nb inbox history -l 50        # Show last 50 items
    nb inbox history --include-skipped  # Include skipped items

Options:
  -l, --limit INTEGER  Maximum items to show
  --include-skipped    Include skipped items
  --help               Show this message and exit.
```

## nb inbox list

```text
Usage: nb inbox list [OPTIONS]

  List pending items in the Raindrop inbox.

  Shows bookmarks waiting to be clipped from your Raindrop collections (every configured
  one, or just -c). Already-clipped items are hidden by default (use --all to show
  them).

  Examples:
    nb inbox list              # Show up to 20 pending items
    nb inbox list -l 50        # Show up to 50 items
    nb inbox list -c reading   # List from 'reading' collection
    nb inbox list --all        # Include already-clipped items

Options:
  -l, --limit INTEGER    Maximum items to show
  -c, --collection TEXT  Raindrop collection name
  -a, --all              Include already clipped or cleared items
  --help                 Show this message and exit.
```

## nb inbox pull

```text
Usage: nb inbox pull [OPTIONS]

  Pull and clip items from Raindrop inbox.

  With multiple collections configured, processes ALL collections automatically. Use
  --collection to limit to a specific collection.

  By default runs interactively, prompting for each item. Already-clipped items are
  hidden by default (use --all to include them). Use --auto to clip all items without
  prompting.

  AI summaries are generated by default (configurable via inbox.auto_summarize). Use
  --no-ai to disable or --ai to force enable.

  Interactive mode commands:
    Enter     - Clip to default/specified notebook
    <name>    - Clip to different notebook
    s         - Skip for now (offered again next time)
    q         - Quit processing
    d         - Drop it for good (duplicate); Raindrop is unchanged
    ?         - Show help

  Examples:
    nb inbox pull                    # Interactive mode, all collections
    nb inbox pull --auto             # Clip all to configured notebooks
    nb inbox pull -n bookmarks       # Clip all to 'bookmarks' (override)
    nb inbox pull -c research        # Only process 'research' collection
    nb inbox pull -l 5               # Process only 5 items per collection
    nb inbox pull -t research        # Add #research tag to all
    nb inbox pull --all              # Include already-clipped items
    nb inbox pull --no-ai            # Disable AI summary generation

Options:
  -n, --notebook TEXT    Notebook to clip items to (overrides collection mapping)
  --auto                 Clip all items without prompting
  -a, --all              Include already clipped or cleared items
  -l, --limit INTEGER    Maximum items to process per collection
  -c, --collection TEXT  Specific Raindrop collection (default: all configured)
  -t, --tag TEXT         Additional tags (repeatable)
  --no-archive           Don't archive items after clipping
  --ai / --no-ai         Generate AI summary for clipped content (default: from config)
  --help                 Show this message and exit.
```

## nb inbox sync

```text
Usage: nb inbox sync [OPTIONS]

  Sync tag and note changes from Raindrop to local notes.

  Checks previously-clipped items for changes in Raindrop and updates the local notes
  accordingly:

  - Tag changes: Updates note frontmatter tags (preserves user-added tags) - Note
  changes: Updates the Raindrop note section in the note content

  Only syncs data that originally came from Raindrop. Tags you add locally to notes are
  preserved and not overwritten.

  Examples:
    nb inbox sync              # Sync up to 50 items
    nb inbox sync -l 100       # Sync up to 100 items
    nb inbox sync --dry-run    # Preview changes without applying

Options:
  -l, --limit INTEGER  Maximum items to sync
  --dry-run            Show what would be synced without making changes
  --help               Show this message and exit.
```

## nb index

```text
Usage: nb index [OPTIONS]

  Rebuild the notes and todos index.

  Incrementally indexes new and modified files. Use --force to reindex all files, or
  --rebuild to drop and recreate the database entirely.

  Examples:
    nb index               # Index new/changed files
    nb index --force       # Reindex all files
    nb index -n daily      # Only reindex the 'daily' notebook
    nb index --rebuild     # Drop database and reindex (fixes schema issues)

Options:
  -f, --force          Force reindex all files
  --rebuild            Drop and recreate the database
  -n, --notebook TEXT  Only reindex this notebook
  --help               Show this message and exit.
```

## nb init

```text
Usage: nb init [OPTIONS] [NAME]

  Make the current directory a notebook.

  Writes a .nb.toml manifest here and registers the notebook. NAME defaults to the
  directory name. Its markdown files are indexed, skipping hidden, build and
  .gitignore'd paths, so running this inside a code repository is fine.

  Examples:
    cd ~/repos/vizier && nb init
    nb init python-projects

Options:
  --help  Show this message and exit.
```

## nb last

```text
Usage: nb last [OPTIONS]

  Open the most recently modified (or viewed) note.

  Inside a notebook (or a member's directory) it looks only in that notebook; elsewhere,
  and with --all, in every notebook. Use --viewed to open the last viewed note instead
  of the last modified one.

  Examples:
    nb last                # Last modified note here (anywhere, outside a notebook)
    nb last -s             # Print it instead of opening the editor
    nb last -n work        # Last modified note in 'work'
    nb last --all          # Last modified note in any notebook
    nb last --viewed       # Last viewed note

Options:
  -s, --show           Print note to console instead of opening editor
  -n, --notebook TEXT  Notebook (default: the current directory's)
  -a, --all            Across every notebook
  --viewed             Use last viewed instead of last modified
  --help               Show this message and exit.
```

## nb list

```text
Usage: nb list [OPTIONS] [NOTEBOOK]

  List notes.

  NOTEBOOK is an optional notebook name to filter by. You can also use -n/--notebook.

  By default, shows the most recently modified notes grouped by notebook.

  Examples:
    nb list                  # List recently modified notes per notebook
    nb list work             # List notes in 'work' notebook
    nb list -n work          # Same as above (alternative syntax)
    nb list --all            # List all notes in all notebooks
    nb list --week           # List this week's daily notes
    nb list work --week      # List this week's notes in 'work' notebook
    nb list -l 10            # Show 10 notes per notebook

  With --details/-d, shows extra information: - Todo count (incomplete todos in the
  note) - Last modified time - Note date (from frontmatter)

Options:
  -n, --notebook TEXT          Filter by notebook (alternative to positional argument)
  -a, --all                    List all notes in all notebooks
  --week                       Show this week's notes
  --month                      Show this month's notes
  -F, --full                   Show full path to notes
  -d, --details                Show extra details (todo count, mtime, etc.)
  -S, --section TEXT           Filter by path section/subdirectory (repeatable)
  -xs, --exclude-section TEXT  Exclude notes from this section (repeatable)
  -T, --tree                   Display notes as a tree grouped by subdirectory sections
  -l, --limit INTEGER          Notes to show per notebook (default 5)
  --help                       Show this message and exit.
```

## nb log

```text
Usage: nb log [OPTIONS] [TEXT]

  Append to a note with a timestamp (defaults to today's daily note).

  The daily is the current notebook's (see `nb today`); -n picks another.

  Prepends a timestamp using configured date_format and time_format, unless --plain is
  given. Accepts text as an argument, from stdin (piped input), or from clipboard
  (--paste). All sources are combined if multiple are provided.

  Examples:
    nb log "Started working on feature X"              # Today's daily note
    nb log --plain "Quick thought"                     # No timestamp
    nb log "Status update" --note work/project         # Specific note

  Clipboard examples:
    nb log --paste                                     # Log clipboard to today's note
    nb log --paste --note work/project                 # Log clipboard to specific note

  Piping examples:
    git diff --stat | nb log --note work/changes      # Log git changes
    echo "Completed task" | nb log                     # Log via pipe

Options:
  -N, --note TEXT      Add to specific note (path, alias, or notebook/note format)
  -n, --notebook TEXT  Whose daily to append to (or where to find --note)
  -p, --paste          Read content from clipboard
  -P, --plain          Append as-is, without a timestamp
  --help               Show this message and exit.
```

## nb mcp

```text
Usage: nb mcp [OPTIONS] COMMAND [ARGS]...

  The MCP server: your notes, todos and meetings for Claude Code, Claude Desktop and
  other MCP clients.

  With no subcommand, serves over stdio (what an MCP client runs; `nb-mcp` is the same).
  Tools act on the notebook of the directory the server starts in, like the CLI, unless
  the agent names one.

  Setup:
    claude mcp add -s user nb -- nb-mcp   # Claude Code, every project
    nb mcp print-config                   # JSON for Claude Desktop and others
    nb mcp log                            # what agents wrote

Options:
  --profile [full|memory]  full (default): every tool; memory: read tools plus remember.
  --help                   Show this message and exit.

Commands:
  log           Show the MCP write audit log (.nb/mcp.log).
  print-config  Emit a ready-to-paste MCP client config block.
```

## nb mcp log

```text
Usage: nb mcp log [OPTIONS]

  Show the MCP write audit log (.nb/mcp.log).

Options:
  -n, --lines INTEGER  Number of recent lines to show.
  -f, --follow         Follow the log (Ctrl-C to stop).
  --help               Show this message and exit.
```

## nb mcp print-config

```text
Usage: nb mcp print-config [OPTIONS]

  Emit a ready-to-paste MCP client config block.

Options:
  --name TEXT              MCP server entry name.
  --profile [full|memory]  Bake a profile into the config (default: the configured one).
  --memory-notebook TEXT   Memory notebook to bake into the config (default: resolved
                           config).
  --client TEXT            Client label recorded in memory provenance (e.g. claude-
                           desktop).
  --help                   Show this message and exit.
```

## nb mv

```text
Usage: nb mv [OPTIONS] SOURCE_REF DEST_REF

  Move a note to a new location.

  SOURCE_REF and DEST_REF can be: - notebook/note format (e.g., work/project ->
  archive/project) - Just a note name with notebook context - A date (that day's daily)

  Moving a note will: - Move the file to the new location - Update the database index -
  Generate new todo IDs (since IDs include the file path)

  Examples:
    nb mv work/old-project archive/old-project
    nb mv daily/friday archive/2025-01-10
    nb mv myproject work/myproject        # Move myproject.md to work/
    nb mv work/draft work/final -f        # Overwrite if exists

Options:
  -f, --force  Overwrite destination if exists
  --help       Show this message and exit.
```

## nb new

```text
Usage: nb new [OPTIONS] [PATH]

  Create a new note in the current notebook.

  PATH is relative to the notebook (and section, when the current directory or -n names
  one); `.md` is added if missing. The notebook comes from -n, else the directory you're
  in, else the default notebook. A leading notebook name in PATH also works
  ("projects/roadmap").

  Without PATH, opens today's daily (as `nb today`).

  Examples:
    nb new ideas                    # ideas.md in the current notebook
    nb new meeting -n work/clients  # work/clients/meeting.md
    nb new projects/roadmap         # projects/roadmap.md

Options:
  -n, --notebook TEXT  Notebook[/section] for the note (default: the current directory's
                       notebook)
  -t, --title TEXT     Title for the note
  --help               Show this message and exit.
```

## nb notebooks

```text
Usage: nb notebooks [OPTIONS] COMMAND [ARGS]...

  List the registered notebooks (`nb init` adds one, `forget` unregisters it).

Options:
  -v, --verbose  Show note counts
  --help         Show this message and exit.

Commands:
  forget  Unregister a notebook: nb stops tracking it, its files stay where they are.
```

## nb notebooks forget

```text
Usage: nb notebooks forget [OPTIONS] NAME

  Unregister a notebook: nb stops tracking it, its files stay where they are.

  (`nb remove` is different: it drops a file added to a notebook with `nb add`.)

Options:
  -f, --force  Skip confirmation
  --help       Show this message and exit.
```

## nb open

```text
Usage: nb open [OPTIONS] [NOTE_REF]

  Open a note by date or name (today's daily when omitted).

  `nb show REF` is `nb open -s REF` (print it), `nb edit REF` is `nb open --no-prompt
  REF` (open only an existing note), and `nb y` opens yesterday's daily.

  NOTE_REF can be:
  - "last" to open the most recently modified note
  - A date like "2025-11-26" or "nov 26"
  - A relative date like "friday" or "last monday"
  - A note name (with -n: a note in that notebook)
  - A notebook/note path: "work/myproject", "work/friday"
  - A linked note alias (when used with -n for the linked note's notebook)
  - A path to a note file

  If the note doesn't exist, you'll be prompted to create it. Use --no-prompt to disable
  this behavior.

  Examples:
    nb open                     # Today's daily
    nb show friday              # Print Friday's daily
    nb open last                # Open the last modified note
    nb open last -n work        # Open last modified note in 'work' notebook
    nb open friday              # Friday's daily in the current notebook
    nb open "last monday"       # Open last Monday's note
    nb open myproject -n ideas  # Open ideas/myproject.md
    nb open friday -n work      # Open Friday in work notebook
    nb open mytodo -n nbcli     # Open linked note 'mytodo' in notebook 'nbcli'

  Matching, first rule that hits wins: exact name or path, a date, a prefix of the path
  or name, part of the path ("clients/acme"), the title. Several hits give a picker;
  none gives "did you mean". The current directory's notebook is searched first, then
  every notebook (-n: only that one).

Options:
  -n, --notebook TEXT  Notebook to open the note from
  -s, --show           Print the note instead of opening the editor (also: nb show)
  --no-prompt          Don't prompt to create if note doesn't exist (also: nb edit)
  --help               Show this message and exit.
```

## nb phone

```text
Usage: nb phone [OPTIONS] COMMAND [ARGS]...

  Capture todos, notes and links from your phone.

  A small Cloudflare Worker (free tier, a *.workers.dev address) holds what you send
  from a web form on the phone, and nb pulls it in: at the start of `nb todo` and `nb
  today` (at most every 10 minutes), in `nb inbox pull`, from the tray app, or with `nb
  phone pull`.

  What an item becomes:
    buy pruning shears          todo in the general list
    @work/clients call Bob      todo in work/clients (notebook prefix/fuzzy match)
    n: idea about irrigation    a line in the default notebook's daily
    https://example.com/post    clipped, like a Raindrop item

  Setup:
    npx wrangler login          once; needs Node.js
    nb phone deploy             create the database, deploy, save URL + token
    nb phone link               the link (and QR code) to open on the phone

Options:
  --help  Show this message and exit.

Commands:
  deploy  Deploy (or update) the capture Worker on your Cloudflare account.
  link    Show the setup link (and QR code) for a phone.
  pull    Pull what you sent from your phone now (links are clipped).
  status  Show the Worker's address, the last pull and what's waiting.
```

## nb phone deploy

```text
Usage: nb phone deploy [OPTIONS]

  Deploy (or update) the capture Worker on your Cloudflare account.

Options:
  --new-token  Replace the token (phones need the new link).
  --help       Show this message and exit.
```

## nb phone link

```text
Usage: nb phone link [OPTIONS]

  Show the setup link (and QR code) for a phone.

Options:
  --help  Show this message and exit.
```

## nb phone pull

```text
Usage: nb phone pull [OPTIONS]

  Pull what you sent from your phone now (links are clipped).

Options:
  --help  Show this message and exit.
```

## nb phone status

```text
Usage: nb phone status [OPTIONS]

  Show the Worker's address, the last pull and what's waiting.

Options:
  --help  Show this message and exit.
```

## nb quickcapture

```text
Usage: nb quickcapture [OPTIONS] COMMAND [ARGS]...

  Global quick-capture tray app (Windows).

  With no subcommand, runs the tray app: a system-wide hotkey opens a tiny popup to
  append a todo (or plain line) to a chosen note — by default today's daily note —
  without opening a terminal.

  Examples:
    nb quickcapture                              # run now
    nb quickcapture --hotkey ctrl+shift+space    # run with a custom hotkey
    nb quickcapture install                      # run automatically at login
    nb quickcapture status                       # show autostart state
    nb quickcapture uninstall                    # stop running at login

Options:
  --hotkey TEXT  Global hotkey that opens the capture popup (e.g. 'ctrl+shift+space').
                 [default: ctrl+alt+n]
  --help         Show this message and exit.

Commands:
  install    Run quick-capture automatically at login (per-user, no admin).
  status     Show whether quick-capture is set to run at login.
  uninstall  Stop quick-capture from running at login.
```

## nb quickcapture install

```text
Usage: nb quickcapture install [OPTIONS]

  Run quick-capture automatically at login (per-user, no admin).

Options:
  --hotkey TEXT  Hotkey to launch with at login.  [default: ctrl+alt+n]
  --help         Show this message and exit.
```

## nb quickcapture status

```text
Usage: nb quickcapture status [OPTIONS]

  Show whether quick-capture is set to run at login.

Options:
  --help  Show this message and exit.
```

## nb quickcapture uninstall

```text
Usage: nb quickcapture uninstall [OPTIONS]

  Stop quick-capture from running at login.

Options:
  --help  Show this message and exit.
```

## nb record

```text
Usage: nb record [OPTIONS] COMMAND [ARGS]...

  Record meetings and transcribe audio.

  Captures audio from your microphone and system (meeting participants), then
  transcribes using Deepgram with speaker diarization. Recordings auto-stop after a
  configurable duration (default 30 min) and can be extended on the fly. An interactive
  widget lets you type notes during the recording, and an LLM can generate meeting notes
  from the transcript.

  Quick start:
    nb record start                    # Record with 30-min auto-stop
    nb record start --name standup     # Name the recording
    nb record start -t 60             # Record up to 60 minutes
    nb record start -t 0              # No auto-stop
    nb record start --no-summarize    # Skip LLM meeting notes
    nb record start --mic-only        # Record microphone only
    nb record list                    # List recordings
    nb record transcribe <id>         # Re-transcribe a recording
    nb record recover [<id>]          # Rebuild a note from an existing transcript
    nb record purge                   # Delete old audio files

  To transcribe an existing audio file, use:
    nb transcribe meeting.wav

  Requires: uv sync --extra recorder

Options:
  --help  Show this message and exit.

Commands:
  devices     List available audio devices.
  list        List recordings.
  purge       Delete old audio recordings to free up space.
  recover     Rebuild a note from an existing transcript JSON (no re-transcription).
  start       Start recording audio.
  stop        Stop the active recording.
  test        Test audio devices and find the best configuration.
  transcribe  Transcribe a recording using Deepgram.
```

## nb record devices

```text
Usage: nb record devices [OPTIONS]

  List available audio devices.

  Shows input devices (microphones) and output devices that can be used for system audio
  loopback.

  Use the device index with --mic and --loopback options in 'nb record start', or
  configure defaults in config.yaml under 'recorder'.

Options:
  --help  Show this message and exit.
```

## nb record list

```text
Usage: nb record list [OPTIONS]

  List recordings.

  Examples:
    nb record list                 # All recordings
    nb record list --status pending    # Only untranscribed
    nb record list --status transcribed  # Only transcribed

Options:
  --status [pending|transcribed|all]
  --help                          Show this message and exit.
```

## nb record purge

```text
Usage: nb record purge [OPTIONS]

  Delete old audio recordings to free up space.

  By default, deletes only transcribed recordings (those with a .json file). The JSON
  transcript files are preserved.

  Examples:
    nb record purge                    # Delete transcribed WAV files
    nb record purge --older-than 30    # Delete transcribed older than 30 days
    nb record purge --all              # Delete all WAV files (including pending)
    nb record purge --dry-run          # Show what would be deleted

Options:
  --transcribed         Delete only transcribed recordings (have JSON)
  --all                 Delete all recordings (including pending)
  --older-than INTEGER  Delete recordings older than N days
  --dry-run             Show what would be deleted without deleting
  --yes                 Confirm the action without prompting.
  --help                Show this message and exit.
```

## nb record recover

```text
Usage: nb record recover [OPTIONS] [RECORDING_ID]

  Rebuild a note from an existing transcript JSON (no re-transcription).

  Use this when a recording was transcribed (a .json exists in .nb/recordings/) but the
  markdown note was never written — e.g. the machine shut down before the note was
  saved. Unlike `nb record transcribe`, this does NOT call Deepgram or need the .wav
  file; it rebuilds the note straight from the saved transcript.

  With no RECORDING_ID, lists transcripts whose note appears to be missing.

  Examples:
    nb record recover                        # List transcripts with no note
    nb record recover 2026-06-15_1003_hcanj  # Rebuild that note
    nb record recover <id> -n work           # Save to a specific notebook
    nb record recover <id> --no-summarize    # Skip LLM meeting notes
    nb record recover <id> --force           # Overwrite an existing note

Options:
  -n, --notebook TEXT           Notebook[/section] for the note (default: the current
                                directory's, else asked)
  -s, --speakers TEXT           Override speaker names (e.g., '0:Alice,1:Bob'); defaults
                                to labels in the JSON
  --summarize / --no-summarize  Generate meeting notes from transcript using LLM
                                [default: summarize]
  -d, --dictation               Treat as a voice note (dictation) rather than a meeting
  -f, --force                   Overwrite the note if it already exists
  --help                        Show this message and exit.
```

## nb record start

```text
Usage: nb record start [OPTIONS]

  Start recording audio.

  Records with an interactive widget showing elapsed time, remaining time, and a notes
  textarea. Auto-stops after --duration minutes (default 30). Use the +5/+10 min buttons
  to extend if needed. Notes typed during recording are included in the transcript.

  Examples:
    nb record start                     # Record with 30-min auto-stop
    nb record start --name standup      # Named recording
    nb record start -t 60              # Record up to 60 minutes
    nb record start -t 0               # No auto-stop (Ctrl+C to stop)
    nb record start -n work             # Save transcript to 'work' notebook
    nb record start --no-summarize      # Skip LLM meeting notes
    nb record start --audio-only        # Record without transcription
    nb record start --mic-only          # Microphone only
    nb record start --delete-audio      # Delete WAV after transcription
    nb record start --mic 1 --loopback 3  # Specify devices

  Audio channels:
    - Both (default): Stereo WAV (left=mic, right=system)
    - Mic only: Mono WAV
    - System only: Stereo or mono WAV

Options:
  -N, --name TEXT               Name for the recording
  -n, --notebook TEXT           Notebook[/section] for the transcript (default: the
                                current directory's, else asked when it stops)
  --audio-only                  Skip transcription, only record audio
  -x, --delete-audio            Delete WAV file after successful transcription
  -mo, --mic-only               Record microphone only (no system audio)
  -so, --system-only            Record system audio only (no microphone)
  -d, --dictate                 Dictation mode: mic-only with optimized transcription
  -m, --mic INTEGER             Microphone device index
  -l, --loopback INTEGER        System audio (loopback) device index
  -t, --duration INTEGER        Auto-stop after N minutes (0 for no limit)  [default:
                                30]
  --summarize / --no-summarize  Generate meeting notes from transcript using LLM
                                [default: summarize]
  --help                        Show this message and exit.
```

## nb record stop

```text
Usage: nb record stop [OPTIONS]

  Stop the active recording.

  Note: Usually you'll just press Ctrl+C in the 'start' command. This command is for
  stopping a recording started in the background.

Options:
  --help  Show this message and exit.
```

## nb record test

```text
Usage: nb record test [OPTIONS]

  Test audio devices and find the best configuration.

  Scans all audio devices, tests which ones actually work, and shows the recommended
  configuration for meeting recording.

  Examples:
    nb record test           # Test devices and show recommendations
    nb record test --save    # Test and save working config

  For meeting recording (Teams/Zoom), you need:
    - Microphone: captures your voice
    - System audio (Stereo Mix): captures other participants

Options:
  -s, --save  Save working devices to config
  --help      Show this message and exit.
```

## nb record transcribe

```text
Usage: nb record transcribe [OPTIONS] [RECORDING_ID]

  Transcribe a recording using Deepgram.

  RECORDING_ID is the recording name (e.g., "2025-12-01_standup"). Omit the .wav
  extension.

  Examples:
    nb record transcribe 2025-12-01_standup
    nb record transcribe 2025-12-01_standup --speakers "0:Me,1:Client"
    nb record transcribe --all              # Transcribe all pending
    nb record transcribe --all --delete-audio  # Transcribe and clean up

  Output files:
    - .nb/recordings/<id>.json   (structured data)
    - <notebook>/<date>_<name>.md (human-readable, indexed by nb)

Options:
  -n, --notebook TEXT           Notebook[/section] for the transcript (default: the
                                current directory's, else asked)
  -s, --speakers TEXT           Speaker names (e.g., '0:Alice,1:Bob')
  -a, --attendees TEXT          Attendee list (e.g., 'Alice,Bob,Charlie')
  --all                         Transcribe all pending recordings
  --delete-audio                Delete WAV file after successful transcription
  --summarize / --no-summarize  Generate meeting notes from transcript using LLM
                                [default: summarize]
  --help                        Show this message and exit.
```

## nb remove

```text
Usage: nb remove [OPTIONS] REF

  Remove a member added with `nb add` (by name or path).

  Only the notebook's reference is removed; the file itself is never deleted.

Options:
  -n, --notebook TEXT  Notebook to remove it from (default: any notebook that has it)
  --help               Show this message and exit.
```

## nb search

```text
Usage: nb search [OPTIONS] [QUERY]

  Full-text search over notes, ranked by relevance (BM25).

  Inside a notebook directory (or a member's), only that notebook is searched; use --all
  for every notebook. All words must match; if nothing does, notes matching any word are
  shown. Use "quoted phrases" for exact phrases and a trailing * for prefixes (meet*).
  For exact strings or regexes, use `nb grep`. Use --interactive for an interactive TUI
  with live filtering.

  Date filtering:
      --when "last 3 months"    Fuzzy date range
      --when "this week"        Current week
      --since friday            From a date onwards
      --until "nov 20"          Up to a date

  Examples:
      nb search "machine learning"
      nb search -i                              # Interactive TUI
      nb search -i "project ideas"              # TUI with initial query
      nb search "project ideas" --recent
      nb search '"design review"' -n work      # Exact phrase
      nb search "TODO" --when "last 2 weeks"
      nb search "meeting notes" --since "last monday"

Options:
  -i, --interactive            Launch interactive search TUI
  -t, --tag TEXT               Filter by tag
  -n, --notebook TEXT          Notebook[/section] to search (default: the current
                               directory's)
  -a, --all                    Search every notebook, not just the current directory's
  -S, --section TEXT           Filter by path section/subdirectory (repeatable)
  -xs, --exclude-section TEXT  Exclude notes from this section (repeatable)
  --when TEXT                  Filter by date range (e.g., 'last 3 months', 'this week')
  --since TEXT                 Show notes from this date onwards
  --until TEXT                 Show notes up to this date
  --recent                     Boost recent results (30% recency weight)
  --limit INTEGER              Max results
  -l, --files-only             Only output file paths (no content/metadata)
  --help                       Show this message and exit.
```

## nb summarize

```text
Usage: nb summarize [OPTIONS] [TARGET]

  Summarize notes with AI.

  For a notebook or tag, every matching note goes into one request, including files
  added with `nb add` (documents as their converted text). If they don't all fit, the
  longest notes are trimmed to their beginning and end.

  Examples:
      nb summarize                      # Today's note
      nb summarize yesterday            # Yesterday's note
      nb summarize work                 # Everything in the work notebook
      nb summarize work/meeting-notes   # One note
      nb summarize --tag project-x      # Notes with a tag
      nb summarize work --days 7        # The last week of a notebook
      nb summarize work -p "focus on decisions"
      nb summarize -o today             # Append the summary to today's note

Options:
  -n, --notebook TEXT     Summarize this notebook's notes.
  -t, --tag TEXT          Only notes with this tag.
  -d, --days INTEGER      Only notes from the last N days.
  -o, --output TEXT       Save to a note: NOTEBOOK/NOTE, NOTEBOOK (new note), or
                          'today'.
  -fm, --front-matter     Store the summary in the note's YAML frontmatter (single note
                          only).
  -p, --prompt TEXT       Extra instructions.
  --stream / --no-stream  Stream the response (default: stream).
  --smart / --fast        Smart model (better) or fast model (cheaper). Default: smart.
  -C, --copy              Copy summary to clipboard.
  --help                  Show this message and exit.
```

## nb sync

```text
Usage: nb sync [OPTIONS] COMMAND [ARGS]...

  Sync your notes with your other devices, through a git repository.

  Commits what changed under the notes root, merges what the other devices sent, and
  pushes. Set each device up once with `nb sync init URL`; use a private repository.

  Notes, source and text data (JSON, CSV, HTML, ...) up to 10 MB are synced. Media,
  office documents, databases, dependency folders, .env files and recordings are not
  (--dry-run lists them). Include others with a `sync` list in a notebook's .nb.toml.

  Examples:
    nb sync init https://github.com/you/notes.git
    nb sync --dry-run
    nb sync

Options:
  --dry-run        Show what would be synced and what is left out
  --allow-secrets  Sync even if a file seems to contain an API key (after checking it)
  --help           Show this message and exit.

Commands:
  init  Set this device up to sync with the git repository at URL.
```

## nb sync init

```text
Usage: nb sync init [OPTIONS] URL

  Set this device up to sync with the git repository at URL.

  Run it on every device with the same URL. The first one fills the empty repository;
  the others receive its notes and add their own. It shows what would be sent and asks
  before anything leaves this device.

Options:
  -y, --yes  Run the first sync without asking
  --help     Show this message and exit.
```

## nb tags

```text
Usage: nb tags [OPTIONS]

  List all tags with usage counts.

  Shows tags from both notes and todos by default, sorted by frequency.

  Examples:
    nb tags                   List all tags by count
    nb tags --sort alpha      Alphabetical order
    nb tags --sources         Show which notes use each tag
    nb tags -n work           Tags from work notebook only
    nb tags --limit 10        Top 10 tags
    nb tags --open            Only count open todos
    nb tags --todos           Only show tags from todos
    nb tags --notes           Only show tags from notes

Options:
  -s, --sources         Show source notebooks/notes for each tag
  --sort [count|alpha]  Sort order (default: by count)
  -n, --notebook TEXT   Filter by notebook
  -l, --limit INTEGER   Limit number of tags shown
  -o, --open            Only count open (non-completed) todos
  --todos               Only show tags from todos
  --notes               Only show tags from notes
  --help                Show this message and exit.
```

## nb today

```text
Usage: nb today [OPTIONS]

  Open today's daily note.

  Dailies are per notebook (<notebook>/daily/YYYY-MM-DD.md): the one for the notebook
  you're in, else the default notebook. Printed with -s, it is followed by the open
  todos from earlier dailies (any date, until they are done).

  Examples:
    nb today           # Today's daily in the current notebook
    nb today -n work   # Today's daily in 'work'
    nb today --all     # Every notebook's daily for today
    nb -s today        # Print it, with open todos from earlier days

Options:
  -n, --notebook TEXT  Notebook (default: the current directory's, else the default
                       notebook)
  -a, --all            Show every notebook's daily for today.
  --help               Show this message and exit.
```

## nb todo

```text
Usage: nb todo [OPTIONS] COMMAND [ARGS]...

  Manage todos.

  'nb todo' lists open todos for where you are, each group split by due date (OVERDUE,
  IN PROGRESS, DUE TODAY, ... NO DUE DATE):

    General         the general list (notes_root/todo.md), first
    <notebook>      the current directory's notebook, or its section; the
                    notebook's other sections are collapsed to counts (-e)

  Outside any notebook it shows the default notebook and counts for the rest. -n picks
  the notebook (or notebook/section) and shows only that, without General; -g shows only
  General; --all shows every notebook. Filters (-t, -p, --today, ...) apply within the
  scope.

  Examples:
    nb todo                 Todos for the current directory's notebook
    nb todo -e              ... with the other sections expanded
    nb todo --all           Every notebook
    nb todo -n work         The 'work' notebook
    nb todo -n work/clients A section of it
    nb todo -g              Only the general list
    nb todo -F              Simple view: todos listed under their files
    nb todo -f              Focus mode (hide later/no-date sections)
    nb todo -t work         Only todos tagged #work
    nb todo -xt waiting     Exclude todos tagged #waiting
    nb todo -p 1            Only high priority todos
    nb todo --today         Only todos due today
    nb todo --note myproject  A single note (flat list)
    nb todo -n a -n b       Several notebooks (flat list)
    nb todo -c              Include completed todos
    nb todo -s tag          Sort by tag instead of source
    nb todo -v myview       Apply saved view 'myview'
    nb todo -l 10           Only the first 10 todos
    nb todo -w              Wide view (more content, less metadata)
    nb todo -k              Kanban board
    nb todo -C              Copy the list to the clipboard

Options:
  --created-today                 Show only todos created today
  --created-week                  Show only todos created this week
  -T, --today                     Show only todos due today
  -W, --week                      Show only todos due this week
  --overdue                       Show only overdue todos
  -p, --priority INTEGER          Filter by priority (1, 2, or 3)
  -t, --tag TEXT                  Filter by tag
  -xt, --exclude-tag TEXT         Exclude todos with this tag (repeatable)
  -n, --notebook TEXT             Filter by notebook (repeatable)
  -N, --note TEXT                 Filter by note path or linked alias (repeatable)
  -S, --section TEXT              Filter by path section/subdirectory (repeatable)
  -xs, --exclude-section TEXT     Exclude todos from this section (repeatable)
  -xn, --exclude-notebook TEXT    Exclude todos from this notebook (repeatable)
  -v, --view TEXT                 Apply a saved todo view
  --create-view TEXT              Create a view from current filters
  --list-views                    List all saved views
  --delete-view TEXT              Delete a saved view
  --hide-later                    Hide todos due later than next week
  --hide-no-date                  Hide todos with no due date
  -f, --focus                     Focus mode: hide later/no-date; hide next week if this
                                  week has items
  -s, --sort-by [source|tag|priority|created]
                                  Sort todos within groups (default from config)
  -a, --all                       Every notebook, each in its own group
  -e, --expand                    Expand the other sections of the notebook (collapsed
                                  to counts by default)
  -g, --general                   Only the general list (notes_root/todo.md)
  -F, --files                     Simple view: each source file with its todos, no due-
                                  date groups or columns
  -c, --include-completed         Include completed todos
  -i, --interactive               Open interactive todo viewer
  -l, --limit INTEGER             Limit the number of todos displayed
  -o, --offset INTEGER            Skip the first N todos
  -w, --wide                      Wide view: show more content (up to 80 chars), hide
                                  source/due as needed
  -k, --kanban                    Display todos in kanban board columns
  -b, --board TEXT                Kanban board name to use (default: 'default')
  -C, --copy                      Copy todo list to clipboard (as checkbox format)
  --help                          Show this message and exit.

Commands:
  add     Add a todo where you are.
  delete  Delete a todo from the source file and database.
  done    Mark a todo as completed.
  due     Set or clear the due date for a todo.
  edit    Open the source file at the todo's line in your editor.
  mv      Move todos to a different note.
  pause   Pause an in-progress todo (return to pending).
  show    Show detailed information about a todo.
  start   Mark a todo as in-progress.
  triage  Walk a todo list one item at a time and file it.
  undone  Mark a todo as incomplete (reopen it).
```

## nb todo add

```text
Usage: nb todo add [OPTIONS] [TEXT]

  Add a todo where you are.

  Where it goes:
    inside a notebook     that notebook's (or section's) todo.md, created if
                          missing; an existing TODO.md is used instead
    outside any notebook  the general list (notes_root/todo.md)
    -g                    the general list, wherever you are
    -n NB[/SECTION]       that notebook's (or section's) todo.md
    --today               today's daily of the current (or -n) notebook
    --note NOTE[::HEAD]   a specific note, optionally under a heading

  Accepts todo text as an argument, from stdin (piped input), or from clipboard
  (--paste). All sources are combined if multiple are provided. TEXT can include inline
  metadata:

    @due(DATE)      Due date: 2024-12-25, or today, tomorrow, friday, +3,
                    written into the note as the date it means now
    @priority(N)    Set priority (1=high, 2=medium, 3=low)
    #tag            Add tags

  Examples:
    nb todo add "Review PR"
    nb todo add -g "Renew passport"            # General list
    nb todo add -n work/clients "Send invoice"
    nb todo add "Review PR @due(friday) #work"
    nb todo add "Urgent task @priority(1) @due(today)"
    nb todo add --today "Call dentist"
    nb todo add --note work/project "Document API"
    nb todo add --note work/project::Tasks "New task"

  Clipboard examples:
    nb todo add --paste                          # Add from clipboard
    nb todo add --paste --today                  # Clipboard to daily note
    nb todo add --paste --note work/project      # Clipboard to specific note

  Piping examples:
    echo "Review PR" | nb todo add               # Pipe in
    echo "Task @due(friday)" | nb todo add       # Pipe with metadata

  Multi-line clipboard:
    If clipboard contains checkbox lines (- [ ], - [x], - [^]),
    each line is added as a separate todo.

Options:
  -t, --today          Add to today's daily (of the current or -n notebook)
  -g, --general        Add to the general list (notes_root/todo.md)
  -n, --notebook TEXT  Notebook or notebook/section to add to
  -N, --note TEXT      Add to specific note (path or path::section)
  -p, --paste          Read todo(s) from clipboard
  --help               Show this message and exit.
```

## nb todo delete

```text
Usage: nb todo delete [OPTIONS] [TODO_ID]...

  Delete a todo from the source file and database.

  TODO_ID can be the full ID or just the first few characters. The 6-character ID shown
  in 'nb todo' output is usually sufficient.

  If the todo has child todos (subtasks), they will also be deleted.

  Examples:
    nb todo delete abc123
    nb todo delete abc123 def456   # Multiple IDs
    nb todo delete abc123 -f       # Skip confirmation

Options:
  -f, --force  Skip confirmation
  --help       Show this message and exit.
```

## nb todo done

```text
Usage: nb todo done [OPTIONS] [TODO_ID]...

  Mark a todo as completed.

  TODO_ID can be the full ID or just the first few characters. The 6-character ID shown
  in 'nb todo' output is usually sufficient.

  If the todo has child todos (subtasks), they will also be marked as completed.

  Examples:
    nb todo done abc123
    nb todo done abc123def456...
    nb todo done abc123 def567   # Multiple IDs allowed

Options:
  --help  Show this message and exit.
```

## nb todo due

```text
Usage: nb todo due [OPTIONS] [TODO_ID]... DATE_EXPR

  Set or clear the due date for a todo.

  DATE_EXPR can be:
  - A date: "2025-12-15", "dec 15", "tomorrow", "friday"
  - A date with time: "2025-12-15 14:30", "tomorrow 2pm", "friday 9am"
  - Relative days: "+7" (7 days from now), "+1" (tomorrow), "+30"
  - "none" or "clear" to remove the due date

  Note: "friday" means the NEXT Friday (future), not the most recent.

  Examples:
    nb todo due abc123 friday         # Set due to next Friday
    nb todo due abc123 tomorrow
    nb todo due abc123 "dec 25"
    nb todo due abc123 2025-12-15
    nb todo due abc123 "friday 2pm"   # With time
    nb todo due abc123 "tomorrow 9am"
    nb todo due abc123 +7             # 7 days from now
    nb todo due abc123 none           # Remove due date
    nb todo due abc def friday        # Multiple IDs

Options:
  --help  Show this message and exit.
```

## nb todo edit

```text
Usage: nb todo edit [OPTIONS] TODO_ID

  Open the source file at the todo's line in your editor.

  Opens the markdown file containing the todo, jumping directly to the line where the
  todo is defined.

  Examples:
    nb todo edit abc123

Options:
  --help  Show this message and exit.
```

## nb todo mv

```text
Usage: nb todo mv [OPTIONS] [ARGS]...

  Move todos to a different note.

  The last argument is the destination note, all preceding arguments are todo IDs. Todos
  will be removed from their source files and added to the destination.

  Destination can include "::section" to specify a section heading.

  Note: Todo IDs will change after moving since IDs include the source path.

  Examples:
    nb todo mv abc123 work/project
    nb todo mv abc123 def456 work/project
    nb todo mv abc123 work/project::Tasks   # Add under "Tasks" section
    nb todo mv abc123 friday                # Move to today's Friday note

Options:
  --help  Show this message and exit.
```

## nb todo pause

```text
Usage: nb todo pause [OPTIONS] [TODO_ID]...

  Pause an in-progress todo (return to pending).

  Changes the todo marker from [^] to [ ] in the source file.

  TODO_ID can be the full ID or just the first few characters.

  Examples:
    nb todo pause abc123

Options:
  --help  Show this message and exit.
```

## nb todo show

```text
Usage: nb todo show [OPTIONS] TODO_ID

  Show detailed information about a todo.

  Displays the todo's content, status, source file, due date, priority, tags, project,
  and any subtasks.

  Examples:
    nb todo show abc123
    nb todo show abc123 --copy    # Copy details to clipboard

Options:
  -C, --copy  Copy todo details to clipboard
  --help      Show this message and exit.
```

## nb todo start

```text
Usage: nb todo start [OPTIONS] [TODO_ID]...

  Mark a todo as in-progress.

  Changes the todo marker from [ ] to [^] in the source file. In-progress todos appear
  in their own section in 'nb todo' output.

  TODO_ID can be the full ID or just the first few characters.

  Examples:
    nb todo start abc123

Options:
  --help  Show this message and exit.
```

## nb todo triage

```text
Usage: nb todo triage [OPTIONS]

  Walk a todo list one item at a time and file it.

  For each open todo in the general list (notes_root/todo.md), or with -n in
  that notebook (or notebook/section), file by file:
    m  move it to a notebook or notebook/section (its todo.md)
    p  mark it in progress
    d  mark it done
    x  delete it
    s  skip it for now
    q  stop

  Inside a notebook, the move destination defaults to it.

  Examples:
    nb todo triage                  The general list
    nb todo triage -n work          Every open todo in 'work'
    nb todo triage -n work/clients  Only that section

Options:
  -n, --notebook TEXT  Triage this notebook's (or notebook/section's) todos instead of
                       the general list
  --help               Show this message and exit.
```

## nb todo undone

```text
Usage: nb todo undone [OPTIONS] [TODO_ID]...

  Mark a todo as incomplete (reopen it).

  TODO_ID can be the full ID or just the first few characters.

  Examples:
    nb todo undone abc123

Options:
  --help  Show this message and exit.
```

## nb transcribe

```text
Usage: nb transcribe [OPTIONS] AUDIO_FILE

  Transcribe an audio or video file using Deepgram.

  AUDIO_FILE can be any format Deepgram reads: WAV, MP3, M4A, FLAC, OGG, and video such
  as MP4 or WebM (no ffmpeg needed). The note goes to -n, else the notebook (and
  section) you're in, else you're asked. It is named <date>_<name>.md, dated by the
  file's modification time.

  Examples:
    nb transcribe ~/Downloads/meeting.mp3
    nb transcribe meeting.mp4 --name client-call
    nb transcribe recording.wav -n work/clients --speakers "0:Me,1:Client"
    nb transcribe meeting.wav --copy   # Also copy to .nb/recordings/

  Requires:
    - uv sync --extra recorder
    - DEEPGRAM_API_KEY environment variable

Options:
  -N, --name TEXT               Name for the transcript (default: filename)
  -n, --notebook TEXT           Notebook[/section] for the transcript (default: the
                                current directory's, else asked)
  -s, --speakers TEXT           Speaker names (e.g., '0:Alice,1:Bob')
  -a, --attendees TEXT          Attendee list (e.g., 'Alice,Bob,Charlie')
  --copy                        Copy audio file to .nb/recordings/
  --summarize / --no-summarize  Generate meeting notes from the transcript using the LLM
                                [default: summarize]
  --help                        Show this message and exit.
```

## nb week

```text
Usage: nb week [OPTIONS] [OFFSET]

  Show this week's dailies, oldest first.

  OFFSET picks another week: -1 is last week, -2 the one before.

  Examples:
    nb week            # This week in the current notebook
    nb week -1         # Last week
    nb week --all      # This week across all notebooks

Options:
  -n, --notebook TEXT  Notebook (default: the current directory's, else the default
                       notebook)
  -a, --all            Every notebook's dailies.
  --help               Show this message and exit.
```

## nb where

```text
Usage: nb where [OPTIONS] REF

  Print the full path to a notebook, note, or alias.

  REF can be: - A notebook name: prints path to notebook directory - A note
  name/path/date: prints path to note file - A linked note alias: prints path to linked
  file

  When multiple matches exist, all paths are printed (one per line).

  Examples:
    nb where daily              # Path to daily notebook directory
    nb where friday             # Path to Friday's daily note
    nb where myproject -n work  # Path to work/myproject.md

Options:
  -n, --notebook TEXT  Notebook context for resolving note
  --help               Show this message and exit.
```
