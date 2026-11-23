"""Filesystem scanning and indexing for nb."""

from __future__ import annotations

import hashlib
import logging
import os
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from nb.config import get_config

if TYPE_CHECKING:
    from nb.config import LinkedNoteConfig
    from nb.models import Note
from nb.core.note_parser import get_note
from nb.core.todos import extract_todos, normalize_due_dates_in_file
from nb.core.walk import (
    compile_patterns,
    ignore_spec_for,
    read_patterns,
    walk_markdown,
)
from nb.index.db import Database, get_db
from nb.index.todos_repo import (
    delete_todos_for_source,
    get_todo_dates_for_source,
    upsert_todos_batch,
)
from nb.utils.hashing import make_note_hash, make_note_id, normalize_path

# Thread-local storage for database connections
_thread_local = threading.local()

_logger = logging.getLogger(__name__)


# Type alias for link tuples: (target, display, link_type, is_external)
LinkTuple = tuple[str, str, str, bool]


@dataclass
class NoteData:
    """Data extracted from a note file for indexing.

    This dataclass holds all the information extracted from a note file
    that is needed for database operations. It's used to share logic
    between index_note() and index_note_threadsafe().
    """

    note: Note
    full_path: Path
    content: str
    mtime: float | None
    todo_exclude: int
    all_links: list[LinkTuple]
    normalized_path: str
    note_id: str
    sections: list[str]


def _extract_note_data(path: Path, notes_root: Path) -> NoteData | None:
    """Extract all data from a note file needed for indexing.

    This function handles the common data extraction logic shared between
    index_note() and index_note_threadsafe().

    Args:
        path: Path to the note file.
        notes_root: The notes root directory.

    Returns:
        NoteData if successful, None if the note couldn't be parsed.
    """
    # Resolve full path first
    if path.is_absolute():
        full_path = path
    else:
        full_path = notes_root / path

    # Normalize relative due dates FIRST (e.g., @due(today) -> @due(2025-12-01))
    # This must happen before reading content/hash to avoid re-indexing next time
    normalize_due_dates_in_file(full_path)

    # mtime BEFORE reading: a write after this changes mtime, so an mtime that still
    # matches at the next scan proves the stored content is current (needs_reindex)
    try:
        mtime = full_path.stat().st_mtime
    except OSError:
        mtime = None

    # Now read the normalized content and compute hash
    note = get_note(path, notes_root)
    if not note:
        return None

    # Read the full content for storage and full-text search
    try:
        content = full_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        content = ""

    # Check for todo_exclude in frontmatter and extract links
    from nb.utils.markdown import (
        extract_all_links,
        extract_frontmatter_links,
        extract_todo_exclude,
        parse_note_file,
    )

    try:
        meta, body = parse_note_file(full_path)
        todo_exclude = 1 if extract_todo_exclude(meta) else 0
        # Extract all links from body (wiki + markdown) and frontmatter
        body_links = extract_all_links(body)
        frontmatter_links = extract_frontmatter_links(meta)
        all_links = body_links + frontmatter_links
    except Exception as e:
        _logger.warning("Failed to parse note %s: %s", path, e)
        todo_exclude = 0
        all_links = []

    # Get sections for path-based subdirectory hierarchy
    from nb.core.note_parser import get_sections_for_path

    sections = get_sections_for_path(note.path)

    # Compute normalized path and note ID
    normalized_path = normalize_path(note.path)
    note_id = make_note_id(note.path)

    return NoteData(
        note=note,
        full_path=full_path,
        content=content,
        mtime=mtime,
        todo_exclude=todo_exclude,
        all_links=all_links,
        normalized_path=normalized_path,
        note_id=note_id,
        sections=sections,
    )


