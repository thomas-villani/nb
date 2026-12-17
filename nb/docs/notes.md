# Notes

A note is a markdown file. Front matter is optional:

```markdown
---
date: 2026-11-25
tags: [design, storage]
---

# Storage design

Text, links, code, and todos anywhere.
```

The title is the first `#` heading (else the file name). Tags come from the front matter and
from `#tags` in the text. `nb tags` lists them with counts.

## Creating

```bash
nb new caching                      # caching.md in the current notebook (and section)
nb new caching -n vizier/design     # vizier/design/caching.md
nb new projects/roadmap             # a leading notebook name works too
nb new caching -t "Caching plan"    # with a title
```

## Opening

```bash
nb open caching        # open it in the editor (nb o)
nb show caching        # print it (nb open -s)
nb edit caching        # open only if it exists, never create (nb open --no-prompt)
nb open                # today's daily
nb last                # the note edited most recently here (--all: anywhere; --viewed)
nb history             # recent notes here, numbered (--all, --viewed, --open N)
```

`nb open` asks to create a note that doesn't exist. Its argument is matched by the first rule
that finds anything:

1. an exact path or name (`caching`, `design/caching.md`)
2. a date: `friday`, `yesterday`, `2026-11-20`, `last monday` (that day's daily)
3. the start of a path or name (`cach`)
4. part of a name, or of a path (`clients/acme` matches `work/clients/acme-renewal.md`)
5. the title

Several matches give a picker. No match gives the closest names ("did you mean"). The current
notebook is searched first, then every notebook; `-n` searches only that notebook, and so does
a leading notebook name on its own (`nb open vizier/caching`). `nb show`, `nb edit`,
`nb where`, `nb mv`, `nb delete` and `nb todo --note` match the same way.

## Listing

```bash
nb list               # recent notes, grouped by notebook (ls)
nb list vizier -T     # one notebook, as a tree of sections
nb list --all -d      # every note, with todo counts and dates
nb list --week        # this week's notes
```

## Moving, deleting, finding

```bash
nb mv caching design/caching      # move or rename (todo ids change with the path)
nb mv work/draft work/final -f    # overwrite the destination
nb delete caching                 # asks first (-f skips); its todos go too
nb where caching                  # print the path
nb where vizier                   # a notebook's directory
```

Files added to a notebook with `nb add` aren't moved or deleted by `nb`; `nb remove` drops them
from the notebook (see [Notebooks](notebooks.md)).
