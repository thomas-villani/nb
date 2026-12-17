"""Search-related CLI commands."""

from __future__ import annotations

from pathlib import Path

import click

from nb.cli.completion import complete_notebook, complete_tag
from nb.cli.utils import console
from nb.config import get_config


def register_search_commands(cli: click.Group) -> None:
    """Register all search-related commands with the CLI."""
    cli.add_command(search_cmd)
    cli.add_command(grep_cmd)
    cli.add_command(index_cmd)


def _search_scope(
    notebook: str | None, all_notebooks: bool, section: tuple[str, ...]
) -> tuple[str | None, tuple[str, ...], str | None]:
    """(notebook filter, sections, scope note) for search and grep.

    -n wins; otherwise a working directory inside a notebook (or a member's directory)
    scopes to that notebook. Elsewhere, and with --all, every notebook is searched.
    """
    if all_notebooks:
        return None, section, None
    if notebook:
        from nb.cli.utils import resolve_cli_context

        ctx = resolve_cli_context(notebook)
        sections = section + ((ctx.section,) if ctx.section else ())
        return ctx.notebook, sections, None
    from nb.core.context import context_from_path

    here = context_from_path(Path.cwd())
    if here is None:
        return None, section, None
    return here.notebook, section, f"in {here.notebook} (--all for every notebook)"


