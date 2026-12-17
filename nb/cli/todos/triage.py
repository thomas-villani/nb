"""`nb todo triage`: walk a todo list and file, finish or drop each item.

The list is the general one by default, or a notebook's (optionally one section's)
open todos with `-n`.
"""

from __future__ import annotations

from pathlib import Path

from rich.markup import escape
from rich.prompt import Confirm, Prompt

from nb.cli.utils import console
from nb.config import get_config
from nb.models import Todo

from .formatters import TODO_ID_DISPLAY_LEN

ACTIONS = {
    "m": "move",
    "p": "progress",
    "d": "done",
    "x": "delete",
    "s": "skip",
    "q": "quit",
}


def _general_todos() -> list[Todo]:
    """Open top-level todos of the general list, in file order (freshly indexed)."""
    from nb.core.todos import get_inbox_path
    from nb.index.scanner import index_todos_from_file
    from nb.index.todos_repo import query_todos

    inbox = get_inbox_path()
    if not inbox.exists():
        return []
    index_todos_from_file(inbox)
    todos = query_todos(completed=False, source_path=inbox)
    return sorted(todos, key=lambda t: t.line_number)


def _notebook_todos(notebook: str, section: str | None) -> list[Todo]:
    """Open top-level todos of NOTEBOOK (or just SECTION), file by file in line order.

    Refreshes the notebook's index first: incremental, so it costs a stat per file and
    picks up what the previous action wrote.
    """
    from nb.core.todo_scope import is_general, todo_section
    from nb.index.scanner import index_all_notes, remove_deleted_notes
    from nb.index.todos_repo import query_todos

    remove_deleted_notes(notebook=notebook)
    index_all_notes(notebook=notebook)
    todos = [
        t
        for t in query_todos(completed=False, notebooks=[notebook])
        if not is_general(t) and (section is None or todo_section(t) == section)
    ]
    return sorted(todos, key=lambda t: (str(t.source.path).lower(), t.line_number))


def _open_todos(notebook: str | None, section: str | None) -> list[Todo]:
    if notebook is None:
        return _general_todos()
    return _notebook_todos(notebook, section)


def _where(t: Todo) -> str:
    """The todo's file relative to its notebook, with the line: 'clients/todo.md:12'."""
    owner = get_config().notebook_for_path(t.source.path)
    name = owner[1].as_posix() if owner is not None else t.source.path.name
    return f"{name}:{t.line_number}"


def _describe(t: Todo) -> str:
    bits = [f"[bold]{escape(t.content)}[/bold]"]
    if t.in_progress:
        bits.append("[yellow]in progress[/yellow]")
    if t.due_date:
        bits.append(f"[yellow]due {t.due_date_only}[/yellow]")
    if t.priority:
        bits.append(f"[magenta]p{t.priority.value}[/magenta]")
    if t.tags:
        bits.append("[cyan]" + " ".join(f"#{tag}" for tag in t.tags) + "[/cyan]")
    bits.append(f"[dim]{t.id[:TODO_ID_DISPLAY_LEN]}[/dim]")
    return "  ".join(bits)


def _ask_destination(default: str | None) -> tuple[str, str | None] | None:
    """Prompt for notebook[/section]; None to go back. Fuzzy-matches the notebook."""
    from nb.cli.utils import resolve_notebook
    from nb.core.context import split_notebook_ref
    from nb.utils.fuzzy import UserCancelled

    config = get_config()
    console.print(f"[dim]  notebooks: {', '.join(config.notebook_names())}[/dim]")
    while True:
        answer = Prompt.ask(
            escape("  Move to (notebook[/section], empty to go back)"),
            default=default or "",
            show_default=bool(default),
        ).strip()
        if not answer:
            return None
        name, section = split_notebook_ref(answer)
        try:
            resolved = name if config.get_notebook(name) else resolve_notebook(name)
        except UserCancelled:
            return None
        if not resolved:
            continue
        if section and not (config.notebook_dir(resolved) / section).is_dir():
            if not Confirm.ask(
                f"  '{section}' is not a section of {resolved} yet. Create it?",
                default=False,
            ):
                continue
        return resolved, section


def _already_in(t: Todo, notebook: str, section: str | None) -> bool:
    """True when T already sits in the todo file a move to NOTEBOOK/SECTION targets."""
    from nb.core.todo_scope import todo_file_for

    dest = todo_file_for(notebook, section, create=False)
    return dest.exists() and dest.resolve() == t.source.path.resolve()


