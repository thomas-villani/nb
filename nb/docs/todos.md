# Todos

Any markdown checkbox in any note is a todo:

```markdown
- [ ] Draft the storage design @due(2026-12-04) @priority(1) #design
- [^] Started (in progress)
- [x] Done
    - [ ] An indented checkbox is a subtask of the one above
```

## Due dates

`@due()` takes a real date: `@due(2026-12-04)`, or with a time, `@due(2026-12-04 14:00)`.

When you **add** a todo (`nb todo add`, the tray app, your phone, an agent), you can also write
a relative date, and it is saved as the date it means at that moment:

| Typed | Saved (on Wednesday 2026-11-25) |
|---|---|
| `@due(today)`, `@due(tomorrow)` | `@due(2026-11-25)`, `@due(2026-11-26)` |
| `@due(friday)` | `@due(2026-11-27)` (on a Friday: that day) |
| `@due(next friday)` | the Friday after |
| `@due(+3)` | three days on |
| `@due(tomorrow 2pm)` | `@due(2026-11-26 14:00)` |

The same happens to a todo you type into a note that `nb` opened in your editor (`nb today`,
`nb open`, `nb todo edit`): when the editor closes, the relative dates on the todo lines you
added or changed are written as real dates.

A relative word typed into a note any other way (an IDE, another app) stays as text and isn't a
due date. If it were, a todo written on Monday as "due friday" would still be due "friday" a
month later.

`@priority()` is `1`/`2`/`3` or `high`/`medium`/`low`. `#tags` can go anywhere in the line.

## What `nb todo` shows

The list follows where you are:

| Where | Groups |
|---|---|
| in a notebook's section | General, that section, then one-line counts for the notebook's other sections |
| at a notebook's root | General, then the whole notebook |
| outside any notebook | General, the default notebook, then a count per notebook |
| `--all` | General, then every notebook |
| `-n work` / `-n work/clients` | only that notebook or section, without General |
| `-g` | only General |

**General** is the general list, `~/notes/todo.md`, for things that don't belong to a project
yet. It comes first wherever the list follows your location; naming a notebook with `-n` asks
for that notebook alone. Within each group, todos are sorted into overdue, in progress, due
today, tomorrow, this week, next week, later and no date.

```bash
nb todo -e               # expand the other sections
nb todo -n work/clients  # somewhere else (no General)
nb todo -g               # only the general list
nb todo -F               # simple view: each file with its todos, no due groups or columns
nb todo -t design        # tagged #design (-xt to exclude a tag)
nb todo -p 1             # high priority only
nb todo --today          # due today (-W: this week, --overdue)
nb todo -f               # focus: hide later and undated items
nb todo -c               # include completed ones
nb todo -i               # the interactive viewer
nb todo -k               # a kanban board
```

Several `-n`, `--note`, `-S` (section) and `-xs` give a flat list instead of the groups.

### Saved views

```bash
nb todo -t client -p 1 --create-view urgent-clients
nb todo -v urgent-clients
nb todo --list-views / --delete-view NAME
```

## Adding

`nb todo add` (or `nb ta`) puts the todo where you are:

| | Goes to |
|---|---|
| inside a notebook | that notebook's (or section's) `todo.md`, created if missing; an existing `TODO.md` is used instead |
| outside any notebook | the general list |
| `-g` | the general list, wherever you are |
| `-n work/clients` | that notebook's (or section's) `todo.md` |
| `--today` | today's daily of the current (or `-n`) notebook |
| `--note NOTE[::Heading]` | a specific note, optionally under a heading |

In the `daily` notebook, adds go to today's daily. Text can also come from a pipe or the
clipboard (`--paste`); clipboard lines that are already checkboxes become one todo each.

## Working with todos

Each todo has a short id, shown in the list. Commands take the id or a unique prefix of it.

```bash
nb todo done ID [ID ...]     # complete (subtasks too, with todo.auto_complete_children)
nb todo undone ID
nb todo start ID             # in progress, [^]
nb todo pause ID             # back to open
nb todo due ID friday        # set the due date ("none" clears it)
nb todo mv ID work/clients/todo   # move to another note (::Heading for a heading)
nb todo show ID              # details
nb todo edit ID              # open the file at that line
nb todo delete ID
```

Ids come from the todo's text and file, so editing or moving a todo gives it a new one.

## Triage

`nb todo triage` walks the general list one item at a time. `nb todo triage -n work` (or
`-n work/clients`) does the same for a notebook's or section's open todos, file by file:

| Key | |
|---|---|
| `m` | move it to a notebook or `notebook/section` (its `todo.md`) |
| `p` | in progress (it stays where it is) |
| `d` | done |
| `x` | delete |
| `s` | skip for now |
| `q` | stop |

Run inside a notebook, the move destination defaults to that notebook.

## The interactive viewer

`nb todo -i` shows the same groups with a Notebooks panel (General pinned at the top). Keys:
`d` done, `s` start, `t` due tomorrow, `c` custom due date, `m` move, `a` add, `e` edit,
`x` delete, `g` tags, `q` quit.
