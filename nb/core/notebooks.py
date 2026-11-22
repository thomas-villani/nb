"""Notebook operations for nb."""

from __future__ import annotations

from pathlib import Path

from nb.config import get_config


def list_notebooks(notes_root: Path | None = None) -> list[str]:
    """List all notebook directories.

    Returns a list of notebook names (directory names directly under notes_root).
    Excludes hidden directories and .nb.
    """
    if notes_root is None:
        notes_root = get_config().notes_root

    if not notes_root.exists():
        return []

    notebooks = []
    for item in notes_root.iterdir():
        if item.is_dir() and not item.name.startswith("."):
            notebooks.append(item.name)

    return sorted(notebooks)


def get_notebook_notes(notebook: str, notes_root: Path | None = None) -> list[Path]:
    """List all notes in a specific notebook.

    Args:
        notebook: Name of the notebook
        notes_root: Override notes root directory

    Returns:
        List of paths to notes in the notebook.
        For internal notebooks: relative paths from notes_root.
        For external notebooks: absolute paths.

    """
    from nb.core.walk import notebook_markdown_files

    config = get_config()
    if notes_root is None:
        notes_root = config.notes_root

    nb_config = config.get_notebook(notebook)
    root = config.notebook_root(nb_config) if nb_config else notes_root / notebook
    notes = []
    for md_file in notebook_markdown_files(root):
        try:
            notes.append(md_file.relative_to(notes_root))
        except ValueError:
            notes.append(md_file)  # notebook outside notes_root: absolute path
    return notes


def get_notebook_notes_with_linked(
    notebook: str, notes_root: Path | None = None
) -> list[tuple[Path, bool, str | None]]:
    """List all notes in a specific notebook, including linked notes.

    Args:
        notebook: Name of the notebook (can include @ prefix for linked notebooks)
        notes_root: Override notes root directory

    Returns:
        List of (path, is_linked, alias) tuples for notes in the notebook.
        For linked notes, alias is the linked note alias; for regular notes, it's None.

    """
    from nb.core.links import list_linked_notes
    from nb.index.db import get_db

    config = get_config()
    if notes_root is None:
        notes_root = config.notes_root

    # Get regular notebook notes first
    regular_notes = get_notebook_notes(notebook, notes_root)
    results: list[tuple[Path, bool, str | None]] = [
        (p, False, None) for p in regular_notes
    ]

    # Build a map of paths to aliases for linked notes in this notebook
    path_to_alias: dict[str, str] = {}
    for ln in list_linked_notes():
        ln_notebook = ln.notebook
        if ln_notebook == notebook:
            # For single-file links, map the file path
            if ln.path.is_file():
                path_to_alias[str(ln.path.resolve())] = ln.alias
            else:
                # For directory links, we'll match by checking if path is under ln.path
                # Store the base path and alias for later matching
                path_to_alias[f"dir:{ln.path.resolve()}"] = ln.alias

    # Also check for linked notes with this notebook name
    db = get_db()
    rows = db.fetchall(
        "SELECT path FROM notes WHERE notebook = ? AND external = 1",
        (notebook,),
    )

    for row in rows:
        note_path = Path(row["path"])
        # Try to find the alias for this path
        alias = None
        resolved = (
            str(note_path.resolve()) if note_path.is_absolute() else str(note_path)
        )

        # Check direct path match
        if resolved in path_to_alias:
            alias = path_to_alias[resolved]
        else:
            # Check if it's under a linked directory
            for key, value in path_to_alias.items():
                if key.startswith("dir:"):
                    dir_path = key[4:]
                    try:
                        if note_path.is_absolute():
                            note_path.relative_to(dir_path)
                        alias = value
                        break
                    except ValueError:
                        continue

        results.append((note_path, True, alias))

    # Sort by path
    return sorted(results, key=lambda x: str(x[0]))


def create_notebook(name: str, notes_root: Path | None = None) -> Path:
    """Create a new notebook directory.

    Args:
        name: Name of the notebook (will be used as directory name)
        notes_root: Override notes root directory

    Returns:
        Path to the created notebook directory.

    Raises:
        FileExistsError: If the notebook already exists.

    """
    if notes_root is None:
        notes_root = get_config().notes_root

    notebook_path = notes_root / name

    if notebook_path.exists():
        raise FileExistsError(f"Notebook already exists: {name}")

    notebook_path.mkdir(parents=True)
    return notebook_path


