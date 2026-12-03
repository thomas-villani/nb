# Dailies

Every notebook has its own daily notes, one file per day:

```
<notebook>/daily/2026-11-25.md
```

The `daily` notebook keeps them at its root (`~/notes/daily/2026-11-25.md`). There are no year
or week folders. A daily is created the first time you open it.

## Today

```bash
nb today             # the current notebook's daily (or: nb, nb t)
nb today -n work     # another notebook's
nb today --all       # every notebook's daily for today, one after another
nb -s today          # print it instead of opening the editor
```

Under the day's note, `nb -s today` lists the **open todos from earlier dailies** of the same
notebook, with no cutoff, so nothing unfinished drops out of sight. Days in this week show as
the weekday, older ones as the date. This list is read live from the old files, and nothing is
copied: completing an item marks it in the day it was written. Opening the daily in the editor
prints no list (the editor would cover it); `nb todo` and `nb week` show the same todos.

## Writing to it

```bash
nb log "Shipped the importer fix"       # a timestamped line
nb log --plain "- [ ] also a todo"      # no timestamp
git log --oneline -5 | nb log           # from a pipe
nb log --paste                          # from the clipboard
nb log "Decision: keep SQLite" --note vizier/design/storage
nb todo add --today "Call the vendor"   # a todo in today's daily
```

## Other days

```bash
nb y                     # yesterday's daily
nb open friday           # the most recent Friday (today, on a Friday)
nb open "last monday"
nb open 2026-11-20
nb week                  # this week's dailies, oldest first
nb week -1               # last week (-2: the one before)
nb week --all            # this week across every notebook
```

`week_start_day` in the config chooses Monday or Sunday.
