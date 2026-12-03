"""Shared utilities for CLI commands."""

from __future__ import annotations

import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING

from rich.console import Console
from rich.progress import (
    BarColumn,
    MofNCompleteColumn,
    Progress,
    SpinnerColumn,
    TaskProgressColumn,
    TextColumn,
    TimeElapsedColumn,
)

from nb.config import get_config, init_config

if TYPE_CHECKING:

    from nb.core.context import NotebookContext

# Main console for stdout (user-facing output)
console = Console(highlight=False)

# Stderr console for progress indicators (doesn't interfere with piped output)
stderr_console = Console(file=sys.stderr, highlight=False)

# Maximum stdin size (1MB) to prevent accidental huge input
MAX_STDIN_SIZE = 1024 * 1024


def get_stdin_content() -> str | None:
    """Read content from stdin if available (non-blocking check).

    Returns:
        Content from stdin stripped of leading/trailing whitespace,
        or None if stdin is a TTY (interactive terminal) or empty.

    Raises:
        SystemExit: If stdin contains binary data or exceeds size limit.
    """
    # If stdin is a TTY, user is typing interactively - no piped input
    if sys.stdin.isatty():
        return None

    try:
        content = sys.stdin.read()
    except UnicodeDecodeError:
        console.print("[red]Error: stdin appears to contain binary data.[/red]")
        console.print("[dim]Only text content can be piped to nb.[/dim]")
        raise SystemExit(1) from None

    if not content:
        return None

    # Check for binary content (null bytes are a strong indicator)
    if "\x00" in content:
        console.print("[red]Error: stdin appears to contain binary data.[/red]")
        console.print("[dim]Only text content can be piped to nb.[/dim]")
        raise SystemExit(1)

    # Check size limit
    if len(content) > MAX_STDIN_SIZE:
        console.print(
            f"[red]Error: stdin content exceeds size limit ({MAX_STDIN_SIZE // 1024}KB).[/red]"
        )
        console.print("[dim]Consider saving to a file and linking it instead.[/dim]")
        raise SystemExit(1)

    stripped = content.strip()
    return stripped if stripped else None


def get_clipboard_content() -> str | None:
    """Read content from the system clipboard.

    Returns:
        Content from clipboard stripped of leading/trailing whitespace,
        or None if clipboard is empty or unavailable.
    """
    try:
        import pyperclip

        content = pyperclip.paste()
        if not content:
            return None

        stripped = content.strip()
        return stripped if stripped else None
    except Exception as e:
        console.print(f"[yellow]Warning: Could not read clipboard: {e}[/yellow]")
        return None


def copy_to_clipboard(text: str) -> bool:
    """Copy text to the system clipboard.

    Args:
        text: The text to copy to clipboard.

    Returns:
        True if successful, False otherwise.
    """
    try:
        import pyperclip

        pyperclip.copy(text)
        return True
    except Exception as e:
        console.print(f"[yellow]Warning: Could not copy to clipboard: {e}[/yellow]")
        return False


@contextmanager
def spinner(description: str) -> Iterator[Callable[[str], None]]:
    """Context manager for a spinner with status updates.

    Usage:
        with spinner("Indexing notes") as update:
            for item in items:
                update(f"Processing {item}")
                process(item)

    Args:
        description: Initial description to show next to spinner.

    Yields:
        A function to update the status text.
    """
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=stderr_console,
        transient=True,
    ) as progress:
        task = progress.add_task(description, total=None)

        def update(new_description: str) -> None:
            progress.update(task, description=new_description)

        yield update


@contextmanager
def progress_bar(
    description: str,
    total: int,
    show_count: bool = True,
) -> Iterator[Callable[[int], None]]:
    """Context manager for a progress bar.

    Usage:
        with progress_bar("Indexing", total=100) as advance:
            for item in items:
                process(item)
                advance()  # or advance(5) to advance by 5

    Args:
        description: Description to show.
        total: Total number of items.
        show_count: Whether to show M/N count.

    Yields:
        A function to advance progress (default by 1).
    """
    columns = [
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(bar_width=30),
        TaskProgressColumn(),
    ]
    if show_count:
        columns.append(MofNCompleteColumn())
    columns.append(TimeElapsedColumn())

    with Progress(
        *columns,
        console=stderr_console,
        transient=True,
    ) as progress:
        task = progress.add_task(description, total=total)

        def advance(n: int = 1) -> None:
            progress.advance(task, n)

        yield advance


