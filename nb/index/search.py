"""Full-text search over notes (SQLite FTS5) and regex grep over note files.

Search is lexical only: the ``notes_fts`` table (see SCHEMA_V21 in ``nb/index/db.py``) is an
external-content FTS5 index over ``notes(title, content)``, kept in sync by triggers, so
writing a note into the ``notes`` table makes it searchable with no extra step. Ranking is
BM25. Semantic retrieval is left to the MCP-connected agent, which can issue several keyword
queries; see docs/simplification.md.
"""

from __future__ import annotations

import logging
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from nb.config import Config
    from nb.index.db import Database

_logger = logging.getLogger(__name__)


SNIPPET_SEPARATOR = "  …  "

_TOKEN_RE = re.compile(r"\w[\w'-]*\*?", re.UNICODE)
_PHRASE_RE = re.compile(r'"([^"]+)"')


@dataclass
class SearchResult:
    """Result from a search query."""

    path: str
    title: str | None
    snippet: str
    score: float
    notebook: str | None = None
    date: str | None = None
    tags: list[str] | None = None
    match_count: int = 1


@dataclass
class GrepResult:
    """Result from a grep (regex) search."""

    path: Path
    line_number: int
    line_content: str
    context_before: list[str]
    context_after: list[str]


def build_match_query(query: str, operator: str = "AND") -> str | None:
    """Turn free text into a safe FTS5 MATCH expression.

    Each word becomes a quoted token, so punctuation and bare words like ``or``/``not``
    can't break the FTS5 parser. A trailing ``*`` is kept as a prefix match, and text in
    double quotes stays together as a phrase.

    Returns None if the query has no searchable tokens.
    """
    parts: list[str] = []
    for phrase in _PHRASE_RE.findall(query):
        words = [w.rstrip("*") for w in _TOKEN_RE.findall(phrase)]
        if words:
            parts.append('"' + " ".join(words) + '"')
    for word in _TOKEN_RE.findall(_PHRASE_RE.sub(" ", query)):
        token = word.rstrip("*")
        if token:
            parts.append(f'"{token}"' + ("*" if word.endswith("*") else ""))
    if not parts:
        return None
    return f" {operator} ".join(parts)


def _relative_scores(ranks: list[float]) -> list[float]:
    """Turn FTS5 bm25() values (more negative = better) into 0-1 scores, best = 1.0.

    Absolute BM25 values aren't comparable across queries and collapse toward zero in
    small corpora (a term found in most notes gets a near-zero IDF), so scores are
    relative to the best match of this query.
    """
    relevance = [max(-r, 0.0) for r in ranks]
    best = max(relevance, default=0.0)
    if best <= 0:
        return [1.0 for _ in ranks]
    return [r / best for r in relevance]


