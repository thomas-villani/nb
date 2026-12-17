"""The MCP tool set (stage 7): thin adapters over nb.core / nb.index.

Every tool that takes `notebook` ("name" or "name/section", prefix/fuzzy matched as in the
todo TUI's move) uses it; without it, the server's working directory decides, as on the
command line (an MCP client such as Claude Code starts the server in the project), and
otherwise the default notebook. `readable_notebooks` (config) limits every tool.

Writes are logged to .nb/mcp.log (`nb mcp log`); notes an agent creates carry
`source: agent` frontmatter. Tools return text for the agent, including for "not found"
and other expected failures.
"""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from . import audit

if TYPE_CHECKING:
    from nb.core.context import NotebookContext
    from nb.models import Todo

    from .tools_memory import MemoryContext

TODO_ID_LEN = 6


class ToolProblem(Exception):
    """An expected failure, reported to the agent as text."""


# --------------------------------------------------------------------------- helpers


def _where(ctx: MemoryContext, notebook: str | None) -> NotebookContext:
    """The notebook (and section) a tool acts on."""
    from nb.core.context import NotebookContext, resolve_context

    if notebook:
        from nb.core.todo_scope import match_destination

        found = match_destination(notebook.strip().strip("/"))
        if found is None:
            names = ", ".join(
                n for n in ctx.config.notebook_names() if ctx.is_readable(n)
            )
            raise ToolProblem(
                f"No single notebook matches '{notebook}'. Notebooks: {names}"
            )
        here = NotebookContext(found[0], found[1], "flag")
    else:
        resolved = resolve_context()
        if resolved is None:
            raise ToolProblem(
                "No notebooks are registered (run `nb init` in a directory)."
            )
        here = resolved
    if not ctx.is_readable(here.notebook):
        raise ToolProblem(
            f"Notebook '{here.notebook}' is not available to this server."
        )
    return here


def _cwd_notebook() -> str | None:
    """The working directory's notebook, if it's inside one (no default fallback)."""
    from nb.core.context import context_from_path

    here = context_from_path(Path.cwd())
    return here.notebook if here is not None else None


def _refresh(notebook: str | None = None) -> None:
    """Pick up edits made outside nb (a stat per unchanged file)."""
    from nb.index.scanner import index_all_notes

    index_all_notes(notebook=notebook)


