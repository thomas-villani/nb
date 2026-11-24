"""The server context and the memory tools: remember, list_notebooks, read_note.

`read_note` backs the `read` tool; the rest of the tool set is in `tools.py`, and the
registration (per profile) in `register.py`.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from nb.config.models import Config

from . import audit, provenance


def ensure_memory_notebook(name: str) -> None:
    """Register the memory notebook if it isn't yet (on the first `remember`, not at
    server start, so a server that never remembers anything adds nothing to the config).
    """
    import sys

    from nb.config import add_notebook, get_config

    if get_config().get_notebook(name) is None:
        add_notebook(name)
        print(
            f"[nb-mcp] Created memory notebook '{name}'.", file=sys.stderr, flush=True
        )


@dataclass
class MemoryContext:
    """Resolved server settings shared by all memory tools."""

    config: Config
    memory_notebook: str
    readable_notebooks: list[str] = field(default_factory=list)  # [] => all
    recency_boost: float = 0.3
    default_limit: int = 6
    log_writes: bool = True
    client: str = "unknown"
    session: str = field(default_factory=lambda: uuid.uuid4().hex[:6])
    profile: str = "full"
    tools: list[str] = field(default_factory=list)  # registered tool names

    @property
    def notes_root(self) -> Path:
        return self.config.notes_root

    def is_readable(self, notebook: str | None) -> bool:
        """Whether a notebook is within the read allowlist (empty => all)."""
        if not self.readable_notebooks:
            return True
        return notebook in self.readable_notebooks


# --------------------------------------------------------------------------- #
# remember
# --------------------------------------------------------------------------- #
def remember(
    ctx: MemoryContext,
    content: str,
    tags: list[str] | None = None,
) -> str:
    """Append a memory to the memory notebook's note for today."""
    from nb.core.daily import ensure_daily
    from nb.core.notes import _reindex_note_after_edit

    content = (content or "").strip()
    if not content:
        return "Nothing to remember: content was empty."

    today = date.today()
    nb_name = ctx.memory_notebook
    ensure_memory_notebook(nb_name)

    # Today's daily in the memory notebook (as `nb today -n <memory notebook>`)
    path = ensure_daily(today, nb_name)

    text = path.read_text(encoding="utf-8")
    text = provenance.ensure_agent_frontmatter(text)
    block = provenance.build_memory_block(
        content,
        client=ctx.client,
        session=ctx.session,
        tags=tags,
        now=datetime.now(),
    )
    text = provenance.append_memory_block(text, block)
    path.write_text(text, encoding="utf-8")

    # Reindex inline so the memory is immediately recallable.
    _reindex_note_after_edit(path, ctx.notes_root)

    user_tags = [t.lstrip("#") for t in (tags or []) if t.strip()]
    tag_display = " ".join(
        f"#{t}" for t in [provenance.MEMORY_TAG, provenance.AGENT_TAG, *user_tags]
    )
    target = f"{nb_name}/{today.isoformat()}"
    audit.log_write(
        ctx.notes_root,
        client=ctx.client,
        tool="remember",
        target=target,
        summary=content,
        enabled=ctx.log_writes,
    )
    return f"Remembered in {target} ({tag_display})."


# --------------------------------------------------------------------------- #
# list_notebooks
# --------------------------------------------------------------------------- #
def list_notebooks(ctx: MemoryContext) -> str:
    """List notebooks (memory namespaces) with note counts."""
    from nb.core.notes import get_all_notes

    counts: dict[str, int] = {}
    for _path, _title, notebook, _tags in get_all_notes(notes_root=ctx.notes_root):
        if notebook:
            counts[notebook] = counts.get(notebook, 0) + 1

    lines: list[str] = []
    for nb in ctx.config.notebooks:
        if not ctx.is_readable(nb.name):
            continue
        n = counts.get(nb.name, 0)
        flags = []
        if nb.name == ctx.memory_notebook:
            flags.append("memory sink")
        suffix = f" [{', '.join(flags)}]" if flags else ""
        lines.append(f"- {nb.name} ({n} note{'s' if n != 1 else ''}){suffix}")

    # The memory notebook may not be registered yet if nothing was remembered.
    if ctx.is_readable(ctx.memory_notebook) and not any(
        nb.name == ctx.memory_notebook for nb in ctx.config.notebooks
    ):
        lines.append(f"- {ctx.memory_notebook} (0 notes) [memory sink]")

    return "\n".join(lines) if lines else "No notebooks found."


# --------------------------------------------------------------------------- #
# read_note
# --------------------------------------------------------------------------- #
def read_note(ctx: MemoryContext, ref: str) -> str:
    """Read the full content of a note by id or path."""
    from nb.core.note_parser import get_notebook_for_path
    from nb.core.notes import get_note_by_id

    ref = (ref or "").strip()
    if not ref:
        return "No note reference provided."

    notes_root = ctx.notes_root.resolve()

    # 1) Try id resolution (as returned in recall citations).
    path = get_note_by_id(ref, notes_root=ctx.notes_root)

    # 2) A path (absolute or relative to notes_root).
    if path is None:
        candidate = Path(ref)
        path = candidate if candidate.is_absolute() else ctx.notes_root / candidate

    # 3) Otherwise the `nb open` matcher: names, partial paths, titles, dates; the
    #    server's working directory (the client's project) is searched first.
    if not path.is_file():
        from nb.core.resolve import resolve_ref

        res = resolve_ref(ref, readable=ctx.is_readable)
        if res.path is not None:
            path = res.path
        elif res.matches:
            lines = [f"Several notes match '{ref}'; read one by path:"]
            lines += [f"- {c.label}  ({c.path})" for c in res.matches[:20]]
            return "\n".join(lines)
        elif res.suggestions:
            lines = [f"Note not found: {ref}. Closest:"]
            lines += [f"- {c.label}  ({c.path})" for c in res.suggestions]
            return "\n".join(lines)

    try:
        resolved = path.resolve()
    except OSError:
        return f"Could not resolve note: {ref}"

    # Never expose .nb internals (config, .env, index, logs).
    nb_dir = (notes_root / ".nb").resolve()
    if resolved == nb_dir or nb_dir in resolved.parents:
        return "Refusing to read internal .nb files."

    if not resolved.exists() or not resolved.is_file():
        return f"Note not found: {ref}"

    # Enforce the read allowlist by the note's notebook.
    notebook = get_notebook_for_path(resolved)
    if not ctx.is_readable(notebook):
        return f"Note '{ref}' is not readable by this server."

    return resolved.read_text(encoding="utf-8")
