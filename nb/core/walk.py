"""Finding a notebook's own markdown files.

A notebook directory may be a code repository, so walking it skips hidden directories,
build/dependency directories, and whatever `.gitignore`, `.nbignore` or the manifest's
`ignore` list excludes (all gitignore syntax, relative to the notebook directory).
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import pathspec

# Directories never indexed, wherever they appear (on top of hidden directories)
DEFAULT_IGNORE_DIRS = frozenset(
    {"node_modules", "__pycache__", "venv", "build", "dist", "target", "site-packages"}
)


def read_patterns(path: Path) -> list[str]:
    """Pattern lines from an ignore file (blank lines and # comments skipped)."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return []
    return [ln.strip() for ln in lines if ln.strip() and not ln.strip().startswith("#")]


def ignore_patterns_for(root: Path) -> list[str]:
    """`.gitignore` + `.nbignore` + manifest `ignore` patterns for ROOT."""
    from nb.core.manifest import load_manifest

    patterns = read_patterns(root / ".gitignore") + read_patterns(root / ".nbignore")
    manifest = load_manifest(root)
    if manifest:
        patterns += manifest.ignore
    return patterns


def compile_patterns(patterns: list[str]) -> pathspec.GitIgnoreSpec | None:
    if not patterns:
        return None
    import pathspec

    return pathspec.GitIgnoreSpec.from_lines(patterns)


def ignore_spec_for(root: Path) -> pathspec.GitIgnoreSpec | None:
    return compile_patterns(ignore_patterns_for(root))


def walk_markdown(root: Path, spec: pathspec.GitIgnoreSpec | None = None) -> list[Path]:
    """Markdown files under ROOT, pruning hidden, build and ignored directories."""
    found = []
    for dirpath, dirnames, filenames in os.walk(root):
        rel_dir = Path(dirpath).relative_to(root).as_posix()
        prefix = "" if rel_dir == "." else rel_dir + "/"
        dirnames[:] = [
            d
            for d in dirnames
            if not d.startswith(".")
            and d not in DEFAULT_IGNORE_DIRS
            and not (spec and spec.match_file(prefix + d + "/"))
        ]
        for name in filenames:
            if not name.endswith(".md") or name.startswith("."):
                continue
            if spec and spec.match_file(prefix + name):
                continue
            found.append(Path(dirpath) / name)
    return found


def notebook_markdown_files(root: Path) -> list[Path]:
    """A notebook directory's own markdown files (absolute paths, sorted)."""
    if not root.is_dir():
        return []
    return sorted(walk_markdown(root, ignore_spec_for(root)))
