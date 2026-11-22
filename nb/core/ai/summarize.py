"""Note summarization with AI (`nb summarize`).

All the target notes go to the model in a single request: a notebook's own notes,
its `nb add` members (converted documents included, from the index) and so on. When
they don't fit the budget, the longest notes are trimmed to their beginning and end
(see fit_notes) rather than dropped.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from pathlib import Path
from typing import Literal

import frontmatter

from nb.config import get_config
from nb.core.llm import Message, StreamChunk, get_llm_client
from nb.core.notes import ensure_daily_note, get_daily_note_path
from nb.utils.dates import parse_fuzzy_date

# Input budget in characters (~4 per token): ~100k tokens, well inside current
# models' context windows while leaving room for the response.
CHAR_BUDGET = 400_000
# A note longer than this is excerpted even when everything else fits.
PER_NOTE_MAX = 40_000
# Never trim a note below this; drop the oldest notes instead.
PER_NOTE_MIN = 1_500


# ============================================================================
# Data Structures
# ============================================================================


@dataclass
class NoteSource:
    """A note to be summarized."""

    path: Path
    title: str | None
    content: str
    date: date | None
    notebook: str | None
    tags: list[str] = field(default_factory=list)


@dataclass
class SummarizeResult:
    """Result from summarization."""

    summary: str
    sources: list[NoteSource] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass
class SummarizeTarget:
    """Resolved target for summarization."""

    target_type: Literal["single_note", "notebook", "tag_filter", "date_range"]
    notes: list[NoteSource]
    description: str  # Human-readable description


# ============================================================================
# Prompt Templates
# ============================================================================

SUMMARIZE_SYSTEM_PROMPT = """\
You are a helpful assistant summarizing personal notes.