class MultiStageProgress:
    """Progress indicator for multi-stage operations.

    Usage:
        with MultiStageProgress() as mp:
            with mp.stage("Scanning files"):
                scan_files()

            with mp.stage("Indexing", total=100) as advance:
                for item in items:
                    index(item)
                    advance()

            with mp.stage("Syncing"):
                sync()
    """

    def __init__(self) -> None:
        from rich.progress import TaskID

        self._progress: Progress | None = None
        self._current_task: TaskID | None = None

    def __enter__(self) -> MultiStageProgress:
        self._progress = Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(bar_width=30),
            TaskProgressColumn(),
            MofNCompleteColumn(),
            TimeElapsedColumn(),
            console=stderr_console,
            transient=True,
        )
        self._progress.start()
        return self

    def __exit__(self, *args) -> None:
        if self._progress:
            self._progress.stop()

    @contextmanager
    def stage(
        self, description: str, total: int | None = None
    ) -> Iterator[Callable[[int], None]]:
        """Start a new stage in the multi-stage operation.

        Args:
            description: Stage description.
            total: If provided, shows a progress bar. Otherwise shows spinner.

        Yields:
            Function to advance progress (if total provided).
        """
        if not self._progress:
            raise RuntimeError("MultiStageProgress must be used as context manager")

        # Remove previous task if any
        if self._current_task is not None:
            self._progress.remove_task(self._current_task)

        self._current_task = self._progress.add_task(description, total=total)

        def advance(n: int = 1) -> None:
            if self._current_task is not None and self._progress is not None:
                self._progress.advance(self._current_task, n)

        try:
            yield advance
        finally:
            # Mark complete if it had a total
            if total is not None and self._current_task is not None:
                self._progress.update(self._current_task, completed=total)


FRONTMATTER_MAX_LINES = 6  # fields shown by print_note before "… N more"


def split_frontmatter(text: str) -> tuple[dict | None, str]:
    """(frontmatter fields, body) of a note's text; (None, text) when it has none.

    Only a leading `---` block that parses as a YAML mapping counts, so a note that
    merely opens with a horizontal rule is left alone.
    """
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None, text
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            import yaml

            try:
                meta = yaml.safe_load("\n".join(lines[1:i]))
            except yaml.YAMLError:
                return None, text
            if not isinstance(meta, dict):
                return None, text
            return meta, "\n".join(lines[i + 1 :]).lstrip("\n")
    return None, text


def _frontmatter_value(value: object) -> str:
    if isinstance(value, (list, tuple)):
        return ", ".join(_frontmatter_value(v) for v in value)
    if isinstance(value, dict):
        return ", ".join(f"{k}: {_frontmatter_value(v)}" for k, v in value.items())
    return " ".join(str(value).split())  # one line, however long the field is


def print_frontmatter(meta: dict) -> None:
    """Frontmatter as a few gray lines under a tag icon: one field per line, each cut
    to the terminal width, and at most FRONTMATTER_MAX_LINES of them."""
    from rich.text import Text

    fields = [(str(k), _frontmatter_value(v)) for k, v in meta.items()]
    fields = [(k, v) for k, v in fields if v and v != "None"]
    if not fields:
        return
    shown = fields[:FRONTMATTER_MAX_LINES]
    rows = [f"{key}: {value}" for key, value in shown]
    if len(fields) > len(shown):
        rest = ", ".join(key for key, _ in fields[len(shown) :])
        rows.append(f"… {len(fields) - len(shown)} more: {rest}")
    for i, row in enumerate(rows):
        lead = "🏷 " if i == 0 else "   "
        console.print(
            Text(lead + row, style="bright_black"), no_wrap=True, overflow="ellipsis"
        )
    console.print()