def _move(t: Todo, notebook: str, section: str | None) -> Path:
    from nb.core.todo_scope import todo_file_for
    from nb.core.todos import move_todo

    dest = todo_file_for(notebook, section)
    move_todo(t.id, dest)
    return dest


def _done(t: Todo) -> bool:
    from nb.core.todos import toggle_todo_in_file
    from nb.index.todos_repo import update_todo_completion

    try:
        line = toggle_todo_in_file(
            t.source.path, t.line_number, expected_content=t.content
        )
    except PermissionError:  # a member added with --no-sync
        return False
    if line is None:
        return False
    update_todo_completion(t.id, True)
    return True


def _start(t: Todo) -> bool:
    """Mark T in progress ([^]) where it is; it stays on its list."""
    from nb.core.todos import set_todo_status_in_file
    from nb.index.todos_repo import update_todo_status
    from nb.models import TodoStatus

    try:
        line = set_todo_status_in_file(
            t.source.path,
            t.line_number,
            TodoStatus.IN_PROGRESS,
            expected_content=t.content,
        )
    except PermissionError:  # a member added with --no-sync
        return False
    if line is None:
        return False
    update_todo_status(t.id, TodoStatus.IN_PROGRESS)
    return True


def run_triage(notebook: str | None = None, section: str | None = None) -> None:
    """The interactive loop over the general list, or over NOTEBOOK[/SECTION].

    Each action re-reads the list, so line numbers stay true.
    """
    from nb.core.context import resolve_context

    general = notebook is None
    label = (
        "General"
        if notebook is None
        else f"{notebook}/{section}" if section else notebook
    )

    here = resolve_context()
    default_dest = here.label if here is not None and here.from_location else None
    if default_dest == label:
        default_dest = None  # moving a list's items into itself is no default

    if not _open_todos(notebook, section):
        if general:
            console.print("[dim]The general list is empty. Nothing to triage.[/dim]")
        else:
            console.print(f"[dim]Nothing open in {label}. Nothing to triage.[/dim]")
        return

    skipped: set[str] = set()
    started: set[str] = set()  # marked in progress this round: still here, but handled
    handled = 0
    while True:
        pending = [
            t for t in _open_todos(notebook, section) if t.id not in skipped | started
        ]
        if not pending:
            break
        t = pending[0]
        console.print(f"\n[cyan]{label}[/cyan] [dim]({len(pending)} left)[/dim]")
        console.print(f"  {_describe(t)}")
        if not general:
            console.print(f"  [dim]{escape(_where(t))}[/dim]")
        choice = Prompt.ask(
            escape("  [m]ove  [p] in progress  [d]one  [x] delete  [s]kip  [q]uit"),
            choices=list(ACTIONS),
            show_choices=False,
            default="s",
        )
        action = ACTIONS[choice]
        if action == "quit":
            break
        if action == "skip":
            skipped.add(t.id)
            continue
        if action == "move":
            dest = _ask_destination(default_dest)
            if dest is None:
                continue
            dest_label = f"{dest[0]}/{dest[1]}" if dest[1] else dest[0]
            if _already_in(t, *dest):
                console.print(f"  [dim]Already in {dest_label}'s todo file.[/dim]")
                continue
            try:
                path = _move(t, *dest)
            except (PermissionError, ValueError) as e:
                console.print(f"  [red]{escape(str(e))}; skipping.[/red]")
                skipped.add(t.id)
                continue
            console.print(
                f"  [green]Moved to {dest_label}[/green] [dim]({path.name})[/dim]"
            )
        elif action == "progress":
            if t.in_progress:
                console.print("  [dim]Already in progress[/dim]")
            elif _start(t):
                stays = "stays on General" if general else "stays where it is"
                console.print(f"  [yellow]In progress[/yellow] [dim]({stays})[/dim]")
            else:
                console.print("  [red]Could not update the file; skipping.[/red]")
                skipped.add(t.id)
                continue
            started.add(t.id)
        elif action == "done":
            if _done(t):
                console.print("  [green]Done[/green]")
            else:
                console.print("  [red]Could not update the file; skipping.[/red]")
                skipped.add(t.id)
                continue
        elif action == "delete":
            from . import _delete_todo_with_children

            if not _delete_todo_with_children(t, force=True):
                console.print("  [red]Could not update the file; skipping.[/red]")
                skipped.add(t.id)
                continue
            console.print("  [green]Deleted[/green]")
        handled += 1

    summary = f"Triaged {handled}"
    if skipped:
        summary += f", skipped {len(skipped)}"
    console.print(f"\n[dim]{summary}.[/dim]")