Guidelines:
- Extract key points, decisions, and action items
- Preserve important dates, names, and specific details
- Organize information logically
- Use markdown formatting for readability
- Keep the summary concise but comprehensive
- If the note contains todos, highlight incomplete ones
"""

PROMPT_TEMPLATE = """\
Summarize {target_description}: {note_count} note(s){date_range}.
{trim_note}
{notes}
"""

NOTE_TEMPLATE = """\
<note title="{title}" path="{path}" date="{date}" notebook="{notebook}">
{content}
</note>
"""


# ============================================================================
# Target Resolution
# ============================================================================


def resolve_target(
    target: str | None = None,
    notebook: str | None = None,
    tag: str | None = None,
    days: int | None = None,
    notes_root: Path | None = None,
) -> SummarizeTarget:
    """Resolve summarization target to a list of notes.

    Target identification logic:
    - No args -> today's daily note
    - "yesterday" or other fuzzy date -> that day's daily note
    - Contains "/" -> specific note path
    - No "/" -> notebook name -> all notes in that notebook
    - --tag -> filter notes by tag
    - --days N -> limit to last N days

    Args:
        target: Target string (optional)
        notebook: Notebook filter (--notebook)
        tag: Tag filter (--tag)
        days: Days filter (--days)
        notes_root: Override notes root

    Returns:
        SummarizeTarget with resolved notes

    Raises:
        ValueError: If target cannot be resolved or no notes found
    """
    config = get_config()
    if notes_root is None:
        notes_root = config.notes_root

    # Calculate date range if days specified
    if days:
        end_date = date.today()
        start_date = end_date - timedelta(days=days - 1)
    else:
        start_date = None
        end_date = None

    # Priority 1: Tag filter (can combine with notebook)
    if tag:
        notes = _get_notes_by_tag(tag, notebook, start_date, end_date, notes_root)
        description = f"notes tagged #{tag}"
        if notebook:
            description += f" in {notebook}"
        if days:
            description += f" (last {days} days)"
        return SummarizeTarget(
            target_type="tag_filter",
            notes=notes,
            description=description,
        )

    # Priority 2: Specific target provided
    if target:
        # Try parsing as fuzzy date first (today, yesterday, etc.)
        parsed_date = parse_fuzzy_date(target)
        if parsed_date:
            note_path = get_daily_note_path(parsed_date, notes_root)
            if not note_path.exists():
                raise ValueError(f"No daily note exists for {parsed_date.isoformat()}")
            notes = [_load_note_source(note_path, notes_root)]
            description = (
                f"{target}'s note"
                if target in ("today", "yesterday")
                else f"note for {parsed_date.isoformat()}"
            )
            return SummarizeTarget(
                target_type="single_note",
                notes=notes,
                description=description,
            )

        # Check if it's a path (contains /)
        if "/" in target or "\\" in target:
            # Specific note path
            note_path = Path(target)
            if not note_path.suffix:
                note_path = note_path.with_suffix(".md")
            if not note_path.is_absolute():
                note_path = notes_root / note_path
            if not note_path.exists():
                raise ValueError(f"Note not found: {target}")
            notes = [_load_note_source(note_path, notes_root)]
            return SummarizeTarget(
                target_type="single_note",
                notes=notes,
                description=f"note {target}",
            )

        # Otherwise treat as notebook name
        notebook = target

    # Priority 3: Notebook specified (via --notebook or as target)
    if notebook:
        notes = _get_notebook_notes(notebook, start_date, end_date, notes_root)
        description = f"{notebook} notebook"
        if days:
            description += f" (last {days} days)"
        return SummarizeTarget(
            target_type="notebook",
            notes=notes,
            description=description,
        )

    # Priority 4: No target - default to today's daily note
    today = date.today()
    note_path = get_daily_note_path(today, notes_root)
    if not note_path.exists():
        raise ValueError("No daily note exists for today. Create one with 'nb today'.")
    notes = [_load_note_source(note_path, notes_root)]
    return SummarizeTarget(
        target_type="single_note",
        notes=notes,
        description="today's note",
    )


def _load_note_source(path: Path, notes_root: Path) -> NoteSource:
    """Load a note file into a NoteSource."""
    from nb.utils.markdown import (
        extract_date,
        extract_tags,
        extract_title,
        parse_note_file,
    )

    content = path.read_text(encoding="utf-8")
    meta, body = parse_note_file(path)

    from nb.core.note_parser import get_notebook_for_path

    try:
        rel_path = path.relative_to(notes_root)
    except ValueError:
        rel_path = path  # notebook outside notes_root
    notebook = get_notebook_for_path(path) or None

    return NoteSource(
        path=rel_path,
        title=extract_title(meta, body, path),
        content=content,
        date=extract_date(meta, path),
        notebook=notebook,
        tags=extract_tags(meta, body),
    )


def _rows_to_sources(rows, notes_root: Path) -> list[NoteSource]:
    from nb.index.db import get_db

    db = get_db()
    paths = [r["path"] for r in rows]
    tags: dict[str, list[str]] = {}
    if paths:
        marks = ",".join("?" * len(paths))
        for t in db.fetchall(
            f"SELECT note_path, tag FROM note_tags WHERE note_path IN ({marks})",
            tuple(paths),
        ):
            tags.setdefault(t["note_path"], []).append(t["tag"])
    sources = []
    for r in rows:
        sources.append(
            NoteSource(
                path=Path(r["path"]),
                title=r["title"],
                content=r["content"] or "",
                date=date.fromisoformat(r["date"]) if r["date"] else None,
                notebook=r["notebook"] or None,
                tags=tags.get(r["path"], []),
            )
        )
    return sources


def _query_notes(
    where: str,
    params: list,
    start_date: date | None,
    end_date: date | None,
    join: str = "",
) -> list:
    from nb.index.db import get_db

    query = f"SELECT DISTINCT n.path, n.title, n.date, n.notebook, n.content FROM notes n {join} WHERE {where}"
    if start_date:
        query += " AND n.date >= ?"
        params.append(start_date.isoformat())
    if end_date:
        query += " AND n.date <= ?"
        params.append(end_date.isoformat())
    # Oldest first, so the model reads the notebook in order
    query += " ORDER BY n.date IS NULL, n.date, n.path"
    return get_db().fetchall(query, tuple(params))


def _get_notebook_notes(
    notebook: str,
    start_date: date | None,
    end_date: date | None,
    notes_root: Path,
) -> list[NoteSource]:
    """Every indexed note of a notebook: its own files and its `nb add` members
    (non-markdown members as their converted text). The notebook is reindexed
    incrementally first so the content is current."""
    from nb.index.scanner import index_all_notes

    index_all_notes(notebook=notebook)
    rows = _query_notes("n.notebook = ?", [notebook], start_date, end_date)
    if not rows:
        raise ValueError(f"No notes found in notebook '{notebook}'")
    return _rows_to_sources(rows, notes_root)


def _get_notes_by_tag(
    tag: str,
    notebook: str | None,
    start_date: date | None,
    end_date: date | None,
    notes_root: Path,
) -> list[NoteSource]:
    """Indexed notes with a tag, optionally within one notebook."""
    from nb.index.scanner import index_all_notes

    index_all_notes(notebook=notebook)
    where, params = "nt.tag = ?", [tag]
    if notebook:
        where += " AND n.notebook = ?"
        params.append(notebook)
    rows = _query_notes(
        where,
        params,
        start_date,
        end_date,
        join="JOIN note_tags nt ON n.path = nt.note_path",
    )
    if not rows:
        raise ValueError(f"No notes found with tag '{tag}'")
    return _rows_to_sources(rows, notes_root)


# ============================================================================
# Fitting notes into the budget
# ============================================================================


def excerpt(text: str, limit: int) -> str:
    """TEXT cut to about LIMIT characters: the beginning and the end, with a marker
    saying how much was left out. Cuts land on line breaks where possible."""
    if len(text) <= limit:
        return text
    head_len = limit * 2 // 3
    tail_len = limit - head_len
    head = text[:head_len]
    nl = head.rfind("\n")
    if nl > head_len // 2:
        head = head[:nl]
    tail = text[-tail_len:]
    nl = tail.find("\n")
    if 0 <= nl < tail_len // 2:
        tail = tail[nl + 1 :]
    omitted = len(text) - len(head) - len(tail)
    return f"{head}\n\n[... {omitted:,} characters omitted ...]\n\n{tail}"


def fit_notes(
    notes: list[NoteSource],
    budget: int = CHAR_BUDGET,
    per_note_max: int = PER_NOTE_MAX,
    per_note_min: int = PER_NOTE_MIN,
) -> tuple[list[NoteSource], int, int]:
    """Fit NOTES into BUDGET characters.

    Finds the largest per-note cap (at most PER_NOTE_MAX) such that the capped notes
    fit, so short notes stay whole and only the longest get excerpted. If even
    PER_NOTE_MIN per note doesn't fit, the oldest notes are left out.

    Returns (fitted notes, number trimmed, number left out).
    """
    kept = list(notes)
    dropped = 0
    while kept and sum(min(len(n.content), per_note_min) for n in kept) > budget:
        kept.pop(0)  # notes are oldest first
        dropped += 1

    def total(cap: int) -> int:
        return sum(min(len(n.content), cap) for n in kept)

    lo, hi = per_note_min, per_note_max
    if total(hi) <= budget:
        cap = hi
    else:
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if total(mid) <= budget:
                lo = mid
            else:
                hi = mid - 1
        cap = lo

    fitted, trimmed = [], 0
    for n in kept:
        if len(n.content) > cap:
            fitted.append(replace(n, content=excerpt(n.content, cap)))
            trimmed += 1
        else:
            fitted.append(n)
    return fitted, trimmed, dropped


def build_prompt(target: SummarizeTarget, custom_prompt: str | None = None) -> str:
    """The single user message for summarizing TARGET."""
    notes, trimmed, dropped = fit_notes(target.notes)
    dates = [n.date for n in notes if n.date]
    if len(dates) > 1 and min(dates) != max(dates):
        date_range = f", {min(dates).isoformat()} to {max(dates).isoformat()}"
    elif dates:
        date_range = f", {dates[0].isoformat()}"
    else:
        date_range = ""

    trim_parts = []
    if trimmed:
        trim_parts.append(
            f"{trimmed} long note(s) are excerpted (beginning and end; the marker "
            "shows what was omitted)"
        )
    if dropped:
        trim_parts.append(f"the {dropped} oldest note(s) were left out to fit")
    trim_note = f"Note: {'; '.join(trim_parts)}.\n" if trim_parts else ""

    body = "\n".join(
        NOTE_TEMPLATE.format(
            title=n.title or n.path.stem,
            path=n.path.as_posix(),
            date=n.date.isoformat() if n.date else "unknown",
            notebook=n.notebook or "",
            content=n.content.strip(),
        )
        for n in notes
    )
    prompt = PROMPT_TEMPLATE.format(
        target_description=target.description,
        note_count=len(notes),
        date_range=date_range,
        trim_note=trim_note,
        notes=body,
    )
    if len(target.notes) > 1:
        prompt += (
            "\nSynthesize across the notes: main themes, decisions, open items, "
            "and how things changed over time. Cite note titles where useful.\n"
        )
    if custom_prompt:
        prompt += f"\nAdditional instructions: {custom_prompt}\n"
    return prompt


# ============================================================================
# Summarization
# ============================================================================


def summarize_stream(
    target: SummarizeTarget,
    custom_prompt: str | None = None,
    use_smart_model: bool = True,
) -> Iterator[StreamChunk]:
    """Stream a summary of all of TARGET's notes (one request)."""
    client = get_llm_client()
    yield from client.complete_stream(
        messages=[Message(role="user", content=build_prompt(target, custom_prompt))],
        system=SUMMARIZE_SYSTEM_PROMPT,
        use_smart_model=use_smart_model,
    )