def print_note(path: Path) -> None:
    """Print a note's content to console with markdown formatting."""
    from rich.markdown import Markdown

    if not path.exists():
        console.print(f"[red]Note not found: {path}[/red]")
        raise SystemExit(1)

    content = path.read_text(encoding="utf-8")

    # Print header with path info
    console.print(f"[dim]─── {path.name} ───[/dim]\n")

    # Frontmatter gets its own compact rendering: as markdown its `---` fences
    # become horizontal rules and the fields run together into a heading.
    meta, body = split_frontmatter(content)
    if meta:
        print_frontmatter(meta)

    console.print(Markdown(body))
    console.print()


def ensure_setup() -> None:
    """Ensure nb is set up (creates config and directories on first run)."""
    config = get_config()
    if not config.nb_dir.exists():
        init_config(config.notes_root)


def find_todo(todo_id: str):
    """Find a todo by ID or ID prefix."""
    from nb.index.db import get_db
    from nb.index.todos_repo import get_todo_by_id

    # First try exact match
    t = get_todo_by_id(todo_id)
    if t:
        return t

    # Try prefix match
    db = get_db()
    rows = db.fetchall(
        "SELECT id FROM todos WHERE id LIKE ?",
        (f"{todo_id}%",),
    )

    if len(rows) == 1:
        return get_todo_by_id(rows[0]["id"])
    elif len(rows) > 1:
        console.print(
            f"[yellow]Multiple todos match '{todo_id}'. Be more specific.[/yellow]"
        )
        for row in rows[:5]:
            t = get_todo_by_id(row["id"])
            if t:
                console.print(f"  {row['id'][:6]}: {t.content[:50]}")
        return None

    return None


def get_notebook_display_info(notebook_name: str) -> tuple[str, str | None]:
    """Get display color and icon for a notebook.

    Args:
        notebook_name: Name of the notebook

    Returns:
        Tuple of (color, icon). Color defaults to "magenta", icon may be None.
    """
    config = get_config()
    nb_config = config.get_notebook(notebook_name)
    if nb_config:
        color = nb_config.color or "magenta"
        icon = nb_config.icon
    else:
        color = "magenta"
        icon = None
    return color, icon


def resolve_notebook(
    name: str, interactive: bool = True, allow_virtual: bool = False
) -> str | None:
    """Resolve a notebook name, with fuzzy matching if no exact match.

    Args:
        name: The notebook name to resolve.
        interactive: If True, prompt user to select from fuzzy matches.
        allow_virtual: If True, also accept virtual notebooks from linked notes.

    Returns:
        Resolved notebook name, or None if not found/cancelled.

    """
    from nb.utils.fuzzy import resolve_with_fuzzy

    config = get_config()

    # Get all notebook names
    notebook_names = [nb.name for nb in config.notebooks]

    # Include virtual notebooks from linked notes
    if allow_virtual:
        from nb.core.links import list_linked_notes

        for ln in list_linked_notes():
            nb_name = ln.notebook or ln.alias
            if nb_name not in notebook_names:
                notebook_names.append(nb_name)

    return resolve_with_fuzzy(
        name,
        notebook_names,
        item_type="notebook",
        interactive=interactive,
    )