def notebook_exists(name: str, notes_root: Path | None = None) -> bool:
    """Check if a notebook exists."""
    if notes_root is None:
        notes_root = get_config().notes_root

    notebook_path = notes_root / name
    return notebook_path.is_dir()


def get_notebook_stats(notebook: str, notes_root: Path | None = None) -> dict[str, int]:
    """Get statistics for a notebook.

    Returns:
        Dictionary with:
        - note_count: Number of notes
        - todo_count: Number of todos (requires indexing)

    """
    notes = get_notebook_notes(notebook, notes_root)
    return {
        "note_count": len(notes),
    }


def get_default_transcript_notebook() -> str:
    """Notebook for transcripts and recordings without a target: the default notebook.

    Raises:
        ValueError: If no notebooks are configured.

    """
    name = get_config().effective_default_notebook()
    if name is None:
        raise ValueError("No notebooks configured. Run 'nb init' to set up notebooks.")
    return name


def get_notebook_for_file(path: Path) -> str | None:
    """Determine which notebook a file belongs to.

    Checks both internal notebooks (under notes_root) and external notebooks.

    Args:
        path: Absolute path to the file

    Returns:
        Notebook name, or None if not in any notebook.

    """
    config = get_config()

    # Check external notebooks first (they have explicit paths)
    for nb in config.external_notebooks():
        if nb.path and path.is_relative_to(nb.path):
            return nb.name

    # Check internal notebooks (under notes_root)
    try:
        relative = path.relative_to(config.notes_root)
        if len(relative.parts) > 1:
            # First directory component is the notebook (only if file is in a subdirectory)
            return relative.parts[0]
        # File is in root of notes_root (e.g., ~/notes/quick.md) - no notebook
    except ValueError:
        pass

    return None


