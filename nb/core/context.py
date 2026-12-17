"""Resolve which notebook (and section) a command applies to.

Order, first match wins:

1. An explicit `-n notebook[/section]`.
2. The working directory is inside a notebook directory: that notebook, with the
   section taken from the path.
3. The working directory is inside a reference member (or a directory containing one):
   that member's notebook and section. Working in ~/repos/vizier resolves to
   python-projects/vizier when ~/repos/vizier/TODO.md is a member.
4. The default notebook (`default_notebook` in config, else `daily`, else the first).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from nb import config as _config
from nb.config import Config

Source = Literal["flag", "cwd", "member", "default"]


@dataclass(frozen=True)
class NotebookContext:
    notebook: str
    section: str | None
    source: Source

    @property
    def label(self) -> str:
        return f"{self.notebook}/{self.section}" if self.section else self.notebook

    @property
    def from_location(self) -> bool:
        """True when the working directory (not -n or the default) chose the notebook."""
        return self.source in ("cwd", "member")


def split_notebook_ref(ref: str) -> tuple[str, str | None]:
    """'notebook/section' -> ('notebook', 'section'); 'notebook' -> ('notebook', None)."""
    ref = ref.replace("\\", "/").strip("/")
    notebook, _, section = ref.partition("/")
    return notebook, section or None


def context_from_path(
    path: Path, config: Config | None = None
) -> NotebookContext | None:
    """Rules 2 and 3 for PATH (a directory or file), or None if neither applies."""
    config = config or _config.get_config()
    path = path.resolve()

    owner = config.notebook_for_path(path)
    if owner is not None:
        nb, rel = owner
        parts = rel.parts if path.is_dir() else rel.parts[:-1]
        return NotebookContext(nb.name, parts[0] if parts else None, "cwd")

    from nb.core.links import list_linked_notes

    # Too broad to claim: a file member sitting directly in one of these would make
    # every directory below it resolve to that notebook.
    too_broad = {Path.home().resolve()}

    best = None
    for ln in list_linked_notes():
        member = ln.path.resolve()
        member_dir = member if member.is_dir() else member.parent
        if member_dir in too_broad or member_dir.parent == member_dir:
            continue
        if path == member or path == member_dir or member_dir in path.parents:
            depth = len(member_dir.parts)
            if best is None or depth > best[0]:
                best = (depth, ln)
    if best is not None:
        ln = best[1]
        return NotebookContext(ln.notebook, ln.section, "member")
    return None


def resolve_context(
    notebook: str | None = None,
    cwd: Path | None = None,
    config: Config | None = None,
) -> NotebookContext | None:
    """The notebook context for a command. None only if no notebooks are registered.

    NOTEBOOK is an explicit `-n` value (exact name, optionally `name/section`); fuzzy
    matching of user input happens in the CLI layer before this is called.
    """
    config = config or _config.get_config()
    if notebook:
        name, section = split_notebook_ref(notebook)
        return NotebookContext(name, section, "flag")

    ctx = context_from_path(cwd or Path.cwd(), config)
    if ctx is not None:
        return ctx

    default = config.effective_default_notebook()
    return NotebookContext(default, None, "default") if default else None