@click.command("search")
@click.argument("query", required=False)
@click.option("-i", "--interactive", is_flag=True, help="Launch interactive search TUI")
@click.option("-t", "--tag", help="Filter by tag", shell_complete=complete_tag)
@click.option(
    "--notebook",
    "-n",
    help="Notebook[/section] to search (default: the current directory's)",
    shell_complete=complete_notebook,
)
@click.option(
    "--all",
    "-a",
    "all_notebooks",
    is_flag=True,
    help="Search every notebook, not just the current directory's",
)
@click.option(
    "--section",
    "-S",
    multiple=True,
    help="Filter by path section/subdirectory (repeatable)",
)
@click.option(
    "--exclude-section",
    "-xs",
    multiple=True,
    help="Exclude notes from this section (repeatable)",
)
@click.option(
    "--when",
    "when_filter",
    help="Filter by date range (e.g., 'last 3 months', 'this week')",
)
@click.option("--since", "since_date", help="Show notes from this date onwards")
@click.option("--until", "until_date", help="Show notes up to this date")
@click.option(
    "--recent", is_flag=True, help="Boost recent results (30% recency weight)"
)
@click.option("--limit", default=20, help="Max results")
@click.option(
    "--files-only",
    "-l",
    is_flag=True,
    help="Only output file paths (no content/metadata)",
)
def search_cmd(
    query: str | None,
    interactive: bool,
    tag: str | None,
    notebook: str | None,
    all_notebooks: bool,
    section: tuple[str, ...],
    exclude_section: tuple[str, ...],
    when_filter: str | None,
    since_date: str | None,
    until_date: str | None,
    recent: bool,
    limit: int,
    files_only: bool,
) -> None:
    """Full-text search over notes, ranked by relevance (BM25).

    Inside a notebook directory (or a member's), only that notebook is searched;
    use --all for every notebook. All words must match; if nothing does, notes
    matching any word are shown.
    Use "quoted phrases" for exact phrases and a trailing * for prefixes (meet*).
    For exact strings or regexes, use `nb grep`.
    Use --interactive for an interactive TUI with live filtering.

    \b
    Date filtering:
        --when "last 3 months"    Fuzzy date range
        --when "this week"        Current week
        --since friday            From a date onwards
        --until "nov 20"          Up to a date

    \b
    Examples:
        nb search "machine learning"
        nb search -i                              # Interactive TUI
        nb search -i "project ideas"              # TUI with initial query
        nb search "project ideas" --recent
        nb search '"design review"' -n work      # Exact phrase
        nb search "TODO" --when "last 2 weeks"
        nb search "meeting notes" --since "last monday"

    """
    # Handle interactive mode
    if interactive:
        from nb.tui.search import run_interactive_search

        run_interactive_search(
            initial_query=query or "",
            initial_notebook=notebook,
            initial_tag=tag,
        )
        return

    # Non-interactive mode requires a query
    if not query:
        console.print(
            "[red]Error: Missing argument 'QUERY'. Use -i for interactive mode.[/red]"
        )
        raise SystemExit(1)

    from nb.index.search import get_search
    from nb.utils.dates import parse_date_range, parse_fuzzy_date

    notebook, section, scope_note = _search_scope(notebook, all_notebooks, section)

    # Pick up edits made outside nb (an IDE, git pull). A no-change scan is a stat
    # per file (needs_reindex), so this stays cheap.
    from nb.index.scanner import index_all_notes

    index_all_notes(notebook=notebook)

    # Build filters
    filters: dict[str, str | dict[str, str]] = {}
    if tag:
        filters["tags"] = {"$contains": tag}
    if notebook:
        filters["notebook"] = notebook

    # Handle date filtering
    date_start = None
    date_end = None

    if when_filter:
        start, end = parse_date_range(when_filter)
        if start:
            date_start = start.isoformat()
        if end:
            date_end = end.isoformat()
        if not start and not end:
            console.print(f"[yellow]Could not parse date range: {when_filter}[/yellow]")

    if since_date:
        parsed = parse_fuzzy_date(since_date)
        if parsed:
            date_start = parsed.isoformat()
        else:
            console.print(f"[yellow]Could not parse date: {since_date}[/yellow]")

    if until_date:
        parsed = parse_fuzzy_date(until_date)
        if parsed:
            date_end = parsed.isoformat()
        else:
            console.print(f"[yellow]Could not parse date: {until_date}[/yellow]")

    # Determine recency boost
    recency_boost = 0.3 if recent else 0.0

    try:
        from nb.cli.utils import spinner

        search = get_search()
        with spinner("Searching"):
            results = search.search(
                query,
                k=limit,
                filters=filters if filters else None,
                date_start=date_start,
                date_end=date_end,
                recency_boost=recency_boost,
            )
    except Exception as e:
        console.print(f"[red]Search failed:[/red] {e}")
        console.print(
            "[dim]Hint: Run 'nb index --force' to rebuild the search index.[/dim]"
        )
        raise SystemExit(1) from None

    # Apply section filters (post-filtering)
    if section or exclude_section:
        from nb.core.note_parser import get_sections_for_path

        filtered_results = []
        for r in results:
            note_sections = get_sections_for_path(Path(r.path))

            if section:
                if not any(s in note_sections for s in section):
                    continue

            if exclude_section:
                if any(s in note_sections for s in exclude_section):
                    continue

            filtered_results.append(r)
        results = filtered_results

    if not results:
        where = f" {scope_note}" if scope_note else ""
        console.print(f"[dim]No results found{where}.[/dim]")
        return

    # Files-only mode: just output paths
    if files_only:
        for r in results:
            print(r.path)
        return

    # Show filter info
    filter_info = []
    if date_start or date_end:
        if date_start and date_end:
            filter_info.append(f"dates: {date_start} to {date_end}")
        elif date_start:
            filter_info.append(f"since: {date_start}")
        else:
            filter_info.append(f"until: {date_end}")
    if recent:
        filter_info.append("recency boosted")
    if scope_note:
        filter_info.append(scope_note)

    if filter_info:
        console.print(f"[dim]Filters: {', '.join(filter_info)}[/dim]")

    console.print(f"\n[bold]Found {len(results)} results:[/bold]\n")

    from nb.index.search import SNIPPET_SEPARATOR

    for r in results:
        # Display path and title
        title = r.title or Path(r.path).stem
        console.print(f"[bold cyan]{r.path}[/bold cyan]")
        console.print(f"  [bold]{title}[/bold]")

        # Display score and metadata
        meta_parts = [f"score: {r.score:.3f}"]
        if r.notebook:
            meta_parts.append(f"notebook: {r.notebook}")
        if r.date:
            meta_parts.append(f"date: {r.date}")
        if r.match_count > 1:
            meta_parts.append(f"matches: {r.match_count}")
        console.print(f"  [dim]{' | '.join(meta_parts)}[/dim]")

        # Display snippet(s) — one line per matching chunk
        if r.snippet:
            snippets = (
                r.snippet.split(SNIPPET_SEPARATOR)
                if SNIPPET_SEPARATOR in r.snippet
                else [r.snippet]
            )
            for s in snippets:
                s = s.replace("\n", " ").strip()
                if not s:
                    continue
                if len(s) > 200:
                    s = s[:200] + "..."
                console.print(f"  [dim]{s}[/dim]")

        console.print()