def merge_notebook(
    source: str,
    target: str,
    section: str | None = None,
    force: bool = False,
    dry_run: bool = False,
    notes_root: Path | None = None,
) -> list[tuple[Path, Path]]:
    """Merge all notes from source notebook into target notebook.

    Moves every note from the source notebook into the target. If section
    is provided, notes are placed under a subfolder with that name.

    Args:
        source: Name of the source notebook.
        target: Name of the target notebook.
        section: Optional subfolder name within target to place notes.
        force: If True, overwrite files that already exist at the destination.
        dry_run: If True, return planned moves without modifying anything.
        notes_root: Override notes root directory.

    Returns:
        List of (source_relative, dest_relative) path tuples for each moved note.

    Raises:
        ValueError: If notebooks are invalid, external, or identical.
        FileExistsError: If destination conflicts exist and force=False.

    """
    import sys

    config = get_config()
    if notes_root is None:
        notes_root = config.notes_root

    # Validate notebooks
    if source == target:
        raise ValueError("Cannot merge a notebook into itself.")

    source_config = config.get_notebook(source)
    target_config = config.get_notebook(target)

    if source_config and source_config.is_external:
        raise ValueError(
            f"Cannot merge external notebook '{source}'. "
            "Only internal notebooks can be merged."
        )
    if target_config and target_config.is_external:
        raise ValueError(
            f"Cannot merge into external notebook '{target}'. "
            "Only internal notebooks can be merged into."
        )

    if not notebook_exists(source, notes_root):
        raise ValueError(f"Source notebook '{source}' does not exist.")

    # Create target directory if it doesn't exist
    target_dir = notes_root / target
    if not dry_run:
        target_dir.mkdir(parents=True, exist_ok=True)

    # Get ALL files in source notebook (not just .md)
    source_dir = notes_root / source
    all_source_files: list[Path] = []
    for f in source_dir.rglob("*"):
        if not f.is_file():
            continue
        # Skip hidden files/directories
        try:
            rel_parts = f.relative_to(source_dir).parts
            if any(part.startswith(".") for part in rel_parts):
                continue
        except ValueError:
            continue
        all_source_files.append(f.relative_to(notes_root))

    if not all_source_files:
        raise ValueError(f"Source notebook '{source}' has no files to merge.")

    # Compute move plan: (source_relative, dest_relative) pairs
    moves: list[tuple[Path, Path]] = []
    conflicts: list[Path] = []

    for file_path in all_source_files:
        # file_path is relative to notes_root, e.g. "source/subdir/note.md"
        # Get the path within the source notebook
        rel_within_source = Path(*file_path.parts[1:])  # strip notebook prefix

        # Build destination path
        if section:
            dest_rel = Path(target) / section / rel_within_source
        else:
            dest_rel = Path(target) / rel_within_source

        # Check for conflicts
        if (notes_root / dest_rel).exists() and not force:
            conflicts.append(dest_rel)

        moves.append((file_path, dest_rel))

    if conflicts:
        conflict_list = "\n  ".join(str(c) for c in conflicts[:10])
        suffix = (
            f"\n  ... and {len(conflicts) - 10} more" if len(conflicts) > 10 else ""
        )
        raise FileExistsError(
            f"Destination conflicts ({len(conflicts)} files):\n  {conflict_list}{suffix}\n"
            "Use --force to overwrite."
        )

    if dry_run:
        return moves

    # Perform the moves
    import shutil

    from nb.index.db import get_db
    from nb.index.scanner import index_note
    from nb.index.todos_repo import delete_todos_for_source
    from nb.utils.hashing import normalize_path

    db = get_db()

    for source_rel, dest_rel in moves:
        source_full = notes_root / source_rel
        dest_full = notes_root / dest_rel

        # Create destination directory
        dest_full.parent.mkdir(parents=True, exist_ok=True)

        is_markdown = source_full.suffix.lower() == ".md"

        if is_markdown:
            # Text copy for markdown files + clean up DB entries
            content = source_full.read_text(encoding="utf-8")
            dest_full.write_text(content, encoding="utf-8")

            delete_todos_for_source(source_full)
            db.execute(
                "DELETE FROM notes WHERE path = ?",
                (normalize_path(source_rel),),
            )
        else:
            # Binary copy for non-markdown files (PDFs, images, CSVs, etc.)
            shutil.copy2(source_full, dest_full)

        # Delete source file
        source_full.unlink()

    db.commit()

    # Index markdown files at their new locations
    for _, dest_rel in moves:
        if (notes_root / dest_rel).suffix.lower() == ".md":
            index_note(notes_root / dest_rel, notes_root=notes_root)

    # Clean up empty directories in source notebook
    source_dir = notes_root / source
    if source_dir.exists():
        # Walk bottom-up removing empty directories
        for dirpath in sorted(source_dir.rglob("*"), reverse=True):
            if dirpath.is_dir():
                try:
                    dirpath.rmdir()  # Only succeeds if empty
                except OSError:
                    pass
        # Remove the source notebook directory itself if empty
        try:
            source_dir.rmdir()
        except OSError:
            pass

    # Git auto-commit (single commit for entire merge)
    if config.git.enabled and config.git.auto_commit:
        from nb.core.git import commit_all, is_git_repo

        if is_git_repo(notes_root):
            try:
                msg = f"Merge notebook '{source}' into '{target}'"
                if section:
                    msg += f" (section: {section})"
                commit_all(msg, notes_root=notes_root)
            except Exception as e:
                print(f"Warning: Git auto-commit failed: {e}", file=sys.stderr)

    return moves


def get_notebook_note_path(notebook: str, name: str) -> Path:
    """Path of note NAME (relative, `.md` optional) in NOTEBOOK. Dailies: nb.core.daily."""
    if not name.endswith(".md"):
        name = f"{name}.md"
    return get_config().notebook_dir(notebook) / name


def ensure_notebook_note(notebook: str, name: str) -> Path:
    """Note NAME in NOTEBOOK, created with a title from the filename if missing."""
    path = get_notebook_note_path(notebook, name)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        title = path.stem.replace("-", " ").replace("_", " ").title()
        path.write_text(f"---\ntitle: {title}\n---\n\n# {title}\n\n", encoding="utf-8")
    return path