def resolve_note_for_todo_filter(
    note_ref: str,
    notebook: str | None = None,
) -> tuple[str | None, str | None]:
    """Resolve a note reference for todo filtering.

    This handles:
    - Linked note aliases (e.g., "nbtodo" resolves to the linked file path)
    - Linked todo aliases (e.g., "mytodos" for linked todo files)
    - Regular notes (e.g., "notebook/note-name" or just "note-name")
    - Section syntax (e.g., "note::Section" or "notebook/note::Section")

    Args:
        note_ref: The note reference (name, path, or linked alias).
            Can include ::section for section filtering.
        notebook: Optional notebook to narrow search.

    Returns:
        Tuple of (path_pattern, section_pattern) where:
        - path_pattern is suitable for use in query_todos notes filter
        - section_pattern is the section to filter by (partial match)
        Either or both may be None if not found/specified.

    """
    from nb.core.links import get_linked_note, get_linked_note_in_notebook
    from nb.utils.hashing import normalize_path

    config = get_config()

    # Parse section from note_ref (e.g., "notebook/note::Section")
    section_pattern = None
    if "::" in note_ref:
        note_ref, section_pattern = note_ref.rsplit("::", 1)

    # Strip @ prefix if present
    check_ref = note_ref[1:] if note_ref.startswith("@") else note_ref

    # If notebook specified, check for linked note in that notebook first
    if notebook:
        linked = get_linked_note_in_notebook(notebook, check_ref)
        if linked:
            return (normalize_path(linked.path), section_pattern)

    # Check if it matches a linked note alias (from config or DB)
    # Pass notebook to constrain to that notebook if specified
    linked_note = get_linked_note(check_ref, notebook=notebook)
    if linked_note:
        return (normalize_path(linked_note.path), section_pattern)

    # Try to resolve as a regular note (only if no @ prefix)
    if not note_ref.startswith("@"):
        resolved_path = resolve_note_ref(note_ref, notebook=notebook)
        if resolved_path:
            # Return the path relative to notes_root for LIKE matching
            try:
                rel_path = resolved_path.relative_to(config.notes_root)
                return (normalize_path(rel_path), section_pattern)
            except ValueError:
                # External path, return full normalized path
                return (normalize_path(resolved_path), section_pattern)

    return (None, section_pattern)


def get_display_path(path: Path) -> Path:
    """Get a path suitable for display (relative to notes_root if possible).

    Args:
        path: Absolute or relative path to a note.

    Returns:
        Path relative to notes_root if possible, otherwise the original path.
    """
    config = get_config()
    try:
        return path.relative_to(config.notes_root)
    except ValueError:
        return path


def ensure_note_path(path: str | Path, notes_root: Path | None = None) -> Path:
    """Ensure path has .md extension and resolve to absolute path.

    Args:
        path: Path string or Path object (can be relative to notes_root).
        notes_root: Override notes root directory.

    Returns:
        Absolute path with .md extension.
    """
    if notes_root is None:
        notes_root = get_config().notes_root

    if isinstance(path, str):
        path = Path(path)

    if not path.suffix:
        path = path.with_suffix(".md")

    if not path.is_absolute():
        path = notes_root / path

    return path


def open_or_show_note(path: Path, show: bool = False, line: int | None = None) -> None:
    """Open a note in editor or print to console.

    Args:
        path: Absolute path to the note.
        show: If True, print note to console instead of opening editor.
        line: Optional line number to open the editor at.
    """
    from nb.core.notes import open_note

    if show:
        print_note(path)
    else:
        rel_path = get_display_path(path)
        console.print(f"[dim]Opening {rel_path}...[/dim]")
        open_note(path, line=line)


def _pick_note(header: str, cands: list, limit: int = 15) -> Path:
    """Numbered picker over resolver candidates; 0 cancels (raises UserCancelled)."""
    from rich.markup import escape
    from rich.prompt import Prompt

    from nb.utils.fuzzy import UserCancelled

    shown = cands[:limit]
    console.print(f"[yellow]{escape(header)}[/yellow]")
    for i, c in enumerate(shown, 1):
        title = (
            f"  [dim]{escape(c.title)}[/dim]"
            if c.title and c.title.lower() != c.stem.lower()
            else ""
        )
        console.print(f"  [cyan]{i}[/cyan]. {escape(c.label)}{title}")
    if len(cands) > limit:
        console.print(
            f"  [dim]... and {len(cands) - limit} more; type more of the name[/dim]"
        )
    console.print("  [dim]0[/dim]. Cancel")
    choice = Prompt.ask(
        "Select", choices=[str(i) for i in range(len(shown) + 1)], default="1"
    )
    if choice == "0":
        raise UserCancelled()
    return shown[int(choice) - 1].path