def _persist_note_to_db(data: NoteData, db: Database) -> None:
    """Persist extracted note data to the database.

    This function handles the common database operations shared between
    index_note() and index_note_threadsafe().

    Args:
        data: The extracted note data.
        db: The database connection to use.
    """
    # Upsert note
    db.execute(
        """
        INSERT OR REPLACE INTO notes (id, path, title, date, notebook, content_hash, content, mtime, todo_exclude, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            data.note_id,
            data.normalized_path,
            data.note.title,
            data.note.date.isoformat() if data.note.date else None,
            data.note.notebook,
            data.note.content_hash,
            data.content,
            data.mtime,
            data.todo_exclude,
            datetime.now().isoformat(),
        ),
    )

    # Update tags
    db.execute("DELETE FROM note_tags WHERE note_path = ?", (data.normalized_path,))
    if data.note.tags:
        db.executemany(
            "INSERT INTO note_tags (note_path, tag) VALUES (?, ?)",
            [(data.normalized_path, tag) for tag in data.note.tags],
        )

    # Update links (using extracted links with full metadata)
    # Use INSERT OR IGNORE to handle duplicate target links in the same note
    db.execute("DELETE FROM note_links WHERE source_path = ?", (data.normalized_path,))
    if data.all_links:
        db.executemany(
            """INSERT OR IGNORE INTO note_links
               (source_path, target_path, display_text, link_type, is_external)
               VALUES (?, ?, ?, ?, ?)""",
            [
                (
                    data.normalized_path,
                    target,
                    display,
                    link_type,
                    1 if is_external else 0,
                )
                for target, display, link_type, is_external in data.all_links
            ],
        )

    # Update sections (path-based subdirectory hierarchy)
    db.execute("DELETE FROM note_sections WHERE note_path = ?", (data.normalized_path,))
    if data.sections:
        db.executemany(
            "INSERT INTO note_sections (note_path, section, depth) VALUES (?, ?, ?)",
            [
                (data.normalized_path, section, depth)
                for depth, section in enumerate(data.sections)
            ],
        )

    db.commit()


def _index_note_todos(
    data: NoteData,
    notes_root: Path,
    db: Database | None = None,
) -> None:
    """Index todos from a note.

    Args:
        data: The extracted note data.
        notes_root: The notes root directory.
        db: Optional database connection (for thread-safe operations).
    """
    config = get_config()
    inbox_path = (notes_root / config.todo.inbox_file).resolve()
    if data.full_path.resolve() == inbox_path:
        source_type = "inbox"
    else:
        source_type = "note"

    # Preserve dates before deleting (so we can restore them after re-indexing)
    if db:
        preserved_dates = get_todo_dates_for_source(data.full_path, db=db)
        delete_todos_for_source(data.full_path, db=db)
    else:
        preserved_dates = get_todo_dates_for_source(data.full_path)
        delete_todos_for_source(data.full_path)

    # Extract and index new todos (batch for performance)
    todos = extract_todos(
        data.full_path, source_type=source_type, notes_root=notes_root
    )
    if db:
        upsert_todos_batch(todos, db=db, preserved_dates=preserved_dates)
    else:
        upsert_todos_batch(todos, preserved_dates=preserved_dates)


def _get_thread_db() -> Database:
    """Get a thread-local database connection.

    Each thread gets its own SQLite connection to avoid thread-safety issues.
    """
    if not hasattr(_thread_local, "db"):
        from nb.index.db import Database, init_db

        config = get_config()
        _thread_local.db = Database(config.db_path)
        init_db(_thread_local.db)
    return _thread_local.db


def load_nbignore(notes_root: Path) -> list[str]:
    """Ignore patterns from ROOT/.nbignore (gitignore syntax)."""
    return read_patterns(notes_root / ".nbignore")


def should_ignore(path: Path, patterns: list[str], notes_root: Path) -> bool:
    """Whether PATH (absolute) matches PATTERNS, which are relative to NOTES_ROOT."""
    spec = compile_patterns(patterns)
    if spec is None:
        return False
    try:
        rel = path.relative_to(notes_root).as_posix()
    except ValueError:
        return False
    return spec.match_file(rel)


def scan_notes(notes_root: Path | None = None) -> list[Path]:
    """Native markdown files: everything under notes_root plus each notebook directory.

    Skips hidden files and directories, build/dependency directories, and whatever the
    owning directory's `.gitignore`, `.nbignore` or manifest `ignore` list excludes.
    Reference members (`nb add`) are not included; see scan_member_files.
    """
    config = get_config()
    if notes_root is None:
        notes_root = config.notes_root

    files: set[Path] = set()
    if notes_root.exists():
        files.update(walk_markdown(notes_root, ignore_spec_for(notes_root)))

    for nb in config.notebooks:
        root = config.notebook_root(nb)
        if not root.exists():
            continue
        spec = ignore_spec_for(root)
        try:
            root.relative_to(notes_root)
            inside = True
        except ValueError:
            inside = False
        if not inside:
            files.update(walk_markdown(root, spec))
        elif spec is not None:
            # Already walked from notes_root; apply this notebook's own ignores
            for f in [f for f in files if root in f.parents]:
                if spec.match_file(f.relative_to(root).as_posix()):
                    files.discard(f)

    return sorted(files)


def scan_member_files(
    notebook: str | None = None,
) -> list[tuple[Path, LinkedNoteConfig]]:
    """Files contributed by reference members, with the member they come from."""
    from nb.core.links import list_linked_notes, scan_linked_note_files

    result = []
    seen: set[Path] = set()
    for linked in list_linked_notes():
        if notebook and linked.notebook != notebook:
            continue
        for f in scan_linked_note_files(linked):
            if f not in seen:
                seen.add(f)
                result.append((f, linked))
    return result


def db_path(path: Path, notes_root: Path) -> str:
    """How a file's path is stored in the index: relative to notes_root when under it."""
    try:
        return normalize_path(path.relative_to(notes_root))
    except ValueError:
        return normalize_path(path)


def get_file_hash(path: Path) -> str:
    """Compute content hash for a file (raw bytes for non-text formats)."""
    from nb.core.links import TEXT_SUFFIXES

    if path.suffix.lower() not in TEXT_SUFFIXES:
        return hashlib.sha256(path.read_bytes()).hexdigest()[:8]
    content = path.read_text(encoding="utf-8")
    return make_note_hash(content)


def needs_reindex(path: Path, notes_root: Path | None = None) -> bool:
    """Check if a file needs to be reindexed.

    An unchanged mtime means unchanged content: the indexer records mtime *before*
    reading the file, so any later write moves it. Only when mtime differs is the
    content hashed, so a touched-but-identical file (or an mtime glitch) costs one
    hash, never a reindex. This keeps a no-change scan to a stat per file, cheap
    enough to run before every search.

    Returns True if:
    - File is not in the database
    - mtime differs and the content hash differs from the stored hash
    """
    if notes_root is None:
        notes_root = get_config().notes_root

    if not path.is_absolute():
        path = notes_root / path

    db = get_db()
    row = db.fetchone(
        "SELECT mtime, content_hash FROM notes WHERE path = ?",
        (db_path(path, notes_root),),
    )

    if not row:
        return True  # New file

    try:
        if row["mtime"] is not None and path.stat().st_mtime == row["mtime"]:
            return False
    except OSError:
        return True

    current_hash = get_file_hash(path)
    if row["content_hash"] == current_hash:
        return False  # Content unchanged, no reindex needed

    # Content changed (hash mismatch), needs reindex
    return True


def index_note(
    path: Path,
    notes_root: Path | None = None,
) -> None:
    """Index a single note file.

    Parses the note and its todos, storing them in the database.

    Args:
        path: Path to the note file.
        notes_root: Override notes root directory.

    """
    if notes_root is None:
        notes_root = get_config().notes_root

    # Extract all note data (handles path resolution, due date normalization, parsing)
    data = _extract_note_data(path, notes_root)
    if not data:
        return

    # Persist to database
    db = get_db()
    _persist_note_to_db(data, db)

    # Index todos
    _index_note_todos(data, notes_root)


def count_files_to_index(
    notes_root: Path | None = None,
    force: bool = False,
    notebook: str | None = None,
) -> int:
    """Count the number of files that need to be indexed.

    This is useful for progress reporting - call before index_all_notes()
    to know the total count.

    Args:
        notes_root: Override notes root directory
        force: If True, count all files (not just changed ones)
        notebook: If specified, only count files in this notebook

    Returns:
        Number of files that need indexing.
    """
    config = get_config()
    if notes_root is None:
        notes_root = config.notes_root

    note_files = _native_files(config, notes_root, notebook)
    member_files = [f for f, _ in scan_member_files(notebook)]
    all_files = note_files + member_files

    if force:
        return len(all_files)

    return len([path for path in all_files if needs_reindex(path, notes_root)])


def _native_files(config, notes_root: Path, notebook: str | None) -> list[Path]:
    """Native files of NOTEBOOK (all of scan_notes when None).

    A single notebook walks only its own directory, with the same ignores scan_notes
    applies there (its own, plus notes_root's when it sits under notes_root), minus
    files owned by a notebook nested inside it. Walking the whole root and asking
    notebook_for_path per file was the slow part of every scoped refresh.
    """
    if not notebook:
        return scan_notes(notes_root)
    nb = config.get_notebook(notebook)
    if nb is None:
        return []
    root = config.notebook_root(nb)
    if not root.exists():
        return []
    files = walk_markdown(root, ignore_spec_for(root))

    if root.is_relative_to(notes_root) and root != notes_root:
        outer = ignore_spec_for(notes_root)
        if outer is not None:
            files = [
                f
                for f in files
                if not outer.match_file(f.relative_to(notes_root).as_posix())
            ]

    nested = [
        str(r) + os.sep
        for other in config.notebooks
        if other.name != notebook
        and (r := config.notebook_root(other)) != root
        and r.is_relative_to(root)
    ]
    if nested:
        files = [f for f in files if not str(f).startswith(tuple(nested))]
    return files


def index_all_notes(
    notes_root: Path | None = None,
    force: bool = False,
    max_workers: int = 4,
    notebook: str | None = None,
    on_progress: Callable[[int], None] | None = None,
) -> int:
    """Index all notes in the notes root.

    Args:
        notes_root: Override notes root directory
        force: If True, reindex all files even if unchanged
        max_workers: Maximum number of parallel workers (default 4)
        notebook: If specified, only index files in this notebook
        on_progress: Optional callback called after each file is indexed.
            The callback receives the number of files indexed so far.

    Returns:
        Number of files indexed.

    """
    config = get_config()
    if notes_root is None:
        notes_root = config.notes_root

    note_files = _native_files(config, notes_root, notebook)

    # Reference members are few and usually small; index them sequentially
    member_count = 0
    native = set(note_files)
    for path, linked in scan_member_files(notebook):
        if path in native or not (force or needs_reindex(path, notes_root)):
            continue
        try:
            index_linked_note(
                path,
                notebook=linked.notebook,
                alias=linked.alias,
                notes_root=notes_root,
                sync=linked.sync,
                section=linked.section,
            )
            member_count += 1
            if on_progress:
                on_progress(1)
        except Exception as e:
            _logger.warning("Failed to index %s: %s", path, e)

    # Filter to files that need reindexing
    files_to_index = [
        path for path in note_files if force or needs_reindex(path, notes_root)
    ]

    if not files_to_index:
        return member_count

    # Small batches: sequential (thread setup isn't worth it)
    if len(files_to_index) <= 3:
        count = 0
        for path in files_to_index:
            try:
                index_note(path, notes_root)
                count += 1
                if on_progress:
                    on_progress(1)  # Advance by 1 (not cumulative count)
            except Exception as e:
                _logger.warning("Failed to index note %s: %s", path, e)
        return count + member_count

    # Parallel processing for larger batches
    count = member_count
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {
            executor.submit(index_note_threadsafe, path, notes_root): path
            for path in files_to_index
        }
        for future in as_completed(futures):
            path = futures[future]
            try:
                future.result()
                count += 1
                if on_progress:
                    on_progress(1)  # Advance by 1 (not cumulative count)
            except Exception as e:
                _logger.warning("Failed to index note %s: %s", path, e)

    return count


def index_note_threadsafe(
    path: Path,
    notes_root: Path,
) -> None:
    """Thread-safe version of index_note for use from background threads.

    Uses thread-local database connections to avoid SQLite threading issues.
    Call this instead of index_note() when indexing from a background thread.
    """
    if notes_root is None:
        notes_root = get_config().notes_root

    # Extract all note data (handles path resolution, due date normalization, parsing)
    data = _extract_note_data(path, notes_root)
    if not data:
        return

    # Persist to database using thread-local connection
    db = _get_thread_db()
    _persist_note_to_db(data, db)

    # Index todos (using thread-local db)
    _index_note_todos(data, notes_root, db=db)


def index_todos_from_file(path: Path, notes_root: Path | None = None) -> int:
    """Index todos from a single file.

    Returns the number of todos indexed.
    """
    if notes_root is None:
        notes_root = get_config().notes_root

    config = get_config()
    if not path.is_absolute():
        path = notes_root / path

    # Determine source type
    inbox_path = (notes_root / config.todo.inbox_file).resolve()
    if path.resolve() == inbox_path:
        source_type = "inbox"
    else:
        source_type = "note"

    # Preserve dates before deleting
    preserved_dates = get_todo_dates_for_source(path)

    # Delete existing todos for this file
    delete_todos_for_source(path)

    # Normalize relative due dates (e.g., @due(today) -> @due(2025-12-01))
    normalize_due_dates_in_file(path)

    # Extract and index new todos (batch for performance)
    todos = extract_todos(path, source_type=source_type, notes_root=notes_root)
    upsert_todos_batch(todos, preserved_dates=preserved_dates)

    return len(todos)


def remove_deleted_notes(
    notes_root: Path | None = None, notebook: str | None = None
) -> int:
    """Remove index entries whose file is gone, or whose member was removed.

    Also removes associated todos (the FTS index follows via triggers).

    Args:
        notes_root: Root path for notes. Defaults to config.notes_root.
        notebook: Optional notebook name to limit cleanup to.

    Returns the number of notes removed.
    """
    config = get_config()
    if notes_root is None:
        notes_root = config.notes_root

    db = get_db()
    if notebook:
        if config.get_notebook(notebook) is None:
            return 0
        rows = db.fetchall(
            "SELECT path, external FROM notes WHERE notebook = ?", (notebook,)
        )
    else:
        rows = db.fetchall("SELECT path, external FROM notes")

    member_paths: set[str] | None = None
    removed = 0
    for row in rows:
        full_path = notes_root / row["path"]  # absolute paths stay absolute
        gone = not full_path.exists()
        if not gone and row["external"]:
            if member_paths is None:
                member_paths = {db_path(f, notes_root) for f, _ in scan_member_files()}
            gone = row["path"] not in member_paths
        if gone:
            delete_todos_for_source(full_path)
            db.execute("DELETE FROM notes WHERE path = ?", (row["path"],))
            removed += 1

    if removed:
        db.commit()

    return removed


# =============================================================================
# Linked Note Indexing
# =============================================================================


def index_linked_note(
    path: Path,
    notebook: str,
    alias: str,
    notes_root: Path | None = None,
    todo_exclude: bool = False,
    sync: bool = True,
    section: str | None = None,
) -> None:
    """Index a single linked (external) note file.

    Args:
        path: Absolute path to the note file.
        notebook: Notebook name for the note.
        alias: Alias of the linked note source.
        notes_root: Override notes root directory.
        todo_exclude: Whether to exclude todos from this linked note.
        sync: Whether to sync changes (like normalizing due dates) back to the file.

    """
    if notes_root is None:
        notes_root = get_config().notes_root

    from nb.core.links import TEXT_SUFFIXES

    if path.suffix.lower() not in TEXT_SUFFIXES:
        _index_converted_member(path, notebook, alias, notes_root, section)
        return

    # mtime before reading (see _extract_note_data)
    try:
        mtime = path.stat().st_mtime
    except OSError:
        mtime = None

    note = get_note(path, notes_root)
    if not note:
        return

    # Override notebook for linked notes
    note.notebook = notebook

    try:
        content = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        content = ""

    # Determine effective todo_exclude with proper precedence:
    # 1. If frontmatter explicitly sets todo_exclude (true OR false), use that
    # 2. Otherwise, inherit from link config OR notebook config
    from nb.utils.markdown import (
        extract_all_links,
        extract_frontmatter_links,
        parse_note_file,
    )

    frontmatter_has_explicit_value = False
    frontmatter_exclude = False
    all_links: list[tuple[str, str, str, bool]] = []

    try:
        meta, body = parse_note_file(path)
        if "todo_exclude" in meta:
            frontmatter_has_explicit_value = True
            frontmatter_exclude = bool(meta.get("todo_exclude", False))
        # Extract all links from body (wiki + markdown) and frontmatter
        body_links = extract_all_links(body)
        frontmatter_links = extract_frontmatter_links(meta)
        all_links = body_links + frontmatter_links
    except Exception as e:
        _logger.debug("Failed to parse note frontmatter %s: %s", path, e)

    # Check notebook-level todo_exclude from config.yaml
    config = get_config()
    nb_config = config.get_notebook(notebook)
    notebook_exclude = nb_config.todo_exclude if nb_config else False

    # Precedence: frontmatter > link config/notebook config
    if frontmatter_has_explicit_value:
        # Frontmatter explicitly set - use its value (can be True OR False)
        effective_todo_exclude = frontmatter_exclude
    else:
        # Inherit from link config OR notebook config
        effective_todo_exclude = todo_exclude or notebook_exclude

    db = get_db()

    note_path = db_path(path, notes_root)
    note_id = make_note_id(path)

    # Upsert note with external flag and todo_exclude
    db.execute(
        """
        INSERT OR REPLACE INTO notes
        (id, path, title, date, notebook, content_hash, content, mtime, external, source_alias, todo_exclude, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            note_id,
            note_path,
            note.title,
            note.date.isoformat() if note.date else None,
            notebook,
            note.content_hash,
            content,
            mtime,
            1,  # external = True
            alias,
            1 if effective_todo_exclude else 0,
            datetime.now().isoformat(),
        ),
    )

    # Update tags
    db.execute("DELETE FROM note_tags WHERE note_path = ?", (note_path,))
    if note.tags:
        db.executemany(
            "INSERT INTO note_tags (note_path, tag) VALUES (?, ?)",
            [(note_path, tag) for tag in note.tags],
        )

    # Update links (using extracted links with full metadata)
    # Use INSERT OR IGNORE to handle duplicate target links in the same note
    db.execute("DELETE FROM note_links WHERE source_path = ?", (note_path,))
    if all_links:
        db.executemany(
            """INSERT OR IGNORE INTO note_links
               (source_path, target_path, display_text, link_type, is_external)
               VALUES (?, ?, ?, ?, ?)""",
            [
                (note_path, target, display, link_type, 1 if is_external else 0)
                for target, display, link_type, is_external in all_links
            ],
        )

    # Update sections for linked notes
    db.execute("DELETE FROM note_sections WHERE note_path = ?", (note_path,))
    if section:
        db.execute(
            "INSERT INTO note_sections (note_path, section, depth) VALUES (?, ?, ?)",
            (note_path, section, 0),
        )

    db.commit()

    # Also index todos from this file (batch for performance)
    # Preserve dates before deleting
    preserved_dates = get_todo_dates_for_source(path)
    delete_todos_for_source(path)

    # Normalize relative due dates if sync is enabled
    if sync:
        normalize_due_dates_in_file(path)

    todos = extract_todos(
        path,
        source_type="linked",
        external=True,
        alias=alias,
        notes_root=notes_root,
        notebook=notebook,
        sections_override=[section] if section else None,
    )
    upsert_todos_batch(todos, preserved_dates=preserved_dates)


def _index_converted_member(
    path: Path, notebook: str, alias: str, notes_root: Path, section: str | None
) -> None:
    """Index a non-markdown member (PDF, DOCX, ...) from its all2md conversion.

    Only the extracted text goes into the index; nothing is written next to the source.
    Converted documents carry no todos.
    """
    from nb.utils.convert import to_markdown_text

    try:
        mtime: float | None = path.stat().st_mtime  # before reading; see needs_reindex
    except OSError:
        mtime = None
    content = to_markdown_text(path)
    if content is None:
        return
    note_path = db_path(path, notes_root)
    db = get_db()
    db.execute(
        """
        INSERT OR REPLACE INTO notes
        (id, path, title, date, notebook, content_hash, content, mtime, external, source_alias, todo_exclude, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, 0, ?)
        """,
        (
            make_note_id(path),
            note_path,
            path.stem,
            datetime.fromtimestamp(mtime).date().isoformat() if mtime else None,
            notebook,
            get_file_hash(path),
            content,
            mtime,
            alias,
            datetime.now().isoformat(),
        ),
    )
    db.execute("DELETE FROM note_tags WHERE note_path = ?", (note_path,))
    db.execute("DELETE FROM note_links WHERE source_path = ?", (note_path,))
    db.execute("DELETE FROM note_sections WHERE note_path = ?", (note_path,))
    if section:
        db.execute(
            "INSERT INTO note_sections (note_path, section, depth) VALUES (?, ?, 0)",
            (note_path, section),
        )
    db.commit()


def index_single_linked_note(alias: str, notebook: str | None = None) -> int:
    """Index the files of one member and return how many there were."""
    from nb.core.links import get_linked_note, scan_linked_note_files

    linked = get_linked_note(alias, notebook=notebook)
    if not linked or not linked.path.exists():
        return 0
    files = scan_linked_note_files(linked)
    for file_path in files:
        index_linked_note(
            file_path,
            notebook=linked.notebook,
            alias=linked.alias,
            sync=linked.sync,
            section=linked.section,
        )
    return len(files)


def remove_linked_note_from_index(alias: str) -> int:
    """Remove all notes and todos from a linked source from the index.

    Args:
        alias: Alias of the linked note source.

    Returns:
        Number of notes removed.

    """
    db = get_db()
    cursor = db.execute(
        "DELETE FROM notes WHERE external = 1 AND source_alias = ?", (alias,)
    )
    db.execute("DELETE FROM todos WHERE source_alias = ?", (alias,))

    db.commit()

    return cursor.rowcount