def _rel(ctx: MemoryContext, path: Path) -> str:
    """A path as the agent should see it (and can pass back to `read`)."""
    try:
        return path.resolve().relative_to(ctx.notes_root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def _log(ctx: MemoryContext, tool: str, target: str, summary: str) -> None:
    audit.log_write(
        ctx.notes_root,
        client=ctx.client,
        tool=tool,
        target=target,
        summary=summary,
        enabled=ctx.log_writes,
    )


def _todo_line(ctx: MemoryContext, t: Todo, where: bool = True) -> str:
    from nb.cli.todos.formatters import format_todo_as_checkbox

    line = f"{format_todo_as_checkbox(t)}  (id {t.id[:TODO_ID_LEN]}"
    if where and t.source is not None:
        line += f" · {_rel(ctx, t.source.path)}"
    return line + ")"


def _find_todo(todo_id: str) -> Todo:
    from nb.index.db import get_db
    from nb.index.todos_repo import get_todo_by_id

    todo_id = todo_id.strip()
    if len(todo_id) < 4:
        raise ToolProblem("Give at least 4 characters of the todo id.")
    found = get_todo_by_id(todo_id)
    if found:
        return found
    rows = get_db().fetchall("SELECT id FROM todos WHERE id LIKE ?", (f"{todo_id}%",))
    if len(rows) > 1:
        raise ToolProblem(f"Several todos start with '{todo_id}'; give more of the id.")
    found = get_todo_by_id(rows[0]["id"]) if rows else None
    if found is None:
        raise ToolProblem(
            f"No todo with id '{todo_id}'. List them with the todos tool."
        )
    return found


def _todo_destination(ctx: MemoryContext, target: str) -> tuple[Path, str]:
    """'general' | 'notebook[/section]' -> (todo file, label)."""
    from nb.core.daily import DAILY_DIR, ensure_daily
    from nb.core.todo_scope import todo_file_for
    from nb.core.todos import get_inbox_path

    if target.strip().lower() in ("general", "inbox"):
        path = get_inbox_path()
        if not path.exists():
            path.write_text("# Todo Inbox\n\n", encoding="utf-8")
        return path, "General"
    here = _where(ctx, target)
    if here.notebook == DAILY_DIR and not here.section:
        return ensure_daily(date.today(), DAILY_DIR), f"{DAILY_DIR} daily"
    return todo_file_for(here.notebook, here.section), here.label


# --------------------------------------------------------------------------- reading


def search(
    ctx: MemoryContext,
    query: str,
    notebook: str | None = None,
    all_notebooks: bool = False,
    limit: int = 10,
    since: str | None = None,
) -> str:
    """Ranked full-text search (BM25), scoped like `nb search`."""
    from nb.index.search import get_search
    from nb.utils.dates import parse_fuzzy_date

    if not query.strip():
        return "Empty query."
    limit = max(1, min(int(limit or 10), 50))
    if notebook:
        scope: str | None = _where(ctx, notebook).notebook
    elif all_notebooks:
        scope = None
    else:
        scope = _cwd_notebook()  # inside a notebook: just it; elsewhere: everything
        if scope is not None and not ctx.is_readable(scope):
            scope = None
    _refresh(scope)

    date_start = None
    if since:
        parsed = parse_fuzzy_date(since)
        if parsed is None:
            return f"Couldn't read the date '{since}'."
        date_start = parsed.isoformat()

    fetch = limit if not ctx.readable_notebooks else max(limit * 3, 30)
    results = get_search().search(
        query,
        k=fetch,
        filters={"notebook": scope} if scope else None,
        date_start=date_start,
        recency_boost=ctx.recency_boost,
        snippet_tokens=64,
    )
    results = [r for r in results if ctx.is_readable(r.notebook)][:limit]
    where = f" in {scope} (all_notebooks=true for everything)" if scope else ""
    if not results:
        return f"No notes match {query!r}{where}."

    lines = [f"{len(results)} result(s){where}:", ""]
    for i, r in enumerate(results, 1):
        title = r.title or Path(r.path).stem
        meta = " · ".join(x for x in (r.notebook, r.date) if x)
        lines.append(f"[{i}] {r.path} · {title!r}" + (f" ({meta})" if meta else ""))
        if r.snippet and r.snippet.strip():
            lines.append(r.snippet.strip())
        lines.append("")
    return "\n".join(lines).rstrip()


def read(ctx: MemoryContext, ref: str, notebook: str | None = None) -> str:
    """A note's content, found as `nb open` finds it."""
    from .tools_memory import read_note

    if notebook:
        try:
            ref = f"{_where(ctx, notebook).notebook}/{ref.strip()}"
        except ToolProblem as e:
            return str(e)
    return read_note(ctx, ref)


def list_notes(
    ctx: MemoryContext,
    notebook: str | None = None,
    section: str | None = None,
    limit: int = 100,
) -> str:
    """Notes of a notebook (or one of its sections), newest first."""
    from nb.index.db import get_db

    here = _where(ctx, notebook)
    section = (section or here.section or "").strip("/") or None
    _refresh(here.notebook)
    root = ctx.config.notebook_dir(here.notebook).resolve()

    rows = get_db().fetchall(
        "SELECT path, title, date, external, source_alias FROM notes WHERE notebook = ? "
        "ORDER BY date DESC, mtime DESC",
        (here.notebook,),
    )
    lines = []
    for row in rows:
        full = Path(row["path"])
        if not full.is_absolute():
            full = ctx.notes_root / full
        try:
            rel = full.resolve().relative_to(root).as_posix()
        except ValueError:
            rel = f"(member {row['source_alias']}) {full.name}"
        if section and not rel.startswith(f"{section}/"):
            continue
        bits = [rel]
        if row["title"] and row["title"] != full.stem:
            bits.append(repr(row["title"]))
        if row["date"]:
            bits.append(row["date"])
        lines.append("- " + " · ".join(bits))
    label = f"{here.notebook}/{section}" if section else here.notebook
    if not lines:
        return f"No notes in {label}."
    shown = lines[: max(1, int(limit or 100))]
    more = len(lines) - len(shown)
    head = f"{len(lines)} note(s) in {label} (read one with read('{here.notebook}/<path>')):"
    return "\n".join([head, *shown] + ([f"... and {more} more"] if more else []))


def today(ctx: MemoryContext, notebook: str | None = None) -> str:
    """Today's daily of a notebook, plus open todos from its earlier dailies."""
    from nb.core.daily import carry_over_todos, daily_path

    here = _where(ctx, notebook)
    path = daily_path(date.today(), here.notebook)
    out = [
        f"# {here.notebook} daily, {date.today().isoformat()} ({_rel(ctx, path)})",
        "",
    ]
    if path.exists():
        out.append(path.read_text(encoding="utf-8").strip())
    else:
        out.append("(no daily for today yet; append_daily creates it)")
    carried = carry_over_todos(notebook=here.notebook)
    if carried:
        out += ["", "## Open from earlier days", ""]
        out += [
            f"{_todo_line(ctx, c.todo, where=False)} from {c.day.isoformat()}"
            for c in carried
        ]
    return "\n".join(out)


def week(ctx: MemoryContext, notebook: str | None = None, offset: int = 0) -> str:
    """The dailies of a week (0 = this week, -1 = last week), oldest first."""
    from nb.core.daily import week_bounds, week_dailies

    here = _where(ctx, notebook)
    start, end = week_bounds(date.today(), int(offset or 0))
    days = week_dailies(here.notebook, offset=int(offset or 0))
    head = f"# {here.notebook}, week of {start.isoformat()} to {end.isoformat()}"
    if not days:
        return f"{head}\n\n(no dailies that week)"
    parts = [head]
    for day, path in days:
        parts += [
            "",
            f"## {day.strftime('%A')} {day.isoformat()}",
            "",
            path.read_text(encoding="utf-8").strip(),
        ]
    return "\n".join(parts)


def todos(
    ctx: MemoryContext,
    notebook: str | None = None,
    all_notebooks: bool = False,
    include_sections: bool = True,
) -> str:
    """Open todos, scoped like `nb todo`: General first, then the notebook."""
    from nb.core.todo_scope import plan_groups
    from nb.core.todos import get_inbox_path
    from nb.index.todos_repo import query_todos

    here = None if all_notebooks else _where(ctx, notebook)
    _refresh(None if here is None or here.source == "default" else here.notebook)
    if here is None or here.source == "default":
        found = query_todos(completed=False)
    else:
        found = query_todos(completed=False, notebooks=[here.notebook]) + query_todos(
            completed=False, source_path=get_inbox_path()
        )
    found = [
        t for t in found if t.source.type == "inbox" or ctx.is_readable(t.notebook)
    ]
    groups, others = plan_groups(
        found, here, all_notebooks=all_notebooks, expand=include_sections
    )

    out = []
    for g in groups:
        if not g.todos and g.kind == "section":
            continue
        out.append(f"## {g.title} ({len(g.todos)})")
        ordered = sorted(
            g.todos,
            key=lambda t: (
                t.due_date_only or date.max,
                str(t.source.path),
                t.line_number,
            ),
        )
        out += [_todo_line(ctx, t) for t in ordered] or ["(nothing open)"]
        out.append("")
    if others:
        out.append(
            "Other notebooks: "
            + ", ".join(f"{k} {v}" for k, v in sorted(others.items()))
        )
    return "\n".join(out).rstrip()


# --------------------------------------------------------------------------- writing


def append_daily(ctx: MemoryContext, text: str, notebook: str | None = None) -> str:
    """Append a timestamped line to today's daily (as `nb log`)."""
    from nb.core.daily import append_daily as _append
    from nb.core.notes import _reindex_note_after_edit

    text = (text or "").strip()
    if not text:
        return "Nothing to append."
    here = _where(ctx, notebook)
    stamp = datetime.now().strftime(
        f"{ctx.config.date_format} {ctx.config.time_format}"
    )
    path = _append(f"{stamp}: {text}", notebook=here.notebook)
    _reindex_note_after_edit(path, ctx.notes_root)
    _log(ctx, "append_daily", _rel(ctx, path), text)
    return f"Appended to {_rel(ctx, path)}."


def add_todo(ctx: MemoryContext, text: str, target: str | None = None) -> str:
    """Add a todo: to TARGET ('general', 'today', 'notebook[/section]'), else where
    `nb todo add` would put it from the working directory."""
    from nb.core.todo_scope import add_target, todo_file_for
    from nb.core.todos import (
        add_todo_to_daily_note,
        add_todo_to_inbox,
        add_todo_to_note,
    )

    text = " ".join((text or "").split())
    if not text:
        return "Empty todo."
    if target and target.strip().lower() == "today":
        here = _where(ctx, None)
        t = add_todo_to_daily_note(text, notebook=here.notebook)
        label = f"{here.notebook} daily"
    elif target:
        path, label = _todo_destination(ctx, target)
        t = (
            add_todo_to_inbox(text)
            if label == "General"
            else add_todo_to_note(text, path)
        )
    else:
        from nb.core.context import resolve_context

        dest = add_target(resolve_context())
        if dest.kind == "file" and dest.notebook:
            cwd_ctx = resolve_context()
            assert cwd_ctx is not None
            t = add_todo_to_note(text, todo_file_for(cwd_ctx.notebook, cwd_ctx.section))
        elif dest.kind == "daily":
            t = add_todo_to_daily_note(text, notebook=dest.notebook)
        else:
            t = add_todo_to_inbox(text)
        label = dest.label
    _log(ctx, "add_todo", label, text)
    return f"Added to {label}: {t.content} (id {t.id[:TODO_ID_LEN]})"


def complete_todo(ctx: MemoryContext, todo_id: str) -> str:
    """Mark a todo done (and its subtasks, if configured), in its file."""
    from nb.core.todos import set_todo_status_in_file
    from nb.index.todos_repo import get_todo_children, update_todo_completion
    from nb.models import TodoStatus

    t = _find_todo(todo_id)
    if not ctx.is_readable(t.notebook) and t.source.type != "inbox":
        return f"Todo {todo_id} is not available to this server."
    if t.completed:
        return f"Already done: {t.content}"

    def done(item: Todo) -> bool:
        line = set_todo_status_in_file(
            item.source.path,
            item.line_number,
            TodoStatus.COMPLETED,
            expected_content=item.content,
        )
        if line is None:
            return False
        update_todo_completion(item.id, True)
        return True

    try:
        if not done(t):
            return "The todo changed in its file since the last index; list todos again and retry."
    except PermissionError as e:
        return str(e)
    extra = 0
    if ctx.config.todo.auto_complete_children:
        stack = list(get_todo_children(t.id))
        while stack:
            child = stack.pop()
            if not child.completed and done(child):
                extra += 1
                stack.extend(get_todo_children(child.id))
    _log(ctx, "complete_todo", _rel(ctx, t.source.path), t.content)
    return f"Done: {t.content}" + (f" (and {extra} subtask(s))" if extra else "")


def move_todo(ctx: MemoryContext, todo_id: str, target: str) -> str:
    """Move a todo to 'general' or 'notebook[/section]' (its todo file)."""
    from nb.core.todos import move_todo as _move

    t = _find_todo(todo_id)
    if not ctx.is_readable(t.notebook) and t.source.type != "inbox":
        return f"Todo {todo_id} is not available to this server."
    path, label = _todo_destination(ctx, target)
    try:
        moved = _move(t.id, path)
    except (ValueError, PermissionError) as e:
        return f"Couldn't move it: {e}"
    _log(ctx, "move_todo", label, t.content)
    return f"Moved to {label}: {moved.content} (new id {moved.id[:TODO_ID_LEN]})"


def new_note(
    ctx: MemoryContext,
    title: str,
    content: str,
    notebook: str | None = None,
    section: str | None = None,
) -> str:
    """Create a note (named after TITLE) in a notebook/section; never overwrites."""
    from nb.core.clip import slugify
    from nb.core.notes import _reindex_note_after_edit

    from .provenance import mark_agent_note

    title = (title or "").strip()
    if not title:
        return "A note needs a title."
    here = _where(ctx, notebook)
    section = (section or here.section or "").strip("/") or None
    folder = (
        ctx.config.notebook_dir(here.notebook) / section
        if section
        else ctx.config.notebook_dir(here.notebook)
    )
    stem = slugify(title) or "note"
    path = folder / f"{stem}.md"
    n = 2
    while path.exists():
        path = folder / f"{stem}-{n}.md"
        n += 1
    body = (content or "").strip()
    if not body.lstrip().startswith("# "):
        body = f"# {title}\n\n{body}" if body else f"# {title}\n"
    text = mark_agent_note(
        f"---\ndate: {date.today().isoformat()}\n---\n\n{body}\n", ctx.client
    )
    folder.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    _reindex_note_after_edit(path, ctx.notes_root)
    _log(ctx, "new_note", _rel(ctx, path), title)
    return f"Created {_rel(ctx, path)}"


def add_file(
    ctx: MemoryContext,
    path: str,
    notebook: str | None = None,
    section: str | None = None,
    copy: bool = False,
) -> str:
    """Add a file or directory to a notebook (as `nb add`): referenced in place, or
    copied in with COPY. Non-markdown documents (PDF, DOCX, ...) become searchable."""
    from nb.core.links import add_linked_note, copy_into_notebook, is_indexable_file
    from nb.index.scanner import index_note, index_single_linked_note

    here = _where(ctx, notebook)
    section = (section or here.section or "").strip("/") or None
    src = Path(path).expanduser()
    if not src.is_absolute():
        src = Path.cwd() / src
    if not src.exists():
        return f"No such file or directory: {path}"
    src = src.resolve()
    if src.is_file() and not is_indexable_file(src):
        return f"Can't index {src.suffix or 'this kind of'} files: {path}"
    root = ctx.config.notebook_dir(here.notebook).resolve()
    if (src == root or root in src.parents) and (
        src.is_dir() or src.suffix.lower() == ".md"
    ):
        return f"Already part of {here.notebook}: {path}"
    where = f"{here.notebook}/{section}" if section else here.notebook
    if copy:
        try:
            dest = copy_into_notebook(src, here.notebook, section)
        except (FileNotFoundError, FileExistsError, ValueError) as e:
            return f"Couldn't copy it: {e}"
        if dest.is_file() and dest.suffix.lower() == ".md":
            index_note(dest)
        else:
            _refresh(here.notebook)
        _log(ctx, "add_file", where, f"copied {src}")
        return f"Copied {src.name} into {where} ({_rel(ctx, dest)})"
    try:
        linked = add_linked_note(src, notebook=here.notebook, section=section)
    except (FileNotFoundError, ValueError) as e:
        return f"Couldn't add it: {e}"
    count = index_single_linked_note(linked.alias, notebook=here.notebook)
    _log(ctx, "add_file", where, f"referenced {src}")
    return f"Added {src} to {where} as '{linked.alias}' ({count} file(s) indexed)"


# --------------------------------------------------------------------------- meetings


def _transcript_notes(ctx: MemoryContext) -> dict[str, tuple[Path, str | None]]:
    """Recording id -> (note path, notebook), from the index."""
    from nb.index.db import get_db

    out: dict[str, tuple[Path, str | None]] = {}
    for row in get_db().fetchall("SELECT path, notebook FROM notes"):
        p = Path(row["path"])
        out.setdefault(
            p.stem, (p if p.is_absolute() else ctx.notes_root / p, row["notebook"])
        )
    return out


def recordings(ctx: MemoryContext, notebook: str | None = None, limit: int = 30) -> str:
    """Transcribed recordings (newest first) and where their notes are."""
    rec_dir = ctx.config.nb_dir / "recordings"
    jsons = (
        sorted(rec_dir.glob("*.json"), key=lambda p: p.stem, reverse=True)
        if rec_dir.exists()
        else []
    )
    if not jsons:
        return "No transcribed recordings."
    scope = _where(ctx, notebook).notebook if notebook else None
    notes = _transcript_notes(ctx)
    lines = []
    for jp in jsons:
        note, nb_name = notes.get(jp.stem, (None, None))
        if scope and nb_name != scope:
            continue
        if nb_name and not ctx.is_readable(nb_name):
            continue
        where = (
            _rel(ctx, note)
            if note
            else "no note (get_transcript reads the raw transcript)"
        )
        lines.append(f"- {jp.stem} · {where}")
    if not lines:
        return f"No transcribed recordings in {scope}."
    return "\n".join(
        [f"{len(lines)} recording(s):", *lines[: max(1, int(limit or 30))]]
    )


def get_transcript(ctx: MemoryContext, recording_id: str) -> str:
    """A recording's note (summary, notes and transcript), else its raw transcript."""
    rid = (recording_id or "").strip().removesuffix(".md").removesuffix(".json")
    note, nb_name = _transcript_notes(ctx).get(rid, (None, None))
    if note is not None and note.exists():
        if not ctx.is_readable(nb_name):
            return f"Recording '{rid}' is not available to this server."
        return note.read_text(encoding="utf-8")

    rec_dir = ctx.config.nb_dir / "recordings"
    json_path = rec_dir / f"{rid}.json"
    if not json_path.exists():
        matches = (
            sorted(rec_dir.glob(f"*{rid}*.json")) if rec_dir.exists() and rid else []
        )
        if len(matches) != 1:
            names = ", ".join(m.stem for m in matches[:10])
            return f"No recording '{rid}'." + (
                f" Did you mean: {names}" if names else ""
            )
        json_path = matches[0]
    from nb.recorder.formatter import from_json

    loaded = from_json(json_path)
    speakers = loaded.speaker_names or {}
    out = [f"# Transcript {json_path.stem} (no note yet)", ""]
    for u in loaded.result.utterances:
        who = speakers.get(u.speaker) or f"Speaker {u.speaker}"
        mins, secs = divmod(int(u.start), 60)
        out.append(f"[{mins}:{secs:02d}] {who}: {u.text}")
    return "\n".join(out)
