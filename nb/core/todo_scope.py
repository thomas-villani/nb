"""Which todos `nb todo` shows, and where `nb todo add` writes.

Listing (`plan_groups`), in order:

1. **General**: the general list (`notes_root/todo.md`), always first so it is never
   out of sight.
2. **Focus**: the current section if the context has one, else the whole context
   notebook.
3. **Rest of the notebook** (only when focused on a section): one group per other
   section, collapsed to counts unless expanded.

Outside any notebook the focus is the default notebook, and other notebooks are
summarized as counts. `--all` gives every notebook its own expanded group.

A todo's section is the first directory below its notebook (or its member's
`section`). The `daily/` folder is not a section: dailies belong to the notebook itself.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from nb.config import Config, get_config
from nb.core.context import NotebookContext
from nb.core.daily import DAILY_DIR
from nb.models import Todo

TODO_FILE = "todo.md"


@dataclass
class TodoGroup:
    """One block of `nb todo` output."""

    title: str
    todos: list[Todo] = field(default_factory=list)
    collapsed: bool = False
    kind: str = "focus"  # general | focus | section | notebook | loose


def todo_section(t: Todo) -> str | None:
    """The section a todo belongs to (None = the notebook itself)."""
    if not t.sections or t.sections[0] == DAILY_DIR:
        return None
    return t.sections[0]


def is_general(t: Todo) -> bool:
    return t.source.type == "inbox"


def _label(notebook: str, section: str | None) -> str:
    return f"{notebook}/{section}" if section else notebook


def plan_groups(
    todos: list[Todo],
    ctx: NotebookContext | None,
    all_notebooks: bool = False,
    expand: bool = False,
    config: Config | None = None,
) -> tuple[list[TodoGroup], dict[str, int]]:
    """Split TODOS into display groups for CTX.

    Returns (groups, other_notebooks): groups in display order (General first, even
    when empty, so its absence is visible), and open-todo counts for notebooks outside
    the scope, which only a context-free listing reports.
    """
    config = config or get_config()
    general = TodoGroup("General", [t for t in todos if is_general(t)], kind="general")
    rest = [t for t in todos if not is_general(t)]
    groups = [general]
    others: dict[str, int] = {}

    if all_notebooks or ctx is None:
        by_nb: dict[str, list[Todo]] = {}
        for t in rest:
            by_nb.setdefault(t.notebook or "", []).append(t)
        for name in config.notebook_names():
            if by_nb.get(name):
                groups.append(TodoGroup(name, by_nb.pop(name), kind="notebook"))
        for name in sorted(by_nb):  # unregistered folders and loose files
            groups.append(TodoGroup(name or "(no notebook)", by_nb[name], kind="loose"))
        return groups, others

    mine = [t for t in rest if t.notebook == ctx.notebook]
    if ctx.source == "default":
        for t in rest:
            if t.notebook != ctx.notebook:
                key = t.notebook or "(no notebook)"
                others[key] = others.get(key, 0) + 1

    if ctx.section is None:
        groups.append(TodoGroup(ctx.notebook, mine))
        return groups, others

    focus = [t for t in mine if todo_section(t) == ctx.section]
    groups.append(TodoGroup(_label(ctx.notebook, ctx.section), focus))

    by_section: dict[str | None, list[Todo]] = {}
    for t in mine:
        sec = todo_section(t)
        if sec != ctx.section:
            by_section.setdefault(sec, []).append(t)
    # The notebook's own todos (root and dailies) first, then sections by name
    for sec in sorted(by_section, key=lambda s: (s is not None, s or "")):
        groups.append(
            TodoGroup(
                _label(ctx.notebook, sec),
                by_section[sec],
                collapsed=not expand,
                kind="section",
            )
        )
    return groups, others


# --------------------------------------------------------------------------- adding


def find_todo_file(directory: Path) -> Path | None:
    """An existing todo file in DIRECTORY (todo.md or TODO.md, any case)."""
    if not directory.is_dir():
        return None
    for child in directory.iterdir():
        if child.is_file() and child.name.lower() == TODO_FILE:
            return child
    return None


def todo_file_for(notebook: str, section: str | None, create: bool = True) -> Path:
    """The todo file for NOTEBOOK (or one of its sections): an existing todo.md /
    TODO.md in that directory, else a new todo.md (created when CREATE)."""
    config = get_config()
    directory = config.notebook_dir(notebook)
    if section:
        directory = directory / section
    found = find_todo_file(directory)
    if found is not None:
        return found
    path = directory / TODO_FILE
    if create:
        directory.mkdir(parents=True, exist_ok=True)
        title = _label(notebook, section)
        path.write_text(f"# Todo: {title}\n\n", encoding="utf-8")
    return path


def match_destination(text: str) -> tuple[str, str | None] | None:
    """'notebook[/section]' -> (notebook, section), without prompting. The notebook may
    be a prefix or fuzzy match when that names exactly one; else None. Used by the todo
    TUI's move and by phone capture's `@notebook`."""
    from nb.core.context import split_notebook_ref
    from nb.utils.fuzzy import get_fuzzy_matches

    name, section = split_notebook_ref(text)
    if not name:
        return None
    names = get_config().notebook_names()
    if name in names:
        return name, section
    lowered = {n.lower(): n for n in names}
    if name.lower() in lowered:
        return lowered[name.lower()], section
    prefixed = [n for n in names if n.lower().startswith(name.lower())]
    matches = prefixed or get_fuzzy_matches(name, names)
    return (matches[0], section) if len(matches) == 1 else None


@dataclass(frozen=True)
class AddTarget:
    """Where `nb todo add` writes: the general list, a daily, or a todo file."""

    kind: str  # general | daily | file
    label: str
    notebook: str | None = None
    path: Path | None = None


def add_target(
    ctx: NotebookContext | None, general: bool = False, today: bool = False
) -> AddTarget:
    """Resolve `nb todo add`'s destination.

    -g wins; --today means the context's daily; otherwise a context chosen by -n or
    the working directory gets its (section's) todo file, and no context means the
    general list. The `daily` notebook has no todo file of its own: its adds go to
    today's daily.
    """
    if general or ctx is None:
        return AddTarget("general", "General")
    if today:
        return AddTarget("daily", f"{ctx.notebook} daily", notebook=ctx.notebook)
    if ctx.source == "default":
        return AddTarget("general", "General")
    if ctx.notebook == DAILY_DIR and ctx.section is None:
        return AddTarget("daily", f"{ctx.notebook} daily", notebook=ctx.notebook)
    return AddTarget(
        "file",
        _label(ctx.notebook, ctx.section),
        notebook=ctx.notebook,
        path=todo_file_for(ctx.notebook, ctx.section, create=False),
    )
