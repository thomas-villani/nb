"""Notebook operations for nb."""

from __future__ import annotations

from pathlib import Path

from nb.config import get_config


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