@click.command("grep")
@click.argument("pattern")
@click.option("-C", "--context", "context_lines", default=2, help="Context lines")
@click.option(
    "-i", "--ignore-case/--case-sensitive", default=True, help="Case sensitivity"
)
@click.option(
    "--notebook",
    "-n",
    help="Notebook[/section] to search (default: the current directory's)",
    shell_complete=complete_notebook,
)
@click.option(
    "--all",
    "-a",
    "all_notebooks",
    is_flag=True,
    help="Search every notebook, not just the current directory's",
)
@click.option("--note", "-N", help="Filter by specific note (path or alias)")
@click.option(
    "--section",
    "-S",
    multiple=True,
    help="Filter by path section/subdirectory (repeatable)",
)
@click.option(
    "--exclude-section",
    "-xs",
    multiple=True,
    help="Exclude notes from this section (repeatable)",
)
@click.option(
    "--files-only",
    "-l",
    is_flag=True,
    help="Only output file paths with matches (no content)",
)
def grep_cmd(
    pattern: str,
    context_lines: int,
    ignore_case: bool,
    notebook: str | None,
    all_notebooks: bool,
    note: str | None,
    section: tuple[str, ...],
    exclude_section: tuple[str, ...],
    files_only: bool,
) -> None:
    """Search notes with regex pattern matching.

    Unlike 'search', this performs raw regex matching on the files.
    Useful for finding exact strings, code snippets, or patterns. Scoped like
    'search': the current directory's notebook unless -n or --all.

    \b
    Examples:
        nb grep "TODO.*urgent"
        nb grep "def\\s+\\w+" -C 5
        nb grep "API_KEY" --case-sensitive
        nb grep "config" -n nbcli
        nb grep "setup" --note features

    """
    from nb.index.search import grep_notes

    config = get_config()
    scope_note = None
    if not note:
        notebook, section, scope_note = _search_scope(notebook, all_notebooks, section)

    # Resolve note path if specified
    note_path = None
    if note:
        from nb.cli.utils import resolve_note_ref
        from nb.utils.fuzzy import UserCancelled

        try:
            resolved = resolve_note_ref(note, notebook=notebook, ensure_exists=True)
            if resolved:
                note_path = resolved
            else:
                console.print(f"[red]Note not found: {note}[/red]")
                raise SystemExit(1)
        except UserCancelled:
            console.print("[dim]Cancelled.[/dim]")
            raise SystemExit(1) from None

    try:
        results = grep_notes(
            pattern,
            config.notes_root,
            context_lines=context_lines,
            case_sensitive=not ignore_case,
            notebook=notebook,
            note_path=note_path,
            include_sections=list(section) if section else None,
            exclude_sections=list(exclude_section) if exclude_section else None,
        )
    except ValueError as e:
        console.print(f"[red]{e}[/red]")
        raise SystemExit(1) from None

    if not results:
        where = f" {scope_note}" if scope_note else ""
        console.print(f"[dim]No matches found{where}.[/dim]")
        return

    # Files-only mode: output unique file paths
    if files_only:
        seen_paths = set()
        for r in results:
            if r.path not in seen_paths:
                print(r.path)
                seen_paths.add(r.path)
        return

    where = f" [dim]{scope_note}[/dim]" if scope_note else ""
    console.print(f"\n[bold]Found {len(results)} matches[/bold]{where}:\n")

    current_file = None
    for r in results:
        # Print file header when it changes
        if r.path != current_file:
            if current_file is not None:
                console.print()  # Blank line between files
            console.print(f"[bold cyan]{r.path}[/bold cyan]")
            current_file = r.path

        # Print context before
        for i, line in enumerate(r.context_before):
            line_num = r.line_number - len(r.context_before) + i
            console.print(f"[dim]{line_num:4d}:[/dim] {line}")

        # Print matching line (highlighted)
        console.print(
            f"[yellow]{r.line_number:4d}:[/yellow] [bold]{r.line_content}[/bold]"
        )

        # Print context after
        for i, line in enumerate(r.context_after):
            line_num = r.line_number + 1 + i
            console.print(f"[dim]{line_num:4d}:[/dim] {line}")

        console.print()


