"""Notebook manifests (`.nb.toml`).

A notebook is a directory containing `.nb.toml`. The manifest is the source of truth
for what belongs to the notebook beyond its own markdown files:

    name = "python-projects"
    ignore = ["scratch/**"]

    [[members]]
    path = "~/repos/vizier/TODO.md"
    section = "vizier"

Members are files or directories added by reference with `nb add`. Paths inside the
notebook are stored relative to it, paths under the home directory with `~`, and
anything else as an absolute path.
"""

from __future__ import annotations

import json
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

MANIFEST_NAME = ".nb.toml"


@dataclass
class Member:
    """A file or directory added to a notebook by reference."""

    path: str  # As stored in the manifest (relative, ~-prefixed or absolute)
    section: str | None = None
    recursive: bool = True  # Directories: include subdirectories
    sync: bool = True  # Write todo completions back to the source file
    alias: str | None = None  # Short name; defaults to the file/directory name

    @property
    def name(self) -> str:
        """Short name used to refer to the member (`nb remove <name>`)."""
        if self.alias:
            return self.alias
        return Path(self.path.rstrip("/\\")).stem

    def resolve(self, root: Path) -> Path:
        """Absolute path of the member for a notebook rooted at ROOT."""
        p = Path(self.path).expanduser()
        return p if p.is_absolute() else root / p


@dataclass
class Manifest:
    """Parsed contents of a notebook's `.nb.toml`."""

    name: str
    ignore: list[str] = field(default_factory=list)
    members: list[Member] = field(default_factory=list)
    # `nb sync`: files to include beyond notes and source (gitignore syntax, ! excludes)
    sync: list[str] = field(default_factory=list)

    def find_member(self, ref: str, root: Path) -> Member | None:
        """Find a member by name, stored path or resolved path."""
        try:
            target: Path | None = Path(ref).expanduser().resolve()
        except OSError:
            target = None
        for m in self.members:
            if ref in (m.name, m.path):
                return m
            if target is not None and m.resolve(root).resolve() == target:
                return m
        return None


def manifest_path(root: Path) -> Path:
    return root / MANIFEST_NAME


def portable_path(path: Path, root: Path) -> str:
    """How PATH is stored in ROOT's manifest: relative, ~-prefixed or absolute."""
    path = path.resolve()
    try:
        return path.relative_to(root.resolve()).as_posix()
    except ValueError:
        pass
    try:
        return "~/" + path.relative_to(Path.home().resolve()).as_posix()
    except ValueError:
        return path.as_posix()


# Parsed manifests keyed by file, invalidated by mtime. Manifests are read on hot paths
# (todo listing, context resolution), so avoid re-parsing within a process.
_cache: dict[Path, tuple[int, Manifest]] = {}


def load_manifest(root: Path) -> Manifest | None:
    """Read ROOT/.nb.toml, or None if there isn't one (or it can't be parsed)."""
    path = manifest_path(root)
    try:
        mtime = path.stat().st_mtime_ns
    except OSError:
        return None
    cached = _cache.get(path)
    if cached and cached[0] == mtime:
        return cached[1]
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return None

    members = []
    for item in data.get("members", []):
        if not isinstance(item, dict) or not item.get("path"):
            continue
        members.append(
            Member(
                path=str(item["path"]),
                section=item.get("section") or None,
                recursive=bool(item.get("recursive", True)),
                sync=bool(item.get("sync", True)),
                alias=item.get("alias") or None,
            )
        )
    sync = data.get("sync", [])
    manifest = Manifest(
        name=str(data.get("name") or root.name),
        ignore=[str(g) for g in data.get("ignore", [])],
        members=members,
        sync=[str(g) for g in sync] if isinstance(sync, list) else [],
    )
    _cache[path] = (mtime, manifest)
    return manifest


def _toml_str(value: str) -> str:
    # JSON string escapes are valid TOML basic-string escapes
    return json.dumps(value, ensure_ascii=False)


def dumps_manifest(manifest: Manifest) -> str:
    """Serialize a manifest to TOML."""
    lines = [f"name = {_toml_str(manifest.name)}"]
    if manifest.ignore:
        globs = ", ".join(_toml_str(g) for g in manifest.ignore)
        lines.append(f"ignore = [{globs}]")
    if manifest.sync:
        globs = ", ".join(_toml_str(g) for g in manifest.sync)
        lines.append(f"sync = [{globs}]")
    for m in manifest.members:
        lines += ["", "[[members]]", f"path = {_toml_str(m.path)}"]
        if m.alias:
            lines.append(f"alias = {_toml_str(m.alias)}")
        if m.section:
            lines.append(f"section = {_toml_str(m.section)}")
        if not m.recursive:
            lines.append("recursive = false")
        if not m.sync:
            lines.append("sync = false")
    return "\n".join(lines) + "\n"


def save_manifest(root: Path, manifest: Manifest) -> Path:
    """Write ROOT/.nb.toml atomically and return its path."""
    path = manifest_path(root)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(dumps_manifest(manifest), encoding="utf-8")
    tmp.replace(path)
    _cache.pop(path, None)
    return path


def find_manifest_root(start: Path) -> Path | None:
    """The nearest directory at or above START that contains `.nb.toml`."""
    start = start.resolve()
    for d in (start, *start.parents):
        if (d / MANIFEST_NAME).is_file():
            return d
    return None
