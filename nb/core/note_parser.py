"""Pure note parsing functions - no database dependencies.

This module extracts the parsing logic from notes.py to break the circular
dependency between nb.core.notes and nb.index.scanner.

Functions in this module:
- get_note(): Parse a note file into a Note model
- get_notebook_for_path(): Determine the notebook from a note's path
- get_sections_for_path(): Extract subdirectory sections from a note's path

These are pure parsing functions with no database or index layer dependencies.
"""

from __future__ import annotations

from pathlib import Path

from nb.config import get_config
from nb.models import Note
from nb.utils.hashing import make_note_hash, make_note_id
from nb.utils.markdown import (
    extract_date,
    extract_tags,
    extract_title,
    extract_wiki_links,
    parse_note_file,
)


def get_note(path: Path, notes_root: Path | None = None) -> Note | None:
    """Parse a note file into a Note model.

    Args:
        path: Path to the note (absolute or relative to notes_root)
        notes_root: Override notes root directory

    Returns:
        Note model, or None if file doesn't exist.

    """
    if notes_root is None:
        notes_root = get_config().notes_root

    # Resolve path
    if not path.is_absolute():
        full_path = notes_root / path
        relative_path = path
    else:
        full_path = path
        try:
            relative_path = path.relative_to(notes_root)
        except ValueError:
            # Path is outside notes_root
            relative_path = path

    if not full_path.exists():
        return None

    # Parse the file
    content = full_path.read_text(encoding="utf-8")
    meta, body = parse_note_file(full_path)

    # Extract metadata
    title = extract_title(meta, body, full_path)
    note_date = extract_date(meta, full_path)
    tags = extract_tags(meta, body)
    links = [link_path for link_path, _ in extract_wiki_links(body)]
    notebook = get_notebook_for_path(relative_path)
    content_hash = make_note_hash(content)

    return Note(
        id=make_note_id(relative_path),
        path=relative_path,
        title=title,
        date=note_date,
        tags=tags,
        links=links,
        notebook=notebook,
        content_hash=content_hash,
    )


def get_notebook_for_path(path: Path) -> str:
    """The notebook a note belongs to.

    PATH is absolute or relative to notes_root. The registered notebook whose directory
    contains it wins; otherwise the first directory under notes_root is used, so loose
    folders still group sensibly:

    - "daily/2025-11-26.md" -> "daily"
    - "projects/myapp/notes.md" -> "projects"
    - "standalone.md" -> "" (no notebook)
    """
    owner = get_config().notebook_for_path(path)
    if owner is not None:
        return owner[0].name
    parts = path.parts
    if path.is_absolute():
        try:
            parts = path.relative_to(get_config().notes_root).parts
        except ValueError:
            return ""
    if len(parts) > 1:
        return parts[0]
    return ""


def get_sections_for_path(path: Path) -> list[str]:
    """Subdirectories between a note's notebook directory and the file.

    Examples:
        - "projects/myapp/docs/api.md" -> ["myapp", "docs"]
        - "projects/readme.md" -> []
        - "standalone.md" -> []
    """
    owner = get_config().notebook_for_path(path)
    if owner is not None:
        return list(owner[1].parts[:-1])
    parts = path.parts
    if path.is_absolute():
        try:
            parts = path.relative_to(get_config().notes_root).parts
        except ValueError:
            return []
    if len(parts) <= 2:
        return []  # No subdirectories (just notebook/filename or just filename)
    # Skip first (notebook) and last (filename)
    return list(parts[1:-1])
