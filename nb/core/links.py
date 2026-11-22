"""Reference members of notebooks (files and directories added with `nb add`).

Members are stored in each notebook's `.nb.toml` manifest (see `nb.core.manifest`), so
they survive an index rebuild. This module exposes them as `LinkedNoteConfig` objects,
with absolute paths, for the indexer and the todo code.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from nb import config as _config
from nb.config import LinkedNoteConfig
from nb.core.manifest import (
    Manifest,
    Member,
    load_manifest,
    portable_path,
    save_manifest,
)
from nb.core.walk import DEFAULT_IGNORE_DIRS

# Text formats indexed as-is; anything else is converted to markdown with all2md.
TEXT_SUFFIXES = {".md", ".markdown", ".txt"}


def _to_linked(member: Member, notebook: str, root: Path) -> LinkedNoteConfig:
    return LinkedNoteConfig(
        path=member.resolve(root),
        alias=member.name,
        notebook=notebook,
        recursive=member.recursive,
        sync=member.sync,
        section=member.section,
    )


def _notebook_manifest(notebook: str) -> tuple[Path, Manifest | None]:
    config = _config.get_config()
    nb = config.get_notebook(notebook)
    if nb is None:
        raise ValueError(f"Notebook '{notebook}' does not exist")
    root = config.notebook_root(nb)
    return root, load_manifest(root)


def list_linked_notes() -> list[LinkedNoteConfig]:
    """All reference members of all registered notebooks."""
    config = _config.get_config()
    result: list[LinkedNoteConfig] = []
    for nb in config.notebooks:
        root = config.notebook_root(nb)
        manifest = load_manifest(root)
        if manifest is None:
            continue
        result.extend(_to_linked(m, nb.name, root) for m in manifest.members)
    return result


def get_linked_note(alias: str, notebook: str | None = None) -> LinkedNoteConfig | None:
    """A member by name, optionally limited to one notebook."""
    for ln in list_linked_notes():
        if ln.alias == alias and (notebook is None or ln.notebook == notebook):
            return ln
    return None


def get_linked_note_in_notebook(notebook: str, alias: str) -> LinkedNoteConfig | None:
    return get_linked_note(alias, notebook=notebook)


def get_linked_notes_by_alias(alias: str) -> list[LinkedNoteConfig]:
    return [ln for ln in list_linked_notes() if ln.alias == alias]


def get_linked_note_by_path(path: Path) -> LinkedNoteConfig | None:
    """The member whose path is exactly PATH."""
    path = path.resolve()
    for ln in list_linked_notes():
        if ln.path.resolve() == path:
            return ln
    return None


def find_linked_note_for_path(file_path: Path) -> LinkedNoteConfig | None:
    """The member that is FILE_PATH or a directory containing it."""
    file_path = file_path.resolve()
    for ln in list_linked_notes():
        ln_path = ln.path.resolve()
        if file_path == ln_path:
            return ln
        if ln_path.is_dir() and ln_path in file_path.parents:
            return ln
    return None


def add_linked_note(
    path: Path,
    notebook: str,
    alias: str | None = None,
    section: str | None = None,
    recursive: bool = True,
    sync: bool = True,
) -> LinkedNoteConfig:
    """Add PATH to NOTEBOOK by reference (written to the notebook's manifest).

    Raises:
        FileNotFoundError: If PATH doesn't exist.
        ValueError: If the notebook doesn't exist, or PATH (or the name) is already a
            member.
    """
    path = path.expanduser().resolve()
    if not path.exists():
        raise FileNotFoundError(f"Path not found: {path}")

    root, manifest = _notebook_manifest(notebook)
    if manifest is None:
        manifest = Manifest(name=notebook)

    stored = portable_path(path, root)
    member = Member(
        path=stored,
        section=section or None,
        recursive=recursive,
        sync=sync,
        alias=alias or None,
    )
    for m in manifest.members:
        if m.resolve(root).resolve() == path:
            raise ValueError(f"Already in '{notebook}': {m.path}")
        if m.name == member.name:
            raise ValueError(
                f"Name '{member.name}' is already used in '{notebook}' by {m.path} "
                "(pick another with --alias)"
            )
    manifest.members.append(member)
    save_manifest(root, manifest)
    return _to_linked(member, notebook, root)


def remove_linked_note(alias: str, notebook: str | None = None) -> bool:
    """Remove a member (by name or path) from its notebook's manifest.

    Never touches the member's files. Returns False if nothing matched.
    """
    config = _config.get_config()
    removed = False
    for nb in config.notebooks:
        if notebook is not None and nb.name != notebook:
            continue
        root = config.notebook_root(nb)
        manifest = load_manifest(root)
        if manifest is None:
            continue
        member = manifest.find_member(alias, root)
        if member is None:
            continue
        manifest.members.remove(member)
        save_manifest(root, manifest)
        removed = True
    return removed


def update_linked_note_sync(
    alias: str, sync: bool, notebook: str | None = None
) -> bool:
    """Turn writing todo completions back to the member's source on or off."""
    config = _config.get_config()
    updated = False
    for nb in config.notebooks:
        if notebook is not None and nb.name != notebook:
            continue
        root = config.notebook_root(nb)
        manifest = load_manifest(root)
        member = manifest.find_member(alias, root) if manifest else None
        if manifest is None or member is None:
            continue
        member.sync = sync
        save_manifest(root, manifest)
        updated = True
    return updated


def copy_into_notebook(path: Path, notebook: str, section: str | None = None) -> Path:
    """Copy PATH (file or directory) into the notebook directory, making it a native member.

    Raises:
        FileNotFoundError: If PATH doesn't exist.
        FileExistsError: If the destination already exists.
    """
    path = path.expanduser().resolve()
    if not path.exists():
        raise FileNotFoundError(f"Path not found: {path}")
    root, _ = _notebook_manifest(notebook)
    dest_dir = root / section if section else root
    dest = dest_dir / path.name
    if dest.exists():
        raise FileExistsError(f"Already exists: {dest}")
    dest_dir.mkdir(parents=True, exist_ok=True)
    if path.is_dir():
        shutil.copytree(path, dest)
    else:
        shutil.copy2(path, dest)
    return dest


def is_indexable_file(path: Path) -> bool:
    """Whether a file can be indexed: text formats directly, others via all2md."""
    if path.suffix.lower() in TEXT_SUFFIXES:
        return True
    from nb.utils.convert import can_convert

    return can_convert(path)


def scan_linked_note_files(linked: LinkedNoteConfig) -> list[Path]:
    """Files to index for a member.

    A file member is indexed whatever its type (non-markdown is converted). Directory
    members contribute their markdown files, skipping hidden and build directories.
    """
    if not linked.path.exists():
        return []
    if linked.path.is_file():
        return [linked.path] if is_indexable_file(linked.path) else []

    pattern = "**/*.md" if linked.recursive else "*.md"
    files = []
    for f in linked.path.glob(pattern):
        rel_parts = f.relative_to(linked.path).parts
        if any(p.startswith(".") or p in DEFAULT_IGNORE_DIRS for p in rel_parts):
            continue
        files.append(f)
    return sorted(files)