class NoteSearch:
    """BM25 full-text search over the notes index."""

    def __init__(self, config: Config, db: Database | None = None):
        self.config = config
        self._db = db

    @property
    def db(self) -> Database:
        if self._db is None:
            from nb.index.db import get_db

            self._db = get_db()
        return self._db

    def search(
        self,
        query: str,
        k: int = 10,
        filters: dict | None = None,
        date_start: str | None = None,
        date_end: str | None = None,
        recency_boost: float = 0.0,
        snippet_tokens: int = 24,
    ) -> list[SearchResult]:
        """Search notes, best match first.

        All query words must match; if that finds nothing, falls back to matching any word
        (still BM25-ranked, so notes containing more of the words rank higher).

        Args:
            query: Free text. ``"quoted phrases"`` and trailing ``*`` prefixes work.
            k: Maximum number of results.
            filters: Optional ``{"notebook": name | {"$in": [...]}}`` and/or
                ``{"tags": {"$contains": tag}}``.
            date_start: Only notes dated on/after this ISO date.
            date_end: Only notes dated on/before this ISO date.
            recency_boost: Weight (0-1) blending relevance with how recent the note is.
            snippet_tokens: Snippet length in tokens (FTS5 caps this at 64).
        """
        results: list[SearchResult] = []
        for operator in ("AND", "OR"):
            match = build_match_query(query, operator)
            if match is None:
                return []
            results = self._run(match, k, filters, date_start, date_end, snippet_tokens)
            if results:
                break

        if recency_boost > 0 and results:
            results = self._apply_recency_boost(results, recency_boost)
        return results[:k]

    async def search_async(self, query: str, **kwargs: Any) -> list[SearchResult]:
        """Async wrapper; FTS queries are fast enough to run inline."""
        return self.search(query, **kwargs)

    def _run(
        self,
        match: str,
        k: int,
        filters: dict | None,
        date_start: str | None,
        date_end: str | None,
        snippet_tokens: int = 24,
    ) -> list[SearchResult]:
        where = ["notes_fts MATCH ?"]
        params: list[Any] = [match]
        filters = filters or {}

        notebook = filters.get("notebook")
        if isinstance(notebook, str):
            where.append("n.notebook = ?")
            params.append(notebook)
        elif isinstance(notebook, dict) and "$in" in notebook:
            values = list(notebook["$in"])
            where.append(f"n.notebook IN ({','.join('?' * len(values))})")
            params.extend(values)

        tag = filters.get("tags")
        if isinstance(tag, dict):
            tag = tag.get("$contains")
        if tag:
            where.append(
                "EXISTS (SELECT 1 FROM note_tags t WHERE t.note_path = n.path AND t.tag = ?)"
            )
            params.append(tag)

        if date_start:
            where.append("n.date >= ?")
            params.append(date_start)
        if date_end:
            where.append("n.date <= ?")
            params.append(date_end)

        # Title matches weigh 5x body matches.
        sql = f"""
            SELECT n.path, n.title, n.notebook, n.date,
                   snippet(notes_fts, 1, '', '', '…', {max(1, min(int(snippet_tokens), 64))}) AS snip,
                   bm25(notes_fts, 5.0, 1.0) AS rank
            FROM notes_fts
            JOIN notes n ON n.rowid = notes_fts.rowid
            WHERE {" AND ".join(where)}
            ORDER BY rank
            LIMIT ?
        """
        params.append(k)
        try:
            rows = self.db.fetchall(sql, tuple(params))
        except sqlite3.OperationalError as e:
            _logger.debug("FTS query failed for %r: %s", match, e)
            return []

        tags_by_path = self._tags_for([r["path"] for r in rows])
        scores = _relative_scores([r["rank"] for r in rows])
        return [
            SearchResult(
                path=r["path"],
                title=r["title"],
                snippet=(r["snip"] or "").replace("\n", " ").strip(),
                score=score,
                notebook=r["notebook"],
                date=r["date"],
                tags=tags_by_path.get(r["path"], []),
            )
            for r, score in zip(rows, scores, strict=True)
        ]

    def _tags_for(self, paths: list[str]) -> dict[str, list[str]]:
        if not paths:
            return {}
        rows = self.db.fetchall(
            f"SELECT note_path, tag FROM note_tags WHERE note_path IN ({','.join('?' * len(paths))})",
            tuple(paths),
        )
        out: dict[str, list[str]] = {}
        for r in rows:
            out.setdefault(r["note_path"], []).append(r["tag"])
        return out

    def _apply_recency_boost(
        self, results: list[SearchResult], boost_weight: float
    ) -> list[SearchResult]:
        """Blend relevance with recency (exponential decay, half-life recency_decay_days)."""
        from datetime import date as date_type

        today = date_type.today()
        decay_days = self.config.search.recency_decay_days

        for r in results:
            if r.date:
                try:
                    age_days = (today - date_type.fromisoformat(r.date)).days
                    recency_factor = 2 ** (-age_days / decay_days)
                    r.score = (
                        1 - boost_weight
                    ) * r.score + boost_weight * recency_factor
                except (ValueError, TypeError):
                    pass
        results.sort(key=lambda x: x.score, reverse=True)
        return results

    def search_by_tag(self, tag: str, k: int = 20) -> list[SearchResult]:
        """Find notes with a specific tag, most recent first."""
        rows = self.db.fetchall(
            """
            SELECT n.path, n.title, n.notebook, n.date, substr(n.content, 1, 200) AS snip
            FROM note_tags t JOIN notes n ON n.path = t.note_path
            WHERE t.tag = ?
            ORDER BY n.date DESC
            LIMIT ?
            """,
            (tag, k),
        )
        return [
            SearchResult(
                path=r["path"],
                title=r["title"],
                snippet=r["snip"] or "",
                score=1.0,
                notebook=r["notebook"],
                date=r["date"],
                tags=[tag],
            )
            for r in rows
        ]

    def close(self) -> None:
        """Drop the reference; the shared connection is owned by nb.index.db."""
        self._db = None


