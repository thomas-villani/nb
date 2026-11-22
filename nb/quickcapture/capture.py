"""Capture routing for quick-capture.

Resolves the selected location to a note and appends the captured text,
reusing the existing core todo helpers so captured items appear in `nb todo`
immediately (they upsert into the index DB).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from nb.config import get_config


@dataclass(frozen=True)
class Location:
    """A capture destination shown in the popup dropdown.

    ``notebook`` is ``None`` for the special "today's daily note" target;
    otherwise it is the name of a configured notebook.
    """

    label: str
    notebook: str | None


def list_locations() -> list[Location]:
    """Build the ordered list of capture destinations for the popup.

    The first entry is always today's daily note; the rest are the configured
    notebooks (excluding the built-in ``daily`` notebook, which the first entry
    already covers).
    """
    config = get_config()
    locations = [Location(label="Today (daily note)", notebook=None)]
    for name in config.notebook_names():
        if name == "daily":
            continue
        locations.append(Location(label=name, notebook=name))
    return locations


def _resolve_today_note(notebook: str | None) -> Path:
    """Today's daily in ``notebook`` (created if needed), as ``nb today -n``.

    ``None`` means the default notebook, not the working-directory context: the
    tray app's working directory says nothing about where a capture belongs.
    """
    from nb.core.daily import ensure_daily

    return ensure_daily(
        date.today(), notebook or get_config().effective_default_notebook()
    )


def capture_text(
    text: str, notebook: str | None = None, *, as_todo: bool = True
) -> str:
    """Append ``text`` to the chosen location and return a short summary.

    Args:
        text: The captured line (may include ``@due``/``@priority``/``#tags``).
        notebook: Destination notebook name, or ``None`` for today's daily note.
        as_todo: If ``True`` (default), write a ``- [ ]`` checkbox so it shows
            in ``nb todo``. If ``False``, append a timestamped plain line
            (like ``nb log``).

    Returns:
        A human-readable summary, e.g. ``"Added todo to 2026-06-21.md"``.

    Raises:
        ValueError: If ``text`` is empty after stripping.
    """
    text = (text or "").strip()
    if not text:
        raise ValueError("Nothing to capture: text was empty.")

    if as_todo:
        return _capture_todo(text, notebook)
    return _capture_plain(text, notebook)


def _capture_todo(text: str, notebook: str | None) -> str:
    from nb.core.todos import add_todo_to_note

    path = _resolve_today_note(notebook)
    add_todo_to_note(text, path)
    return f"Added todo to {notebook + '/' if notebook else ''}{path.name}"


def _capture_plain(text: str, notebook: str | None) -> str:
    from nb.core.daily import append_to_daily
    from nb.core.notes import _reindex_note_after_edit

    config = get_config()
    path = _resolve_today_note(notebook)
    dest = f"{notebook}/{path.name}" if notebook else path.name

    timestamp = datetime.now().strftime(f"{config.date_format} {config.time_format}")
    append_to_daily(path, f"{timestamp}: {text}")

    _reindex_note_after_edit(path, config.notes_root)
    return f"Logged to {dest}"
