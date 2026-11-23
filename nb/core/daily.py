"""Daily notes: one file per day per notebook.

Layout: `<notebook>/daily/YYYY-MM-DD.md`, one flat folder. The notebook named `daily` is
itself the folder of dailies, so its files sit at its root (`notes_root/daily/2026-11-21.md`,
not `daily/daily/...`).

Which notebook: an explicit name, else the context (see `nb.core.context`), which falls
back to the default notebook. Every daily read or write goes through this module so the
layout lives in one place.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import TYPE_CHECKING

from nb import config as _config

if TYPE_CHECKING:
    from nb.models import Todo

DAILY_DIR = "daily"


def _notebook_or_context(notebook: str | None) -> str:
    if notebook:
        return notebook
    from nb.core.context import resolve_context

    ctx = resolve_context()
    if ctx is None:
        raise ValueError("No notebooks configured. Run 'nb init' to create one.")
    return ctx.notebook


def daily_dir(notebook: str | None = None) -> Path:
    """The folder holding NOTEBOOK's dailies."""
    notebook = _notebook_or_context(notebook)
    root = _config.get_config().notebook_dir(notebook)
    return root if notebook == DAILY_DIR else root / DAILY_DIR


def daily_path(dt: date, notebook: str | None = None) -> Path:
    """Path of NOTEBOOK's daily for DT (it may not exist)."""
    return daily_dir(notebook) / f"{dt.isoformat()}.md"


def daily_template(dt: date) -> str:
    fmt = _config.get_config().daily_title_format
    return f"---\ndate: {dt.isoformat()}\n---\n\n# {dt.strftime(fmt)}\n\n"


def ensure_daily(dt: date, notebook: str | None = None) -> Path:
    """NOTEBOOK's daily for DT, created from the template on first use."""
    path = daily_path(dt, notebook)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(daily_template(dt), encoding="utf-8")
        from nb.core.git import auto_commit_file

        auto_commit_file(path, notes_root=_config.get_config().notes_root)
    return path


def append_to_daily(path: Path, content: str) -> None:
    """Append CONTENT to a daily as its own paragraph."""
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    sep = (
        ""
        if not text or text.endswith("\n\n")
        else ("\n" if text.endswith("\n") else "\n\n")
    )
    with path.open("a", encoding="utf-8") as f:
        f.write(f"{sep}{content}\n")


def append_daily(
    content: str, dt: date | None = None, notebook: str | None = None
) -> Path:
    """Append CONTENT to NOTEBOOK's daily for DT (default today); returns the path."""
    path = ensure_daily(dt or date.today(), notebook)
    append_to_daily(path, content)
    return path


def parse_daily_date(path: Path) -> date | None:
    """The date of a daily file named YYYY-MM-DD.md, else None."""
    try:
        return date.fromisoformat(path.stem)
    except ValueError:
        return None


def list_dailies(
    notebook: str | None = None,
    start: date | None = None,
    end: date | None = None,
) -> list[tuple[date, Path]]:
    """NOTEBOOK's existing dailies in [START, END], newest first."""
    folder = daily_dir(notebook)
    if not folder.is_dir():
        return []
    found = []
    for f in folder.glob("*.md"):
        dt = parse_daily_date(f)
        if dt is None or (start and dt < start) or (end and dt > end):
            continue
        found.append((dt, f))
    found.sort(reverse=True)
    return found


def notebooks_with_daily(dt: date) -> list[tuple[str, Path]]:
    """(notebook, path) for every registered notebook that has a daily for DT."""
    out = []
    for nb in _config.get_config().notebooks:
        path = daily_path(dt, nb.name)
        if path.exists():
            out.append((nb.name, path))
    return out


def week_bounds(dt: date, offset: int = 0) -> tuple[date, date]:
    """Monday and Sunday of DT's week, shifted by OFFSET weeks (-1 = last week)."""
    from nb.utils.dates import get_week_range

    return get_week_range(dt + timedelta(weeks=offset))


def week_dailies(
    notebook: str | None = None, dt: date | None = None, offset: int = 0
) -> list[tuple[date, Path]]:
    """NOTEBOOK's dailies for the week of DT (default today), oldest first."""
    start, end = week_bounds(dt or date.today(), offset)
    return sorted(list_dailies(notebook, start, end))


@dataclass
class CarriedTodo:
    todo: Todo
    day: date
    path: Path


def carry_over_todos(
    dt: date | None = None, notebook: str | None = None
) -> list[CarriedTodo]:
    """Open todos from all of NOTEBOOK's dailies before DT, oldest first.

    Nothing expires: an unfinished item keeps showing until it is done, moved or
    deleted. A read-time view: nothing is copied, so completing an item marks it in its
    original daily. Files are parsed directly, so the view is current without an index
    pass; a file with no open checkbox is skipped after a plain text check.
    """
    from nb.core.todos import extract_todos

    dt = dt or date.today()
    carried = []
    for day, path in sorted(list_dailies(notebook, None, dt - timedelta(days=1))):
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if "[ ]" not in text and "[^]" not in text:
            continue
        for todo in extract_todos(path):  # flat; children are listed too
            if not todo.completed:
                carried.append(CarriedTodo(todo=todo, day=day, path=path))
    return carried
