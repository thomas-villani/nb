# Search

## Ranked search

```bash
nb search "storage engine"           # (nb s)
nb search '"design review"'          # an exact phrase
nb search meet*                      # a prefix
nb search caching --all              # every notebook
nb search caching -n vizier          # one notebook
nb search -i                         # interactive: results update as you type
```

`nb search` uses SQLite full-text search ranked by BM25, with matches in the title counting
five times as much as matches in the text, plus a boost for recent notes
(`search.recency_decay_days`). All words must match; if no note has all of them, notes with any
of them are shown.

Inside a notebook (or the directory of a file added to one), only that notebook is searched.
Outside any notebook, everything is. Files changed outside `nb`, in your editor or by git, are
picked up before each search.

### By date

```bash
nb search budget --when "last 3 months"
nb search budget --when "this week"
nb search budget --since friday --until "nov 20"
nb search standup --recent
```

### Interactive

`nb search -i` filters as you type, with notebook and tag filters. Ctrl+E opens the selected
note in the editor, Ctrl+F shows the whole note, Ctrl+Y copies it, Ctrl+O pages through it, and
Ctrl+Q quits.

## Exact matches

`nb grep` matches regular expressions against the files themselves, for exact strings, code and
patterns ranked search would tokenize away. It's scoped the same way.

```bash
nb grep "TODO.*urgent"
nb grep "def\s+\w+" -C 5             # with context lines
nb grep "API_KEY" --case-sensitive
nb grep setup --note features
```

Added documents (PDF, DOCX, ...) are searched through their converted text, so `nb search`
finds them. `nb grep` reads markdown and text files directly.

## The index

The index (`.nb/index.db`) is a cache of the files. `nb index` updates it (it's usually up to
date already, since commands refresh what they read); `nb index --force` rebuilds it from
scratch.
