"""Markdown parsing utilities."""

from __future__ import annotations

import logging
import re
from datetime import date
from pathlib import Path
from typing import Any

import frontmatter
import yaml

from nb.config import get_config
from nb.utils.dates import parse_date_from_filename
from nb.utils.patterns import HEX_COLOR_PATTERN

_logger = logging.getLogger(__name__)

# Pattern for wiki-style links: [[path|title]] or [[path]]
WIKI_LINK_PATTERN = re.compile(r"\[\[([^|\]]+)(?:\|([^\]]+))?\]\]")

# Pattern for markdown-style links: [display](target) - negative lookbehind excludes images ![alt](src)
MD_LINK_PATTERN = re.compile(r"(?<!!)\[([^\]]+)\]\(([^)]+)\)")

# Protocols that indicate an external link
EXTERNAL_LINK_PREFIXES = ("http://", "https://", "mailto:", "ftp://", "file://")


def is_valid_tag(tag: str) -> bool:
    """Check if a tag is valid (not a hex color).

    Filters out common hex color formats:
    - #RGB (3 chars)
    - #RGBA (4 chars)
    - #RRGGBB (6 chars)
    - #RRGGBBAA (8 chars)
    """
    return not HEX_COLOR_PATTERN.match(tag)


# Pattern for first H1 heading
H1_PATTERN = re.compile(r"^#\s+(.+)$", re.MULTILINE)


def parse_note_file(path: Path) -> tuple[dict[str, Any], str]:
    """Parse a markdown file with YAML frontmatter.

    Returns a tuple of (frontmatter_dict, body_content).
    If no frontmatter exists, or it isn't valid YAML, returns empty dict and full content:
    a typo in one file must not keep it out of the index.
    """
    text = path.read_text(encoding="utf-8")
    try:
        post = frontmatter.loads(text)
    except yaml.YAMLError as e:
        _logger.debug("Invalid frontmatter in %s: %s", path, e)
        return {}, text

    return dict(post.metadata), post.content


def extract_title(meta: dict[str, Any], body: str, path: Path) -> str:
    """Extract the title of a note.

    Priority:
    1. 'title' field in frontmatter
    2. First H1 heading in body
    3. Filename (without extension)
    """
    # Check frontmatter
    if "title" in meta:
        return str(meta["title"])

    # Look for first H1
    match = H1_PATTERN.search(body)
    if match:
        return match.group(1).strip()

    # Fall back to filename
    return path.stem


def extract_date(meta: dict[str, Any], path: Path) -> date | None:
    """Extract the date of a note.

    Priority:
    1. 'date' field in frontmatter
    2. Date pattern in filename (YYYY-MM-DD)
    """
    # Check frontmatter
    if "date" in meta:
        date_val = meta["date"]
        if isinstance(date_val, date):
            return date_val
        if isinstance(date_val, str):
            from nb.utils.dates import parse_fuzzy_date

            return parse_fuzzy_date(date_val)

    # Try to extract from filename
    return parse_date_from_filename(path.name)


def extract_tags(meta: dict[str, Any], body: str) -> list[str]:
    """Extract tags from a note's frontmatter.

    Only extracts tags from the frontmatter 'tags' field.
    Inline #tags in the body are NOT extracted - they were causing false positives
    from markdown headings and internal anchor links.

    Todo items have their own tag extraction in nb/core/todos.py.
    """
    tags: set[str] = set()

    # Get frontmatter tags only
    if "tags" in meta:
        fm_tags = meta["tags"]
        if isinstance(fm_tags, list):
            tags.update(str(t).lower() for t in fm_tags)
        elif isinstance(fm_tags, str):
            # Handle comma-separated string
            tags.update(t.strip().lower() for t in fm_tags.split(",") if t.strip())

    return sorted(tags)


def extract_wiki_links(body: str) -> list[tuple[str, str]]:
    """Extract wiki-style links from note body.

    Returns list of (path, display_text) tuples.
    If no display text is given, it's the same as the path.
    """
    links = []
    for match in WIKI_LINK_PATTERN.finditer(body):
        path = match.group(1).strip()
        display = match.group(2)
        if display:
            display = display.strip()
        else:
            display = path
        links.append((path, display))
    return links


def is_external_link(target: str) -> bool:
    """Check if a link target is an external URL.

    Returns True for http://, https://, mailto:, ftp://, file:// links.
    """
    return target.lower().startswith(EXTERNAL_LINK_PREFIXES)


def generate_frontmatter(meta: dict[str, Any]) -> str:
    """Generate YAML frontmatter string from a dictionary."""
    if not meta:
        return ""

    import yaml

    yaml_str = yaml.safe_dump(meta, default_flow_style=False, sort_keys=False)
    return f"---\n{yaml_str}---\n\n"


def create_note_template(
    title: str | None = None,
    dt: date | None = None,
    tags: list[str] | None = None,
) -> str:
    """Generate a note template with frontmatter.

    Args:
        title: Optional title for the note
        dt: Date for the note (defaults to today)
        tags: Optional list of tags

    """
    if dt is None:
        dt = date.today()

    meta: dict[str, Any] = {"date": dt.isoformat()}

    if tags:
        meta["tags"] = tags

    content = generate_frontmatter(meta)

    # Add title as H1 if provided
    if title:
        content += f"# {title}\n\n"
    else:
        # Default title based on date
        config = get_config()
        content += f"# Notes - {dt.strftime(config.daily_title_format)}\n\n"

    return content