def resolve_note_ref(
    note_ref: str,
    notebook: str | None = None,
    ensure_exists: bool = True,
    create_daily: bool = False,
    interactive: bool = True,
) -> Path | None:
    """Resolve a note reference to an absolute path (the staged matcher in nb.core.resolve).

    REF can be a note name or partial path ("ideas", "clients/meet"), a leading notebook
    ("work/meet"), a member alias, a date ("friday": that day's daily), a title, or a
    path to a file. The working directory's notebook is searched first, then every
    notebook; `notebook` (-n) restricts the search to one.

    Args:
        note_ref: The reference as typed.
        notebook: Explicit notebook (-n); fuzzy-matched when not an exact name.
        ensure_exists: If False and nothing matches, return where a note named REF would
            be created (the notebook's directory, or the current section), instead of None.
        create_daily: If REF is a date, create that daily when missing.
        interactive: Show a picker for several matches, and "did you mean" for none.
            Non-interactive, several matches resolve to None.

    Returns:
        Absolute path, or None.

    Raises:
        UserCancelled: The user cancelled a picker.
    """
    from nb.core.resolve import resolve_ref

    config = get_config()

    if notebook and not config.get_notebook(notebook):
        from nb.core.context import split_notebook_ref

        name, _section = split_notebook_ref(notebook)
        resolved_nb = resolve_notebook(name, interactive=interactive)
        if not resolved_nb:
            return None
        notebook = resolved_nb

    res = resolve_ref(note_ref, notebook=notebook, create_daily=create_daily)

    if res.path is not None:
        return res.path
    if res.when is not None:  # a date whose daily doesn't exist
        if ensure_exists:
            return None
        from nb.core.daily import daily_path

        return daily_path(res.when, res.notebook)
    if res.matches and interactive:
        return _pick_note(f"Several notes match '{note_ref}':", res.matches)
    if res.suggestions and interactive and ensure_exists:
        return _pick_note(
            f"No note matching '{note_ref}'. Did you mean:", res.suggestions
        )
    if ensure_exists or res.matches:
        return None
    return _new_note_path(res.rel, res.notebook)


def _new_note_path(rel: str, notebook: str | None) -> Path | None:
    """Where `nb open REL` would create a note: the notebook (or current section)."""
    from nb.core.context import resolve_context

    config = get_config()
    here = resolve_context()
    if notebook and (here is None or here.notebook != notebook):
        here = resolve_context(notebook)
    if here is None:
        return None
    base = config.notebook_dir(here.notebook)
    if here.section and here.from_location:
        base = base / here.section
    path = base / rel.replace("\\", "/")
    return path if path.suffix else path.with_suffix(".md")


def resolve_cli_context(notebook: str | None = None) -> NotebookContext:
    """Notebook context for a command: `-n notebook[/section]` (fuzzy-matched) or the
    working directory, falling back to the default notebook. Exits if none applies."""
    from nb.core.context import resolve_context, split_notebook_ref

    if notebook:
        name, section = split_notebook_ref(notebook)
        resolved = resolve_notebook(name)
        if not resolved:
            console.print(f"[red]Notebook not found: {name}[/red]")
            raise SystemExit(1)
        notebook = f"{resolved}/{section}" if section else resolved

    ctx = resolve_context(notebook)
    if ctx is None:
        console.print(
            "[red]No notebooks yet. Run 'nb init' in a project directory.[/red]"
        )
        raise SystemExit(1)
    return ctx


def pull_from_phone_quietly() -> None:
    """The opportunistic phone pull at the start of `nb todo` / `nb today`: throttled,
    bounded to about a second, silent unless something came in (see nb.phone.pull)."""
    try:
        from nb.phone.pull import maybe_pull

        result = maybe_pull()
    except Exception:
        return
    if result is None:
        return
    n = len(result.written)
    if n:
        console.print(
            f"[dim]Pulled {n} item{'s' if n != 1 else ''} from your phone.[/dim]"
        )
    if result.deferred:
        console.print(
            f"[dim]{result.deferred} link{'s' if result.deferred != 1 else ''} from your "
            "phone to clip: nb phone pull[/dim]"
        )
    if result.failed or result.error:
        from rich.markup import escape

        problem = result.error or f"{len(result.failed)} phone item(s) failed"
        console.print(
            f"[yellow]{escape(problem)}[/yellow] [dim](nb phone pull for details)[/dim]"
        )
