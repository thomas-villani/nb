# Notebooks

A notebook is a directory with a `.nb.toml` file, registered by name in the config. It can
live anywhere: in a code repository, a shared drive, or under home base.

```bash
cd ~/repos/vizier && nb init     # register this directory as "vizier"
nb init python-projects          # ... under another name
nb notebooks                     # the registry; * marks the one you're in
nb notebooks forget vizier       # unregister it (the files stay)
```

`nb init` refuses inside another notebook (notebooks don't nest) and in home base itself.
Running it again is harmless; in a directory that has a `.nb.toml` but isn't registered, it
registers it again.

## What belongs to a notebook

- **Its markdown files**: every `*.md` under the directory, except hidden files and folders,
  build and dependency folders (`node_modules`, `.venv`, `dist`, ...), and anything matched by
  `.gitignore`, `.nbignore` or the manifest's `ignore` patterns.
- **Added files** (members): files or folders elsewhere that you add by reference.

### Adding files

```bash
nb add ~/repos/vizier/TODO.md -s vizier     # a file, into the "vizier" section
nb add ~/papers/attention.pdf -n research   # a document, into another notebook
nb add ~/Downloads/spec.docx --copy         # copy it into the notebook instead
nb add ~/repos/vizier/docs                  # a folder: its markdown files
nb remove spec                              # drop a member (by name or path)
```

By default a file stays where it is and the notebook records it. PDF, Word, PowerPoint, Excel,
HTML and the other formats all2md reads are converted to text for search and summaries; the
original is never changed. Todos in an added markdown file show up in `nb todo`, and completing
one writes the checkbox back to that file (`--no-sync` prevents that).

### The manifest

`.nb.toml` is the record of what belongs to the notebook, so it survives an index rebuild and
can be committed with a repository:

```toml
name = "python-projects"
ignore = ["scratch/**"]
sync = ["My Library.bib"]      # extra files for `nb sync`

[[members]]
path = "~/repos/vizier/TODO.md"
section = "vizier"
```

`nb init`, `nb add` and `nb remove` write it; editing it by hand is fine too.

## Sections

Subdirectories of a notebook are its sections: `vizier/design/storage.md` is in the `design`
section. Address one as `notebook/section`, as in `nb todo -n vizier/design` or
`nb new -n vizier/design caching`. An added file can be given a section with `-s`.

## Which notebook a command uses

1. `-n notebook` or `-n notebook/section` if given. Names match by prefix or fuzzily, so
   `-n viz` finds `vizier`.
2. Otherwise the directory you're in: inside a notebook (and its section, from the path), or
   inside the directory of a file added to one.
3. Otherwise the default notebook: `default_notebook` in the config, else `daily`.

A few commands search more widely when you're outside every notebook: `nb search`,
`nb grep`, `nb last` and `nb history` cover all notebooks then, and `nb todo` shows the default
notebook plus a count for each of the others. `--all` always means every notebook.

## Home base

Home base (`~/notes`, or `NB_NOTES_ROOT`) is not the parent of all notebooks. It holds:

| Path | |
|---|---|
| `.nb/config.yaml` | the config, including the notebook registry |
| `.nb/.env` | API keys |
| `.nb/index.db` | the index (a cache) |
| `.nb/recordings/` | meeting audio and transcripts |
| `todo.md` | the general todo list |
| `daily/` | the `daily` notebook |

Notebooks registered without a `path` live under home base (`~/notes/<name>`).
