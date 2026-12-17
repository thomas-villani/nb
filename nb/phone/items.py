"""What a phone item becomes, decided here rather than in the Worker.

- `buy pruning shears`            -> todo in the general list
- `@tomato fix the trellis`       -> todo in that notebook's (section's) todo file;
  `@python-projects/vizier ...` names a section. The notebook is prefix/fuzzy matched;
  if nothing matches, the todo goes to the general list as typed.
- `n: idea ...` (or the form's Note toggle) -> a timestamped line in the default
  notebook's daily for the day it was captured; `n: @work ...` uses work's daily
- a link on its own              -> clipped, like a Raindrop item
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime

from nb.phone.client import PhoneItem

_NOTE_PREFIX = re.compile(r"^(?:n|note)\s*:\s*", re.IGNORECASE)
_TARGET = re.compile(r"^@([\w.-]+(?:/[\w./-]+)?)\s+(.+)$", re.DOTALL)
_BARE_URL = re.compile(r"^https?://\S+$")


@dataclass(frozen=True)
class Action:
    kind: str  # todo | note | clip
    text: str  # the todo / note text, or the URL
    target: str | None = None  # the '@...' as typed (notebook[/section])


def parse(item: PhoneItem) -> Action:
    text = item.text.strip()
    kind = "note" if item.kind == "note" else "todo"
    stripped = _NOTE_PREFIX.sub("", text, count=1)
    if stripped != text:
        kind, text = "note", stripped.strip()
    if kind == "todo" and _BARE_URL.match(text):
        return Action("clip", text)
    m = _TARGET.match(text)
    if m:
        return Action(kind, m.group(2).strip(), target=m.group(1))
    return Action(kind, text)


def captured_at(item: PhoneItem) -> datetime:
    """When the item was captured, in local time (now if the Worker's time is odd)."""
    try:
        dt = datetime.fromisoformat(item.created_at.replace("Z", "+00:00"))
    except ValueError:
        return datetime.now()
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone().replace(tzinfo=None)


def apply(item: PhoneItem) -> str:
    """Write ITEM into the notes; returns what it became, e.g. "todo -> General".

    A failed clip doesn't lose the link: it becomes a todo in the general list.
    """
    action = parse(item)
    if action.kind == "clip":
        return _clip(action.text)
    if action.kind == "note":
        return _note(action, captured_at(item))
    return _todo(action)


def _destination(action: Action) -> tuple[str, str | None] | None:
    from nb.core.todo_scope import match_destination

    return match_destination(action.target) if action.target else None


def _todo(action: Action) -> str:
    from nb.core.daily import DAILY_DIR
    from nb.core.todo_scope import todo_file_for
    from nb.core.todos import (
        add_todo_to_daily_note,
        add_todo_to_inbox,
        add_todo_to_note,
    )

    dest = _destination(action)
    if dest is None:
        # unresolved '@x' stays in the text, so nothing typed is lost
        text = f"@{action.target} {action.text}" if action.target else action.text
        add_todo_to_inbox(text)
        miss = f" (no notebook matches @{action.target})" if action.target else ""
        return f"todo -> General{miss}"
    notebook, section = dest
    if notebook == DAILY_DIR and not section:
        add_todo_to_daily_note(action.text, notebook=notebook)
        return f"todo -> {notebook} daily"
    add_todo_to_note(action.text, todo_file_for(notebook, section))
    return f"todo -> {notebook}/{section}" if section else f"todo -> {notebook}"


def _note(action: Action, when: datetime) -> str:
    from nb.config import get_config
    from nb.core.daily import append_daily
    from nb.core.notes import _reindex_note_after_edit

    config = get_config()
    dest = _destination(action)
    if dest is None:
        notebook = config.effective_default_notebook()
        text = f"@{action.target} {action.text}" if action.target else action.text
    else:
        notebook, text = dest[0], action.text
    if notebook is None:
        raise ValueError("No notebooks configured. Run 'nb init' to create one.")
    stamp = when.strftime(f"{config.date_format} {config.time_format}")
    path = append_daily(f"{stamp}: {text}", dt=when.date(), notebook=notebook)
    _reindex_note_after_edit(path, config.notes_root)
    return f"note -> {notebook} daily {when.date().isoformat()}"


def _clip(url: str) -> str:
    from nb.config import get_config
    from nb.core.clip import clip_url, save_clipped_note
    from nb.core.todos import add_todo_to_inbox

    notebook = get_config().inbox.default_notebook or None
    try:
        path = save_clipped_note(clip_url(url), notebook=notebook)
    except FileExistsError:
        return "clip: already clipped"
    except Exception as e:  # unreachable site, paywall, conversion error, ...
        add_todo_to_inbox(f"read {url}")
        return f"todo -> General (couldn't clip: {type(e).__name__})"
    return f"clip -> {notebook + '/' if notebook else ''}{path.name}"
