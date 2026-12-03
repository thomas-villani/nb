"""`nb todo` listing: due-date buckets, optionally nested in scope groups."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Literal

from rich.markup import escape

from nb.cli.utils import console, copy_to_clipboard
from nb.index.todos_repo import get_sorted_todos, get_todo_children, query_todos
from nb.models import Todo
from nb.utils.dates import get_week_range

from .formatters import (
    TODO_ID_DISPLAY_LEN,
    _calculate_column_widths,
    _print_todo,
    format_todo_as_checkbox,
)

BUCKETS = (
    "OVERDUE",
    "IN PROGRESS",
    "DUE TODAY",
    "DUE TOMORROW",
    "DUE THIS WEEK",
    "DUE NEXT WEEK",
    "DUE LATER",
    "NO DUE DATE",
)
_EARLY = BUCKETS[:5]  # what focus mode looks at before hiding next week


@dataclass
class TodoFilters:
    """The filter flags of `nb todo`, shared by the flat and scoped listings."""

    created_today: bool = False
    created_week: bool = False
    due_today: bool = False
    due_week: bool = False
    overdue: bool = False
    priority: int | None = None
    tag: str | None = None
    exclude_tags: list[str] | None = None
    notebooks: list[str] | None = None
    notes: list[str] | None = None
    sections: list[str] | None = None  # markdown heading filters (note::heading)
    exclude_notebooks: list[str] | None = None
    path_sections: list[str] | None = None
    exclude_path_sections: list[str] | None = None
    hide_later: bool = False
    hide_no_date: bool = False
    focus: bool = False
    sort_by: str = "source"
    include_completed: bool = False


def fetch_todos(f: TodoFilters, **overrides) -> list[Todo]:
    """Query todos matching F (OVERRIDES replace individual query arguments)."""
    today_date = date.today()
    week_start, week_end = get_week_range()
    due_start = due_end = created_start = created_end = None
    if f.created_today:
        created_start = created_end = today_date
    elif f.created_week:
        created_start, created_end = week_start, week_end
    if f.due_today:
        due_start = due_end = today_date
    elif f.due_week:
        due_start, due_end = week_start, week_end

    kwargs: dict[str, Any] = {
        "completed": None if f.include_completed else False,
        "priority": f.priority,
        "tag": f.tag,
        "exclude_tags": f.exclude_tags,
        "notebooks": f.notebooks,
        "notes": f.notes,
        "sections": f.sections,
        "exclude_notebooks": f.exclude_notebooks,
        "created_start": created_start,
        "created_end": created_end,
        "path_sections": f.path_sections,
        "exclude_path_sections": f.exclude_path_sections,
    }
    kwargs.update(overrides)
    if f.overdue:
        return query_todos(overdue=True, **kwargs)
    return get_sorted_todos(due_start=due_start, due_end=due_end, **kwargs)


def _bucket_of(t: Todo, today: date, week_end: date) -> str:
    if t.in_progress:
        return "IN PROGRESS"
    due = t.due_date_only
    if due is None:
        return "NO DUE DATE"
    if due < today:
        return "OVERDUE"
    if due == today:
        return "DUE TODAY"
    if due == today + timedelta(days=1):
        return "DUE TOMORROW"
    if due <= week_end:
        return "DUE THIS WEEK"
    if due <= week_end + timedelta(days=7):
        return "DUE NEXT WEEK"
    return "DUE LATER"


def _sort_key(sort_by: str):
    def key(todo: Todo):
        if sort_by == "tag":
            return (
                todo.tags[0].lower() if todo.tags else "zzz",
                todo.content.lower(),
                todo.line_number,
            )
        if sort_by == "priority":
            prio = todo.priority.value if todo.priority else 999
            return (prio, todo.content.lower(), todo.line_number)
        if sort_by == "created":
            return (
                todo.created_date or date.min,
                todo.content.lower(),
                todo.line_number,
            )
        # default: due date -> created date -> priority -> file -> line
        due = todo.due_date_only if todo.due_date else date.max
        prio = todo.priority.value if todo.priority else 999
        source = str(todo.source.path) if todo.source else ""
        return (due, todo.created_date or date.min, prio, source, todo.line_number)

    return key


def bucketize(todos: list[Todo], f: TodoFilters) -> dict[str, list[Todo]]:
    """Group TODOS into due-date buckets (display order), applying hide/focus."""
    today = date.today()
    _, week_end = get_week_range()
    groups: dict[str, list[Todo]] = {name: [] for name in BUCKETS}
    for t in todos:
        groups[_bucket_of(t, today, week_end)].append(t)
    if f.hide_later:
        groups["DUE LATER"] = []
    if f.hide_no_date:
        groups["NO DUE DATE"] = []
    if f.focus and any(groups[g] for g in _EARLY):
        groups["DUE NEXT WEEK"] = []
    key = _sort_key(f.sort_by)
    for items in groups.values():
        items.sort(key=key)
    return groups


def _flatten(buckets: dict[str, list[Todo]]) -> list[Todo]:
    return [t for name in BUCKETS for t in buckets[name]]


def _print_buckets(buckets: dict[str, list[Todo]], widths) -> None:
    for name in BUCKETS:
        if buckets[name]:
            console.print(f"\n[bold yellow]{name}[/bold yellow]")
            for t in buckets[name]:
                _print_todo(t, indent=0, widths=widths)


def _file_label(t: Todo, with_notebook: bool = False) -> str:
    """A todo's source file as the by-file view names it: relative to its notebook
    (prefixed with the notebook's name when WITH_NOTEBOOK), else the display path."""
    from nb.cli.utils import get_display_path
    from nb.config import get_config

    path = t.source.path
    if t.source.type == "inbox":
        return path.name
    owner = get_config().notebook_for_path(path)
    if owner is not None:
        nb, rel = owner
        return f"{nb.name}/{rel.as_posix()}" if with_notebook else rel.as_posix()
    return get_display_path(path).as_posix()


def _print_plain_todo(t: Todo, indent: int = 0) -> None:
    if t.completed:
        box, content = "[green]x[/green]", f"[strikethrough]{escape(t.content)}[/]"
    else:
        box = "[yellow]^[/yellow]" if t.in_progress else "[dim]o[/dim]"
        content = escape(t.content)
    pad = "  " * indent
    console.print(f"  [dim]{t.id[:TODO_ID_DISPLAY_LEN]}[/dim] {pad}{box} {content}")
    for child in get_todo_children(t.id):
        _print_plain_todo(child, indent + 1)


def _print_by_file(todos: list[Todo], with_notebook: bool = False) -> None:
    """The by-file view (--files): each source file, then its todos in file order,
    with no due-date buckets and no columns."""
    by_file: dict[Any, list[Todo]] = {}
    for t in todos:
        by_file.setdefault(t.source.path, []).append(t)
    labeled = [
        (_file_label(items[0], with_notebook), items) for items in by_file.values()
    ]
    for label, items in sorted(labeled, key=lambda pair: pair[0].lower()):
        console.print(f"\n[blue]{escape(label)}[/blue]")
        for t in sorted(items, key=lambda t: t.line_number):
            _print_plain_todo(t)


def _paginate(
    blocks: list[dict[str, list[Todo]]], limit: int | None, offset: int
) -> tuple[list[dict[str, list[Todo]]], str | None]:
    """Apply OFFSET/LIMIT across BLOCKS in display order.

    Returns the sliced blocks (one per input block, possibly empty) and a status
    line, which is None when no slicing was asked for.
    """
    if limit is None and offset <= 0:
        return blocks, None
    ordered = [
        (i, name, t) for i, b in enumerate(blocks) for name in BUCKETS for t in b[name]
    ]
    total = len(ordered)
    window = ordered[offset:]
    if limit is not None:
        window = window[:limit]
    out: list[dict[str, list[Todo]]] = [{n: [] for n in BUCKETS} for _ in blocks]
    if not window:
        return out, f"[dim]No todos in range (offset {offset}, total {total}).[/dim]"
    for i, name, t in window:
        out[i][name].append(t)
    end = offset + len(window)
    return out, f"[dim]Showing {offset + 1}-{end} of {total} todos[/dim]"


def _copy(sections: list[tuple[str | None, dict[str, list[Todo]]]]) -> None:
    lines: list[str] = []
    count = 0
    for title, buckets in sections:
        if title:
            lines.append(f"# {title}")
        for name in BUCKETS:
            if buckets[name]:
                lines.append(f"## {name}")
                lines.extend(format_todo_as_checkbox(t) for t in buckets[name])
                count += len(buckets[name])
                lines.append("")
    if copy_to_clipboard("\n".join(lines).strip()):
        console.print(f"\n[dim]Copied {count} todos to clipboard.[/dim]")


def _list_todos(
    f: TodoFilters,
    limit: int | None = None,
    offset: int = 0,
    wide: bool = False,
    copy: bool = False,
    by_file: bool = False,
) -> None:
    """Flat listing: due-date buckets over everything F matches (no scope groups)."""
    todos = fetch_todos(f)
    if not todos:
        console.print("[dim]No todos found.[/dim]")
        return
    blocks, status = _paginate([bucketize(todos, f)], limit, offset)
    if status:
        console.print(status)
    buckets = blocks[0]
    visible = _flatten(buckets)
    if not visible:
        if not status:
            console.print("[dim]No todos found.[/dim]")
        return
    hide_notebook = f.notebooks is not None and len(f.notebooks) == 1
    if by_file:
        _print_by_file(visible, with_notebook=not hide_notebook)
    else:
        widths = _calculate_column_widths(
            visible, hide_notebook=hide_notebook, expand=wide
        )
        _print_buckets(buckets, widths)
    if copy:
        _copy([(None, buckets)])


def _list_scoped(
    f: TodoFilters,
    ctx,
    all_notebooks: bool = False,
    expand: bool = False,
    limit: int | None = None,
    offset: int = 0,
    wide: bool = False,
    copy: bool = False,
    by_file: bool = False,
    general: Literal["first", "hide", "only"] = "first",
) -> None:
    """Scoped listing: General, then the context's groups (see nb.core.todo_scope).

    GENERAL: "first" puts the general list on top, "hide" leaves it out (an explicit
    -n asked for that notebook, not for General), "only" shows nothing else (-g).
    """
    from nb.core.todo_scope import TodoGroup, plan_groups
    from nb.core.todos import get_inbox_path

    others: dict[str, int] = {}
    if general == "only":
        todos = fetch_todos(f, notebooks=None, source_path=get_inbox_path())
        groups = [TodoGroup("General", todos, kind="general")]
    else:
        if all_notebooks or ctx is None or ctx.source == "default":
            todos = fetch_todos(f)  # every notebook: the groups (or counts) need it
        else:
            todos = fetch_todos(f, notebooks=[ctx.notebook])
            if general == "first":
                todos += fetch_todos(f, notebooks=None, source_path=get_inbox_path())
        groups, others = plan_groups(
            todos, ctx, all_notebooks=all_notebooks, expand=expand
        )
        if general == "hide":
            groups = [g for g in groups if g.kind != "general"]

    shown = [g for g in groups if not g.collapsed and (g.todos or g.kind != "section")]
    collapsed = [g for g in groups if g.collapsed and g.todos]
    blocks, status = _paginate([bucketize(g.todos, f) for g in shown], limit, offset)
    if status:
        console.print(status)

    visible = [t for b in blocks for t in _flatten(b)]
    widths = _calculate_column_widths(visible or todos, hide_notebook=True, expand=wide)

    for g, buckets in zip(shown, blocks, strict=True):
        n = len(_flatten(buckets))
        if n == 0 and status:
            continue  # outside the requested page
        console.print(f"\n[bold cyan]━━ {g.title}[/bold cyan] [dim]({n})[/dim]")
        if n == 0:
            console.print("[dim]   nothing open[/dim]")
            continue
        if by_file:
            _print_by_file(_flatten(buckets))
        else:
            _print_buckets(buckets, widths)

    if collapsed:
        parts = " · ".join(f"{g.title} {len(g.todos)}" for g in collapsed)
        console.print(f"\n[dim]Also here: {parts}  (-e to expand)[/dim]")
    if others:
        parts = " · ".join(f"{name} {count}" for name, count in others.items())
        console.print(f"[dim]Other notebooks: {parts}  (-n NAME or --all)[/dim]")

    if copy:
        _copy([(g.title, b) for g, b in zip(shown, blocks, strict=True)])
