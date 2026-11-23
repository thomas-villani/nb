"""`nb todo triage`: walk the general list and file, finish or drop each item."""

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


def _move(t: Todo, notebook: str, section: str | None) -> Path:
    from nb.core.todo_scope import todo_file_for
    from nb.core.todos import move_todo

    dest = todo_file_for(notebook, section)
    move_todo(t.id, dest)
    return dest


def _done(t: Todo) -> bool:
    from nb.core.todos import toggle_todo_in_file
    from nb.index.todos_repo import update_todo_completion

    line = toggle_todo_in_file(t.source.path, t.line_number, expected_content=t.content)
    if line is None:
        return False
    update_todo_completion(t.id, True)
    return True


def _start(t: Todo) -> bool:
    """Mark T in progress ([^]) where it is; it stays on the general list."""
    from nb.core.todos import set_todo_status_in_file
    from nb.index.todos_repo import update_todo_status
    from nb.models import TodoStatus

    line = set_todo_status_in_file(
        t.source.path, t.line_number, TodoStatus.IN_PROGRESS, expected_content=t.content
    )
    if line is None:
        return False
    update_todo_status(t.id, TodoStatus.IN_PROGRESS)
    return True


def run_triage() -> None:
    """The interactive loop. Each action re-reads the list, so line numbers stay true."""
    from nb.core.context import resolve_context

    here = resolve_context()
    default_dest = here.label if here is not None and here.from_location else None

    if not _general_todos():
        console.print("[dim]The general list is empty. Nothing to triage.[/dim]")
        return

    skipped: set[str] = set()
    started: set[str] = set()  # marked in progress this round: still here, but handled
    handled = 0
    while True:
        pending = [t for t in _general_todos() if t.id not in skipped | started]
        if not pending:
            break
        t = pending[0]
        console.print(f"\n[cyan]General[/cyan] [dim]({len(pending)} left)[/dim]")
        console.print(f"  {_describe(t)}")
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
            path = _move(t, *dest)
            label = f"{dest[0]}/{dest[1]}" if dest[1] else dest[0]
            console.print(f"  [green]Moved to {label}[/green] [dim]({path.name})[/dim]")
        elif action == "progress":
            if t.in_progress:
                console.print("  [dim]Already in progress[/dim]")
            elif _start(t):
                console.print(
                    "  [yellow]In progress[/yellow] [dim](stays on General)[/dim]"
                )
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

            _delete_todo_with_children(t, force=True)
            console.print("  [green]Deleted[/green]")
        handled += 1

    summary = f"Triaged {handled}"
    if skipped:
        summary += f", skipped {len(skipped)}"
    console.print(f"\n[dim]{summary}.[/dim]")