def grep_notes(
    pattern: str,
    notes_root: Path,
    context_lines: int = 2,
    case_sensitive: bool = False,
    notebook: str | None = None,
    note_path: Path | None = None,
    include_sections: list[str] | None = None,
    exclude_sections: list[str] | None = None,
) -> list[GrepResult]:
    """Search notes with regex pattern matching.

    Unlike FTS search, this performs raw regex matching
    on the markdown files directly.

    Args:
        pattern: Regex pattern to search for.
        notes_root: Root directory containing notes.
        context_lines: Number of lines of context before/after match.
        case_sensitive: Whether to do case-sensitive matching.
        notebook: Filter to files in this notebook.
        note_path: Filter to a specific note file.

    Returns:
        List of grep results with matched lines and context.

    """
    from nb.config import get_config

    results = []
    flags = 0 if case_sensitive else re.IGNORECASE

    try:
        regex = re.compile(pattern, flags)
    except re.error as e:
        raise ValueError(f"Invalid regex pattern: {e}") from None

    # If a specific note path is given, only search that file
    if note_path:
        files_to_search = [
            note_path if note_path.is_absolute() else notes_root / note_path
        ]
    else:
        # Find all markdown files, excluding .nb directory
        files_to_search = []

        # Get notebook config for filtering
        config = get_config()
        notebook_path = None

        if notebook:
            nb_config = config.get_notebook(notebook)
            if nb_config:
                if nb_config.path:
                    # External notebook
                    notebook_path = nb_config.path
                else:
                    # Internal notebook
                    notebook_path = notes_root / notebook

        # Scan notes_root
        for md_file in notes_root.rglob("*.md"):
            # Skip hidden directories and .nb
            if any(
                part.startswith(".") for part in md_file.relative_to(notes_root).parts
            ):
                continue

            # Apply notebook filter
            if notebook_path:
                if (
                    notebook_path not in md_file.parents
                    and md_file.parent != notebook_path
                ):
                    continue

            files_to_search.append(md_file)

        # Also search external notebooks
        for nb in config.external_notebooks():
            if nb.path and nb.path.exists():
                # If filtering by notebook, only include matching external notebooks
                if notebook and nb.name != notebook:
                    continue

                for md_file in nb.path.rglob("*.md"):
                    # Skip hidden directories
                    try:
                        rel_parts = md_file.relative_to(nb.path).parts
                        if any(part.startswith(".") for part in rel_parts):
                            continue
                    except ValueError:
                        continue
                    files_to_search.append(md_file)

    # Apply section filters before grepping
    if include_sections or exclude_sections:
        from nb.core.note_parser import get_sections_for_path

        filtered_files = []
        for f in files_to_search:
            try:
                rel = f.relative_to(notes_root)
            except ValueError:
                rel = f
            note_sections = get_sections_for_path(rel)

            if include_sections:
                if not any(s in note_sections for s in include_sections):
                    continue
            if exclude_sections:
                if any(s in note_sections for s in exclude_sections):
                    continue
            filtered_files.append(f)
        files_to_search = filtered_files

    for md_file in files_to_search:
        # Skip hidden directories and .nb
        if any(part.startswith(".") for part in md_file.parts):
            continue

        try:
            content = md_file.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            # Skip files we can't read
            continue

        # Determine relative path for display
        try:
            rel_path = md_file.relative_to(notes_root)
        except ValueError:
            # External file - use absolute path or just filename
            rel_path = md_file

        lines = content.splitlines()
        for i, line in enumerate(lines):
            if regex.search(line):
                results.append(
                    GrepResult(
                        path=rel_path,
                        line_number=i + 1,
                        line_content=line,
                        context_before=lines[max(0, i - context_lines) : i],
                        context_after=lines[i + 1 : i + 1 + context_lines],
                    )
                )

    return results


# Singleton search instance
_search: NoteSearch | None = None


def get_search() -> NoteSearch:
    """Get the global search instance."""
    global _search
    if _search is None:
        from nb.config import get_config

        _search = NoteSearch(get_config())
    return _search


def reset_search() -> None:
    """Reset the search instance (useful for testing)."""
    global _search
    _search = None