def summarize(
    target: SummarizeTarget,
    custom_prompt: str | None = None,
    use_smart_model: bool = True,
) -> SummarizeResult:
    """Summary of all of TARGET's notes (one request, non-streaming)."""
    client = get_llm_client()
    response = client.complete(
        messages=[Message(role="user", content=build_prompt(target, custom_prompt))],
        system=SUMMARIZE_SYSTEM_PROMPT,
        use_smart_model=use_smart_model,
    )
    return SummarizeResult(
        summary=response.content,
        sources=target.notes,
        input_tokens=response.input_tokens,
        output_tokens=response.output_tokens,
    )


# ============================================================================
# Frontmatter Update
# ============================================================================


def update_note_frontmatter_summary(
    note_path: Path,
    summary: str,
    notes_root: Path | None = None,
) -> None:
    """Update a note's frontmatter with a summary.

    Adds or updates the 'summary' key in YAML frontmatter.

    Args:
        note_path: Path to the note (relative or absolute)
        summary: Summary text to store
        notes_root: Override notes root
    """
    config = get_config()
    if notes_root is None:
        notes_root = config.notes_root

    # Resolve path
    if not note_path.is_absolute():
        note_path = notes_root / note_path

    if not note_path.exists():
        raise ValueError(f"Note not found: {note_path}")

    # Load existing content
    with note_path.open(encoding="utf-8") as f:
        post = frontmatter.load(f)

    # Update/add summary key
    post.metadata["summary"] = summary

    # Write back
    with note_path.open("w", encoding="utf-8") as f:
        f.write(frontmatter.dumps(post))