@click.command("index")
@click.option("--force", "-f", is_flag=True, help="Force reindex all files")
@click.option("--rebuild", is_flag=True, help="Drop and recreate the database")
@click.option(
    "--notebook",
    "-n",
    help="Only reindex this notebook",
    shell_complete=complete_notebook,
)
def index_cmd(
    force: bool,
    rebuild: bool,
    notebook: str | None,
) -> None:
    """Rebuild the notes and todos index.

    Incrementally indexes new and modified files. Use --force to reindex
    all files, or --rebuild to drop and recreate the database entirely.

    \b
    Examples:
      nb index               # Index new/changed files
      nb index --force       # Reindex all files
      nb index -n daily      # Only reindex the 'daily' notebook
      nb index --rebuild     # Drop database and reindex (fixes schema issues)
    """
    from nb.cli.utils import progress_bar, spinner
    from nb.index.scanner import (
        count_files_to_index,
        index_all_notes,
        remove_deleted_notes,
    )
    from nb.index.todos_repo import get_todo_stats

    if rebuild:
        if notebook:
            console.print("[red]Cannot use --rebuild with --notebook[/red]")
            console.print(
                "[dim]Hint: Use --force to reindex a specific notebook without dropping the database.[/dim]"
            )
            raise SystemExit(1)
        with spinner("Rebuilding database"):
            from nb.index.db import get_db, rebuild_db

            db = get_db()
            rebuild_db(db)
        console.print("[green]Database rebuilt.[/green]")
        force = True  # Force reindex after rebuild

    # Track what we did for the summary
    indexed_notes = 0
    removed_count = 0

    # Count and index changed notes (including files added with `nb add`)
    files_count = count_files_to_index(force=force, notebook=notebook)

    if files_count > 0:
        scope = f"'{notebook}'" if notebook else "all notebooks"
        with progress_bar(f"Scanning {scope}", total=files_count) as advance:
            indexed_notes = index_all_notes(
                force=force,
                notebook=notebook,
                on_progress=advance,
            )

    # Clean up notes and todos for files that no longer exist
    removed_count = remove_deleted_notes(notebook=notebook)

    # Print summary
    console.print()
    if indexed_notes > 0:
        console.print(f"[green]Indexed {indexed_notes} notes[/green]")
    else:
        console.print("[dim]Notes: no changes[/dim]")

    if removed_count > 0:
        console.print(f"[dim]Cleanup: {removed_count} deleted notes removed[/dim]")

    # Todo summary
    stats = get_todo_stats()
    todo_line = f"Todos: {stats['open']} open, {stats['completed']} completed"
    if stats["overdue"]:
        todo_line += f" [red]({stats['overdue']} overdue)[/red]"
    console.print(todo_line)
