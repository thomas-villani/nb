"""Convert non-markdown documents (PDF, DOCX, ...) to markdown text for indexing.

all2md is imported only when a conversion actually runs; checking whether a file is
convertible goes by extension so scanning stays cheap.
"""

from __future__ import annotations

import logging
from pathlib import Path

_logger = logging.getLogger(__name__)

CONVERTIBLE_SUFFIXES = frozenset(
    {
        ".pdf",
        ".docx",
        ".pptx",
        ".xlsx",
        ".odt",
        ".odp",
        ".ods",
        ".rtf",
        ".epub",
        ".html",
        ".htm",
        ".ipynb",
        ".eml",
        ".rst",
        ".csv",
    }
)


def can_convert(path: Path) -> bool:
    return path.suffix.lower() in CONVERTIBLE_SUFFIXES


def to_markdown_text(path: Path) -> str | None:
    """Markdown for PATH, or None if conversion fails. The source file is never modified."""
    try:
        from all2md import to_markdown

        return to_markdown(str(path))
    except Exception as e:  # all2md raises a range of parser/dependency errors
        _logger.warning("Could not convert %s: %s", path, e)
        return None