# ============================================================================
# Raw Content TLDR (for inbox clipping)
# ============================================================================

INBOX_TLDR_SYSTEM_PROMPT = """\
You are a helpful assistant providing ultra-brief summaries of web articles.

Guidelines:
- Provide 1-2 sentences maximum
- Focus on the core topic and key takeaway
- Be direct and informative
- Skip all formatting
"""


def generate_content_tldr(
    content: str,
    title: str | None = None,
    use_smart_model: bool = False,
) -> str | None:
    """Generate a TLDR summary for raw content.

    This is a simplified interface for inbox clipping that handles
    errors gracefully and returns None on failure.

    Args:
        content: The markdown content to summarize
        title: Optional title for context
        use_smart_model: Use smart (better) or fast (cheaper) model

    Returns:
        TLDR string, or None if generation failed
    """
    from nb.core.llm import LLMConfigError, LLMError, Message, get_llm_client

    # Keep the request small: the beginning and end of long articles
    content = excerpt(content, 15000)

    prompt = "Summarize this article in 1-2 sentences:\n\n"
    if title:
        prompt += f"Title: {title}\n\n"
    prompt += content

    try:
        client = get_llm_client()
        response = client.complete(
            messages=[Message(role="user", content=prompt)],
            system=INBOX_TLDR_SYSTEM_PROMPT,
            use_smart_model=use_smart_model,
        )
        return response.content.strip()
    except (LLMConfigError, LLMError):
        # Graceful failure - return None to indicate no summary available
        return None
    except Exception:
        # Catch any other unexpected errors
        return None


# ============================================================================
# Save to Note
# ============================================================================


def append_summary_to_note(
    summary: str,
    target_description: str,
    note_path: Path | str | None = None,
    section_title: str | None = None,
    notes_root: Path | None = None,
) -> Path:
    """Append summary to a note file.

    Args:
        summary: The summary text
        target_description: What was summarized (for the section header)
        note_path: Target note path, or None for today's note
        section_title: Optional custom section heading
        notes_root: Override notes root

    Returns:
        Path to the note that was modified
    """
    config = get_config()
    if notes_root is None:
        notes_root = config.notes_root

    # Resolve target note
    if note_path is None or note_path == "today":
        note_path = ensure_daily_note(date.today(), notes_root)
    else:
        if isinstance(note_path, str):
            note_path = Path(note_path)
        if not note_path.suffix:
            note_path = note_path.with_suffix(".md")
        if not note_path.is_absolute():
            note_path = notes_root / note_path

        if not note_path.exists():
            # Create the note
            note_path.parent.mkdir(parents=True, exist_ok=True)
            note_path.write_text(f"# {note_path.stem}\n\n", encoding="utf-8")

    # Read current content
    content = note_path.read_text(encoding="utf-8")

    # Build section header
    if section_title is None:
        section_title = f"## Summary: {target_description}"

    # Append summary
    if not content.endswith("\n"):
        content += "\n"
    content += f"\n{section_title}\n\n{summary}\n"

    # Write back
    note_path.write_text(content, encoding="utf-8")

    return note_path
