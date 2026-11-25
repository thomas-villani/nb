"""Note-related CLI commands."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path

import click

from nb.cli.completion import complete_note_ref, complete_notebook
from nb.cli.utils import (
    console,
    copy_to_clipboard,
    get_clipboard_content,
    get_notebook_display_info,
    get_stdin_content,
    open_or_show_note,
    print_note,
    resolve_cli_context,
    resolve_note_ref,
)
from nb.config import get_config
from nb.core.notes import (
    append_to_daily_note,
    copy_note,
    create_note,
    delete_note,
    ensure_daily_note,
    list_daily_notes,
    move_note,
    open_note,
)
from nb.utils.fuzzy import UserCancelled


def register_note_commands(cli: click.Group) -> None:
    """Register all note-related commands with the CLI."""
    cli.add_command(today)
    cli.add_command(yesterday)
    cli.add_command(week)
    cli.add_command(last_note)
    cli.add_command(history_cmd)
    cli.add_command(open_date)
    cli.add_command(show_note)
    cli.add_command(new_note)
    cli.add_command(edit_note)
    cli.add_command(log_to_note)
    cli.add_command(list_notes_cmd)
    cli.add_command(delete_note_cmd)
    cli.add_command(where_cmd)
    cli.add_command(mv_cmd)
    cli.add_command(cp_cmd)


_DAILY_NOTEBOOK_HELP = (
    "Notebook (default: the current directory's, else the default notebook)"
)


def _print_carry_over(carried: list) -> None:
    """Open todos from earlier dailies (see nb.core.daily.carry_over_todos).

    Days in the current week show as the weekday, older ones as the date.
    """
    if not carried:
        return
    from rich.markup import escape

    from nb.core.daily import week_bounds

    week_start, _ = week_bounds(date.today())
    console.print(f"[bold]Open from earlier days ({len(carried)})[/bold]")
    for item in carried:
        box = "[^]" if item.todo.in_progress else "[ ]"
        day = item.day
        if day >= week_start:
            label = day.strftime("%a")
        elif day.year == date.today().year:
            label = day.strftime("%b %d")
        else:
            label = day.isoformat()
        console.print(
            f"  [dim]{label:<6}[/dim]  {escape(box)} "
            f"{escape(item.todo.content)}  [dim]{item.todo.id[:6]}[/dim]"
        )
    console.print()


def _print_all_dailies(dt: date) -> None:
    from nb.core.daily import notebooks_with_daily

    found = notebooks_with_daily(dt)
    if not found:
        console.print(f"[dim]No dailies for {dt.isoformat()} in any notebook.[/dim]")
        return
    for name, path in found:
        console.print(f"[bold cyan]{name}[/bold cyan]")
        print_note(path)


def _open_daily(
    ctx: click.Context, dt: date, notebook: str | None, all_notebooks: bool
) -> None:
    from nb.cli.utils import resolve_cli_context
    from nb.core.daily import carry_over_todos

    if all_notebooks:
        _print_all_dailies(dt)
        return
    nb_name = resolve_cli_context(notebook).notebook
    path = ensure_daily_note(dt, nb_name)
    carried = carry_over_todos(dt, nb_name)
    show = ctx.obj and ctx.obj.get("show")
    if show:
        print_note(path)
        _print_carry_over(carried)
    else:
        _print_carry_over(carried)
        open_or_show_note(path, show=False)


@click.command()
@click.option(
    "--notebook", "-n", help=_DAILY_NOTEBOOK_HELP, shell_complete=complete_notebook
)
@click.option(
    "--all",
    "-a",
    "all_notebooks",
    is_flag=True,
    help="Show every notebook's daily for today.",
)
@click.pass_context
def today(ctx: click.Context, notebook: str | None, all_notebooks: bool) -> None:
    """Open today's daily note.

    Dailies are per notebook (<notebook>/daily/YYYY-MM-DD.md): the one for the
    notebook you're in, else the default notebook. Open todos from earlier dailies
    (any date, until they are done) are listed alongside.

    \b
    Examples:
      nb today           # Today's daily in the current notebook
      nb today -n work   # Today's daily in 'work'
      nb today --all     # Every notebook's daily for today
      nb -s today        # Print instead of opening the editor
    """
    from nb.cli.utils import pull_from_phone_quietly

    pull_from_phone_quietly()
    _open_daily(ctx, date.today(), notebook, all_notebooks)


@click.command()
@click.option(
    "--notebook", "-n", help=_DAILY_NOTEBOOK_HELP, shell_complete=complete_notebook
)
@click.option(
    "--all",
    "-a",
    "all_notebooks",
    is_flag=True,
    help="Show every notebook's daily for yesterday.",
)
@click.pass_context
def yesterday(ctx: click.Context, notebook: str | None, all_notebooks: bool) -> None:
    """Open yesterday's daily note (see `nb today`)."""
    _open_daily(ctx, date.today() - timedelta(days=1), notebook, all_notebooks)


@click.command(context_settings={"ignore_unknown_options": True})
@click.argument("offset", type=int, default=0, required=False)
@click.option(
    "--notebook", "-n", help=_DAILY_NOTEBOOK_HELP, shell_complete=complete_notebook
)
@click.option(
    "--all", "-a", "all_notebooks", is_flag=True, help="Every notebook's dailies."
)
def week(offset: int, notebook: str | None, all_notebooks: bool) -> None:
    """Show this week's dailies, oldest first.

    OFFSET picks another week: -1 is last week, -2 the one before.

    \b
    Examples:
      nb week            # This week in the current notebook
      nb week -1         # Last week
      nb week --all      # This week across all notebooks
    """
    from nb.cli.utils import resolve_cli_context
    from nb.core.daily import week_bounds, week_dailies

    start, end = week_bounds(date.today(), offset)
    if all_notebooks:
        names = [nb.name for nb in get_config().notebooks]
    else:
        names = [resolve_cli_context(notebook).notebook]

    header = f"Week of {start.strftime('%b %d')} - {end.strftime('%b %d, %Y')}"
    console.print(f"[bold]{header}[/bold]\n")
    shown = 0
    for name in names:
        days = week_dailies(name, start)
        if not days:
            continue
        if all_notebooks:
            console.print(f"[bold cyan]{name}[/bold cyan]")
        for _, path in days:
            print_note(path)
            shown += 1
    if not shown:
        where = "any notebook" if all_notebooks else names[0]
        console.print(f"[dim]No dailies this week in {where}.[/dim]")


@click.command("last")
@click.option(
    "-s", "--show", is_flag=True, help="Print note to console instead of opening editor"
)
@click.option(
    "--notebook",
    "-n",
    help="Notebook (default: the current directory's)",
    shell_complete=complete_notebook,
)
@click.option(
    "--all", "-a", "all_notebooks", is_flag=True, help="Across every notebook"
)
@click.option("--viewed", is_flag=True, help="Use last viewed instead of last modified")
@click.pass_context
def last_note(
    ctx: click.Context,
    show: bool,
    notebook: str | None,
    all_notebooks: bool,
    viewed: bool,
) -> None:
    """Open the most recently modified (or viewed) note.

    Inside a notebook (or a member's directory) it looks only in that notebook;
    elsewhere, and with --all, in every notebook. Use --viewed to open the last
    viewed note instead of the last modified one.

    \b
    Examples:
      nb last                # Last modified note here (anywhere, outside a notebook)
      nb last -s             # Print it instead of opening the editor
      nb last -n work        # Last modified note in 'work'
      nb last --all          # Last modified note in any notebook
      nb last --viewed       # Last viewed note
    """
    from nb.core.notes import get_last_viewed_note

    show = show or bool(ctx.obj and ctx.obj.get("show"))
    notebook = _last_scope(notebook, all_notebooks)
    if viewed:
        path = get_last_viewed_note(notebook=notebook)
        if not path:
            console.print("[dim]No viewed notes found.[/dim]")
            if notebook:
                console.print("[dim]Try without -n to search all notebooks.[/dim]")
            raise SystemExit(1)
    else:
        path = _last_modified(notebook)

    open_or_show_note(path, show=show)


def _last_scope(notebook: str | None, all_notebooks: bool) -> str | None:
    """Notebook for `nb last`: -n, else the working directory's, else None (all)."""
    if all_notebooks:
        return None
    if notebook:
        return resolve_cli_context(notebook).notebook
    from nb.core.context import context_from_path

    here = context_from_path(Path.cwd())
    return here.notebook if here else None


def _last_modified(notebook: str | None) -> Path:
    """The last modified note in NOTEBOOK (None = all), after an incremental reindex
    of that notebook so notes edited outside nb count. Exits if there is none."""
    from nb.core.notes import get_last_modified_note

    if notebook:
        from nb.index.scanner import index_all_notes

        index_all_notes(notebook=notebook)
    path = get_last_modified_note(notebook=notebook)
    if not path:
        where = f" in {notebook}" if notebook else ""
        console.print(f"[dim]No notes found{where}.[/dim]")
        raise SystemExit(1)
    return path


@click.command("history")
@click.option("--limit", "-l", default=10, help="Number of entries to show")
@click.option("--offset", "-o", default=0, help="Skip first N entries")
@click.option(
    "--notebook",
    "-n",
    help="Notebook (default: the current directory's)",
    shell_complete=complete_notebook,
)
@click.option(
    "--all", "-a", "all_notebooks", is_flag=True, help="Across every notebook"
)
@click.option("--full", "-F", is_flag=True, help="Show full paths instead of filenames")
@click.option("--group", "-g", is_flag=True, help="Group entries by notebook")
@click.option(
    "--open", "open_index", type=int, help="Open note at index N from history"
)
@click.option(
    "--viewed",
    "-v",
    is_flag=True,
    help="Show view history instead of modification history",
)
@click.option(
    "--copy",
    "-C",
    "copy_to_clip",
    is_flag=True,
    help="Copy history list to clipboard",
)
def history_cmd(
    limit: int,
    offset: int,
    notebook: str | None,
    all_notebooks: bool,
    full: bool,
    group: bool,
    open_index: int | None,
    viewed: bool,
    copy_to_clip: bool,
) -> None:
    """Show recently modified notes.

    Displays a list of recently modified notes with timestamps. Inside a notebook
    (or a member's directory) it shows only that notebook; elsewhere, and with
    --all, every notebook. Each entry is numbered so you can open one with --open.
    Use --viewed to see view history instead.
    Use --group to organize entries by notebook.
    Use --copy to copy the list to clipboard.

    \b
    Examples:
      nb history             # Show last 10 modified notes
      nb history --viewed    # Show view history instead
      nb history --open 2    # Open the 2nd note in history list
      nb history -l 50       # Show last 50 notes
      nb history -o 10       # Skip first 10, show next 10
      nb history -n work     # Show recently modified notes in 'work' notebook
      nb history --all       # Every notebook, wherever you are
      nb history -F          # Show full paths instead of filenames
      nb history -g          # Group entries by notebook
      nb history -C          # Copy history list to clipboard
    """
    from collections import defaultdict

    from nb.core.links import list_linked_notes
    from nb.core.notes import get_recently_modified_notes, get_recently_viewed_notes

    notebook = _last_scope(notebook, all_notebooks)
    if viewed:
        # View history mode - request more to account for deduplication
        views = get_recently_viewed_notes(
            limit=(limit + offset) * 10, notebook=notebook
        )
        if not views:
            console.print("[dim]No view history found.[/dim]")
            return
        header = "Recently Viewed Notes"
    else:
        # Default: recently modified notes, after refreshing the scope (like `nb last`)
        if notebook:
            from nb.index.scanner import index_all_notes

            index_all_notes(notebook=notebook)
        views = get_recently_modified_notes(limit=limit + offset, notebook=notebook)
        if not views:
            console.print("[dim]No notes found.[/dim]")
            return
        header = "Recently Modified Notes"

    config = get_config()

    # Get linked notes from database (not just config)
    linked_notes = list_linked_notes()

    console.print(f"\n[bold]{header}[/bold]\n")

    if viewed:
        # Deduplicate views by path, keeping most recent timestamp and count
        # Use dict to track: path -> (most_recent_timestamp, view_count)
        seen_paths: dict[Path, tuple[list, int]] = {}
        unique_views: list[tuple[Path, list, int]] = (
            []
        )  # (path, [timestamps], total_count)

        for path, viewed_at in views:
            resolved = path.resolve()
            if resolved in seen_paths:
                # Already seen this file - just increment count
                seen_paths[resolved] = (
                    seen_paths[resolved][0],
                    seen_paths[resolved][1] + 1,
                )
            else:
                # First time seeing this file
                seen_paths[resolved] = ([viewed_at], 1)
                unique_views.append((path, [viewed_at], 1))

        # Update counts in unique_views and apply offset/limit
        final_views = []
        for i, (path, timestamps, _) in enumerate(unique_views):
            if i < offset:
                continue
            resolved = path.resolve()
            _, count = seen_paths[resolved]
            final_views.append((path, timestamps, count))
            if len(final_views) >= limit:
                break
    else:
        # Recently modified - no deduplication needed, just apply offset/limit
        final_views = []
        for i, (path, mtime) in enumerate(views):
            if i < offset:
                continue
            final_views.append(
                (path, [mtime], 1)
            )  # Wrap mtime in list for consistent format
            if len(final_views) >= limit:
                break

    # Resolve notebook info for each view
    resolved_views = []
    for path, timestamps, view_count in final_views:
        # Determine notebook - check linked notes first for external paths
        try:
            rel_path = path.relative_to(config.notes_root)
            # Get notebook from path (first directory component)
            if len(rel_path.parts) > 1:
                nb_name = rel_path.parts[0]
            else:
                nb_name = ""  # Root-level notes
            linked_alias = None
        except ValueError:
            # Path is outside notes_root - check if it's a linked note
            rel_path = path
            nb_name = "@external"
            linked_alias = None

            # Check linked notes (from database) to find proper notebook
            for ln in linked_notes:
                if ln.path.is_file() and ln.path.resolve() == path.resolve():
                    nb_name = ln.notebook
                    linked_alias = ln.alias
                    rel_path = Path(ln.alias + path.suffix)
                    break
                elif ln.path.is_dir():
                    try:
                        inner_rel = path.relative_to(ln.path)
                        nb_name = ln.notebook
                        linked_alias = ln.alias
                        rel_path = inner_rel
                        break
                    except ValueError:
                        continue

        resolved_views.append(
            (path, rel_path, timestamps, view_count, linked_alias, nb_name)
        )

    # Handle --open option: open the note at the specified index
    if open_index is not None:
        if open_index < 1 or open_index > len(resolved_views):
            console.print(
                f"[red]Invalid index: {open_index}. "
                f"Valid range is 1-{len(resolved_views)}.[/red]"
            )
            raise SystemExit(1)

        # Get the note at the specified index (1-based)
        note_path, _, _, _, _, _ = resolved_views[open_index - 1]
        from nb.utils.editor import open_in_editor

        open_in_editor(note_path)
        return

    # Calculate index width for consistent formatting
    index_width = len(str(len(resolved_views)))

    if group:
        # Group by notebook (old behavior)
        # Track original index for --open compatibility
        views_by_notebook: dict[str, list] = defaultdict(list)
        for idx, (
            path,
            rel_path,
            timestamps,
            view_count,
            linked_alias,
            nb_name,
        ) in enumerate(resolved_views, 1):
            views_by_notebook[nb_name].append(
                (idx, path, rel_path, timestamps, view_count, linked_alias)
            )

        # Sort notebooks alphabetically (empty string last, @external last)
        sorted_notebooks = sorted(
            views_by_notebook.keys(),
            key=lambda x: (x == "@external", x == "", x.lower()),
        )

        for nb_name in sorted_notebooks:
            nb_views = views_by_notebook[nb_name]

            # Get notebook display info (color and icon)
            if nb_name and nb_name != "@external":
                color, icon = get_notebook_display_info(nb_name)
                icon_prefix = f"{icon} " if icon else ""
                console.print(f"[bold {color}]{icon_prefix}{nb_name}[/bold {color}]")
            elif nb_name == "@external":
                console.print("[bold dim]@external[/bold dim]")
            else:
                console.print("[bold dim](root)[/bold dim]")

            # Sort views by most recent timestamp within each notebook
            nb_views.sort(key=lambda x: x[3][0], reverse=True)

            for (
                idx,
                _abs_path,
                rel_path,
                timestamps,
                view_count,
                linked_alias,
            ) in nb_views:
                # Format the timestamp (use most recent)
                time_str = timestamps[0].strftime(
                    f"{config.date_format} {config.time_format}"
                )

                # Determine display path
                if full:
                    display_path = str(rel_path)
                else:
                    display_path = rel_path.name

                # Show count if viewed multiple times
                count_str = ""
                if view_count > 1:
                    count_str = f" [dim](+{view_count - 1})[/dim]"

                # Show linked alias if applicable
                alias_str = ""
                if linked_alias:
                    alias_str = f" [dim](@{linked_alias})[/dim]"

                # Format index with consistent width
                idx_str = f"[dim]{idx:>{index_width}}[/dim]"

                console.print(
                    f"  {idx_str}  [dim]{time_str}[/dim]  {display_path}{alias_str}{count_str}"
                )

            console.print()  # Blank line between notebooks
    else:
        # Interleaved display (new default) - sorted by most recent first
        for idx, (
            _path,
            rel_path,
            timestamps,
            view_count,
            linked_alias,
            nb_name,
        ) in enumerate(resolved_views, 1):
            # Format the timestamp (use most recent)
            time_str = timestamps[0].strftime(
                f"{config.date_format} {config.time_format}"
            )

            # Determine display path
            if full:
                display_path = str(rel_path)
            else:
                display_path = rel_path.name

            # Show count if viewed multiple times
            count_str = ""
            if view_count > 1:
                count_str = f" [dim](+{view_count - 1})[/dim]"

            # Show linked alias if applicable
            alias_str = ""
            if linked_alias:
                alias_str = f" [dim](@{linked_alias})[/dim]"

            # Get notebook display info (color and icon)
            if nb_name and nb_name != "@external":
                color, icon = get_notebook_display_info(nb_name)
                icon_prefix = f"{icon} " if icon else ""
                nb_display = f"[{color}]{icon_prefix}{nb_name}[/{color}]"
            elif nb_name == "@external":
                nb_display = "[dim]@external[/dim]"
            else:
                nb_display = "[dim](root)[/dim]"

            # Format index with consistent width
            idx_str = f"[dim]{idx:>{index_width}}[/dim]"

            console.print(
                f"{idx_str}  [dim]{time_str}[/dim]  {nb_display}  {display_path}{alias_str}{count_str}"
            )

    # Copy to clipboard if requested
    if copy_to_clip:
        lines = []
        for (
            _path,
            rel_path,
            timestamps,
            _view_count,
            _linked_alias,
            nb_name,
        ) in resolved_views:
            time_str = timestamps[0].strftime(
                f"{config.date_format} {config.time_format}"
            )
            display_path = str(rel_path) if full else rel_path.name
            if nb_name and nb_name != "@external" and nb_name != "":
                lines.append(f"{time_str}  {nb_name}/{display_path}")
            else:
                lines.append(f"{time_str}  {display_path}")

        clipboard_text = "\n".join(lines)
        if copy_to_clipboard(clipboard_text):
            console.print(f"\n[dim]Copied {len(lines)} entries to clipboard.[/dim]")


@click.command("open")
@click.argument("note_ref", shell_complete=complete_note_ref)
@click.option(
    "--notebook",
    "-n",
    help="Notebook to open the note from",
    shell_complete=complete_notebook,
)
@click.option(
    "--no-prompt",
    is_flag=True,
    help="Don't prompt to create if note doesn't exist",
)
@click.pass_context
def open_date(
    ctx: click.Context, note_ref: str, notebook: str | None, no_prompt: bool
) -> None:
    """Open a note by date or name.

    \b
    NOTE_REF can be:
    - "last" to open the most recently modified note
    - A date like "2025-11-26" or "nov 26"
    - A relative date like "friday" or "last monday"
    - A note name (with -n: a note in that notebook)
    - A notebook/note path: "work/myproject", "work/friday"
    - A linked note alias (when used with -n for the linked note's notebook)
    - A path to a note file

    If the note doesn't exist, you'll be prompted to create it.
    Use --no-prompt to disable this behavior.

    \b
    Examples:
      nb open last                # Open the last modified note
      nb open last -n work        # Open last modified note in 'work' notebook
      nb open friday              # Friday's daily in the current notebook
      nb open "last monday"       # Open last Monday's note
      nb open myproject -n ideas  # Open ideas/myproject.md
      nb open friday -n work      # Open Friday in work notebook
      nb open mytodo -n nbcli     # Open linked note 'mytodo' in notebook 'nbcli'

    Matching, first rule that hits wins: exact name or path, a date, a prefix of the
    path or name, part of the path ("clients/acme"), the title. Several hits give a
    picker; none gives "did you mean". The current directory's notebook is searched
    first, then every notebook (-n: only that one).
    """
    from rich.prompt import Confirm

    from nb.core.notes import create_note

    show = ctx.obj and ctx.obj.get("show")

    # Handle "last" as a special case - open the most recently modified note
    if note_ref.lower() == "last":
        open_or_show_note(_last_modified(_last_scope(notebook, False)), show=show)
        return

    try:
        path = resolve_note_ref(note_ref, notebook=notebook, create_daily=True)
    except UserCancelled:
        console.print("[dim]Cancelled.[/dim]")
        raise SystemExit(1) from None

    if path:
        open_or_show_note(path, show=show)
        return

    # Note doesn't exist - try to resolve the path without requiring existence
    # Use interactive=False to avoid duplicate "not found" messages from fuzzy matching
    try:
        potential_path = resolve_note_ref(
            note_ref,
            notebook=notebook,
            ensure_exists=False,
            create_daily=False,
            interactive=False,
        )
    except UserCancelled:
        console.print("[dim]Cancelled.[/dim]")
        raise SystemExit(1) from None

    if not potential_path:
        console.print(f"[red]Could not resolve note: {note_ref}[/red]")
        raise SystemExit(1)

    # We have a potential path but the file doesn't exist
    if no_prompt:
        console.print(f"[red]Note not found: {note_ref}[/red]")
        raise SystemExit(1)

    # Prompt to create
    display_name = potential_path.name
    if Confirm.ask(f"Note '{display_name}' doesn't exist. Create it?", default=True):
        # (Dates were already created as dailies by the first resolve.)
        path = create_note(potential_path)

        if path and path.exists():
            console.print(f"[green]Created:[/green] {display_name}")
            open_or_show_note(path, show=show)
        else:
            console.print("[red]Failed to create note.[/red]")
            raise SystemExit(1)
    else:
        console.print("[dim]Cancelled.[/dim]")


@click.command("show")
@click.argument("note_ref", required=False, shell_complete=complete_note_ref)
@click.option(
    "--notebook",
    "-n",
    help="Notebook to show the note from",
    shell_complete=complete_notebook,
)
def show_note(note_ref: str | None, notebook: str | None) -> None:
    """Print a note to the console.

    \b
    NOTE_REF can be:
    - A date like "2025-11-26" or "nov 26"
    - A relative date like "friday" or "last monday"
    - A note name (with -n: a note in that notebook)
    - A notebook/note path: "work/myproject", "work/friday"
    - A linked note alias (when used with -n for the linked note's notebook)
    - A path to a note file
    - Omitted to show today's note

    \b
    Examples:
      nb show                     # Show today's daily note
      nb show friday              # Show Friday's daily note
      nb show -n work             # Show today's note in work notebook
      nb show friday -n work      # Show Friday in work notebook
      nb show myproject -n ideas  # Show ideas/myproject.md
      nb show mytodo -n nbcli     # Show linked note 'mytodo' in notebook 'nbcli'
    """
    # Default to today if no note_ref provided
    if note_ref is None:
        note_ref = "today"

    try:
        path = resolve_note_ref(note_ref, notebook=notebook, create_daily=True)
    except UserCancelled:
        console.print("[dim]Cancelled.[/dim]")
        raise SystemExit(1) from None

    if not path:
        console.print(f"[red]Could not resolve note: {note_ref}[/red]")
        raise SystemExit(1)

    print_note(path)


@click.command("new")
@click.argument("path", required=False)
@click.option(
    "--notebook",
    "-n",
    help="Notebook[/section] for the note (default: the current directory's notebook)",
    shell_complete=complete_notebook,
)
@click.option("--title", "-t", help="Title for the note")
def new_note(
    path: str | None,
    notebook: str | None,
    title: str | None,
) -> None:
    """Create a new note in the current notebook.

    PATH is relative to the notebook (and section, when the current directory or -n
    names one); `.md` is added if missing. The notebook comes from -n, else the
    directory you're in, else the default notebook. A leading notebook name in PATH
    also works ("projects/roadmap").

    Without PATH, opens today's daily (as `nb today`).

    \b
    Examples:
      nb new ideas                    # ideas.md in the current notebook
      nb new meeting -n work/clients  # work/clients/meeting.md
      nb new projects/roadmap         # projects/roadmap.md
    """
    from nb.cli.utils import get_display_path, resolve_cli_context
    from nb.core.context import split_notebook_ref

    config = get_config()

    if not path:
        full_path = ensure_daily_note(
            date.today(), resolve_cli_context(notebook).notebook
        )
        console.print(f"[green]Opening:[/green] {get_display_path(full_path)}")
        open_note(full_path)
        return

    # "projects/roadmap" with no -n: the first component names the notebook
    first, rest = split_notebook_ref(path)
    if not notebook and rest and config.get_notebook(first) is not None:
        ctx = resolve_cli_context(first)
        rel = Path(rest)
    else:
        ctx = resolve_cli_context(notebook)
        rel = Path(path)

    nb = config.get_notebook(ctx.notebook)
    if nb is None:
        console.print(f"[red]Notebook not found: {ctx.notebook}[/red]")
        raise SystemExit(1)
    base = config.notebook_root(nb)
    if ctx.section:
        base = base / ctx.section
    note_path = base / rel
    if not note_path.suffix:
        note_path = note_path.with_suffix(".md")

    try:
        full_path = create_note(note_path, title=title)
        console.print(f"[green]Created:[/green] {get_display_path(full_path)}")
        open_note(full_path)
    except FileExistsError:
        console.print(
            f"[yellow]Note already exists:[/yellow] {get_display_path(note_path)}"
        )
        if click.confirm("Open existing note?", default=True):
            open_note(note_path)
        else:
            raise SystemExit(1) from None


@click.command("edit")
@click.argument("note_ref", shell_complete=complete_note_ref)
@click.option(
    "--notebook", "-n", help="Notebook to look in", shell_complete=complete_notebook
)
def edit_note(note_ref: str, notebook: str | None) -> None:
    """Open an existing note in the editor (matched as in `nb open`, never created)."""
    try:
        path = resolve_note_ref(note_ref, notebook=notebook)
    except UserCancelled:
        console.print("[dim]Cancelled.[/dim]")
        raise SystemExit(1) from None
    if path is None or not path.exists():
        console.print(f"[red]Note not found:[/red] {note_ref}")
        raise SystemExit(1)
    open_note(path)


@click.command("log")
@click.argument("text", required=False)
@click.option(
    "--note",
    "-N",
    "target_note",
    help="Add to specific note (path, alias, or notebook/note format)",
)
@click.option(
    "--notebook",
    "-n",
    help="Whose daily to append to (or where to find --note)",
)
@click.option(
    "--paste",
    "-p",
    is_flag=True,
    help="Read content from clipboard",
)
@click.option(
    "--plain",
    "-P",
    is_flag=True,
    help="Append as-is, without a timestamp",
)
def log_to_note(
    text: str | None,
    target_note: str | None,
    notebook: str | None,
    paste: bool,
    plain: bool,
) -> None:
    """Append to a note with a timestamp (defaults to today's daily note).

    The daily is the current notebook's (see `nb today`); -n picks another.

    Prepends a timestamp using configured date_format and time_format, unless
    --plain is given. Accepts text as an argument, from stdin (piped input), or from
    clipboard (--paste). All sources are combined if multiple are provided.

    \b
    Examples:
      nb log "Started working on feature X"              # Today's daily note
      nb log --plain "Quick thought"                     # No timestamp
      nb log "Status update" --note work/project         # Specific note

    \b
    Clipboard examples:
      nb log --paste                                     # Log clipboard to today's note
      nb log --paste --note work/project                 # Log clipboard to specific note

    \b
    Piping examples:
      git diff --stat | nb log --note work/changes      # Log git changes
      echo "Completed task" | nb log                     # Log via pipe
    """
    config = get_config()

    # Gather content from all sources (clipboard, stdin, argument)
    parts = []

    if paste:
        clipboard = get_clipboard_content()
        if clipboard:
            parts.append(clipboard)
        else:
            console.print("[yellow]Warning: Clipboard is empty.[/yellow]")

    stdin = get_stdin_content()
    if stdin:
        parts.append(stdin)

    if text:
        parts.append(text)

    content = "\n".join(parts).strip() if parts else None

    if not content:
        console.print("[red]No content provided.[/red]")
        console.print('[dim]Usage: nb log "text" or nb log --paste[/dim]')
        raise SystemExit(1)

    if plain:
        timestamped_content = content
    else:
        now = datetime.now()
        timestamp = now.strftime(f"{config.date_format} {config.time_format}")
        timestamped_content = f"{timestamp}: {content}"

    if target_note:
        resolved_path = resolve_note_ref(target_note, notebook=notebook)
        if not resolved_path:
            console.print(f"[red]Note not found: {target_note}[/red]")
            raise SystemExit(1)

        # Append the timestamped content
        with resolved_path.open("a", encoding="utf-8") as f:
            f.write(f"\n{timestamped_content}\n")

        console.print(f"[green]Logged to {resolved_path.name}[/green]")
    else:
        # Default: today's daily in the context notebook
        from nb.cli.utils import resolve_cli_context

        path = ensure_daily_note(date.today(), resolve_cli_context(notebook).notebook)
        append_to_daily_note(path, timestamped_content)

        console.print(f"[green]Logged to {path.name}[/green]")


@click.command("list")
@click.argument("notebook", required=False, shell_complete=complete_notebook)
@click.option(
    "--notebook",
    "-n",
    "notebook_opt",
    help="Filter by notebook (alternative to positional argument)",
    shell_complete=complete_notebook,
)
@click.option(
    "--all", "-a", "all_notes", is_flag=True, help="List all notes in all notebooks"
)
@click.option("--week", is_flag=True, help="Show this week's notes")
@click.option("--month", is_flag=True, help="Show this month's notes")
@click.option("--full", "-F", is_flag=True, help="Show full path to notes")
@click.option(
    "--details", "-d", is_flag=True, help="Show extra details (todo count, mtime, etc.)"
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
    "--tree",
    "-T",
    is_flag=True,
    help="Display notes as a tree grouped by subdirectory sections",
)
@click.option(
    "--limit",
    "-l",
    type=int,
    default=5,
    help="Notes to show per notebook (default 5)",
)
def list_notes_cmd(
    notebook: str | None,
    notebook_opt: str | None,
    all_notes: bool,
    week: bool,
    month: bool,
    full: bool,
    details: bool,
    section: tuple[str, ...],
    exclude_section: tuple[str, ...],
    tree: bool,
    limit: int,
) -> None:
    """List notes.

    NOTEBOOK is an optional notebook name to filter by. You can also use -n/--notebook.

    By default, shows the most recently modified notes grouped by notebook.

    \b
    Examples:
      nb list                  # List recently modified notes per notebook
      nb list work             # List notes in 'work' notebook
      nb list -n work          # Same as above (alternative syntax)
      nb list --all            # List all notes in all notebooks
      nb list --week           # List this week's daily notes
      nb list work --week      # List this week's notes in 'work' notebook
      nb list -l 10            # Show 10 notes per notebook

    With --details/-d, shows extra information:
    - Todo count (incomplete todos in the note)
    - Last modified time
    - Note date (from frontmatter)
    - Excluded status (if note is excluded from nb todo)
    """
    # Resolve notebook: positional argument takes precedence over option
    notebook = notebook or notebook_opt
    from nb.core.notes import (
        NoteDetails,
        get_all_notes,
        get_latest_notes_per_notebook,
        get_note_details_batch,
        get_notebook_notes_with_metadata,
        list_notebook_notes_by_date,
    )

    def format_details_str(d: NoteDetails | None) -> str:
        """Format note details as a string for display."""
        if d is None:
            return ""

        parts = []

        # Todo count
        if d.todo_count > 0:
            parts.append(
                f"[cyan]{d.todo_count} todo{'s' if d.todo_count != 1 else ''}[/cyan]"
            )

        # Note date
        if d.note_date:
            parts.append(f"[dim]{d.note_date}[/dim]")

        # Mtime (relative)
        if d.mtime:
            from datetime import datetime, timedelta

            now = datetime.now()
            mtime_dt = datetime.fromtimestamp(d.mtime)
            diff = now - mtime_dt

            if diff < timedelta(minutes=1):
                mtime_str = "just now"
            elif diff < timedelta(hours=1):
                mins = int(diff.total_seconds() / 60)
                mtime_str = f"{mins}m ago"
            elif diff < timedelta(days=1):
                hours = int(diff.total_seconds() / 3600)
                mtime_str = f"{hours}h ago"
            elif diff < timedelta(days=7):
                days = diff.days
                mtime_str = f"{days}d ago"
            else:
                mtime_str = mtime_dt.strftime("%b %d")
            parts.append(f"[dim]mod: {mtime_str}[/dim]")

        return "  ".join(parts)

    def filter_notes_by_sections(
        note_paths: list,
        include_sections: tuple[str, ...],
        exclude_sections: tuple[str, ...],
    ) -> list:
        """Filter notes by path-based sections."""
        from nb.core.notes import get_sections_for_path

        if not include_sections and not exclude_sections:
            return note_paths

        filtered = []
        for item in note_paths:
            # Handle both plain Path and tuple (path, title, tags, ...)
            if isinstance(item, tuple):
                note_path = item[0]
            else:
                note_path = item

            note_sections = get_sections_for_path(note_path)

            # Check include filter (any match)
            if include_sections:
                if not any(s in note_sections for s in include_sections):
                    continue

            # Check exclude filter (none should match)
            if exclude_sections:
                if any(s in note_sections for s in exclude_sections):
                    continue

            filtered.append(item)
        return filtered

    def render_notes_tree(
        notes: list,
        notebook_name: str,
        full_path: bool,
        details_map: dict,
        format_details_fn,
    ) -> None:
        """Render notes as a tree grouped by subdirectory sections."""
        from rich.tree import Tree

        from nb.core.notes import get_sections_for_path

        config = get_config()

        # Get notebook display info
        color, icon = get_notebook_display_info(notebook_name)
        icon_prefix = f"{icon} " if icon else ""

        # Build tree structure
        root = Tree(f"[bold {color}]{icon_prefix}{notebook_name}[/bold {color}]")
        section_nodes: dict = {}  # Maps section path tuple to tree node

        for item in notes:
            # Handle tuple format (path, title, tags, is_linked, alias)
            if isinstance(item, tuple):
                note_path = item[0]
                title = item[1] if len(item) > 1 else None
                tags = item[2] if len(item) > 2 else []
            else:
                note_path = item
                title = None
                tags = []

            # Convert absolute path to relative path for section extraction
            try:
                rel_path = note_path.relative_to(config.notes_root)
            except ValueError:
                # External/linked note - use the path as-is
                rel_path = note_path

            note_sections = get_sections_for_path(rel_path)

            # Find or create parent node
            parent = root
            for i, sec in enumerate(note_sections):
                section_key = tuple(note_sections[: i + 1])
                if section_key not in section_nodes:
                    section_nodes[section_key] = parent.add(f"[dim]{sec}/[/dim]")
                parent = section_nodes[section_key]

            # Build note display
            display = title if title else note_path.stem
            tags_str = " ".join(f"[yellow]#{t}[/yellow]" for t in tags) if tags else ""
            path_display = f"[dim]({note_path if full_path else note_path.stem})[/dim]"

            note_parts = [display]
            if tags_str:
                note_parts.append(tags_str)
            note_parts.append(path_display)

            # Add details if available
            if details_map and note_path in details_map:
                details_str = format_details_fn(details_map[note_path])
                if details_str:
                    note_parts.append(details_str)

            parent.add(" ".join(note_parts))

        console.print(root)

    if week or month:
        # Get date range
        from nb.utils.dates import get_month_range, get_week_range

        if week:
            start, end = get_week_range()
        else:
            start, end = get_month_range()

        if notebook:
            # Filter specific notebook by date
            notes = list_notebook_notes_by_date(notebook, start=start, end=end)
        else:
            # Default: the context notebook's dailies
            notes = list_daily_notes(start=start, end=end)

        # Apply section filters
        notes = filter_notes_by_sections(notes, section, exclude_section)

        if not notes:
            msg = (
                f"No notes found in {notebook}" if notebook else "No daily notes found"
            )
            if section or exclude_section:
                msg += " matching section filters"
            console.print(f"[dim]{msg}.[/dim]")
            return

        # Get details if requested
        details_map = get_note_details_batch(notes) if details else {}

        for note_path in notes:
            base = str(note_path) if full else note_path.stem
            if details:
                d = details_map.get(note_path)
                details_str = format_details_str(d)
                console.print(f"{base}  {details_str}" if details_str else base)
            else:
                console.print(base)
    elif notebook:
        # Get notes with metadata (title, tags, linked status)
        notes_meta = get_notebook_notes_with_metadata(notebook)

        # Apply section filters
        notes_meta = filter_notes_by_sections(notes_meta, section, exclude_section)

        if not notes_meta:
            msg = f"No notes in {notebook}"
            if section or exclude_section:
                msg += " matching section filters"
            console.print(f"[dim]{msg}.[/dim]")
            return

        # Get extra details if requested
        if details:
            note_paths = [note_path for note_path, _, _, _, _ in notes_meta]
            details_map = get_note_details_batch(note_paths)
        else:
            details_map = {}

        # Use tree display if --tree flag is set
        if tree:
            render_notes_tree(
                notes_meta, notebook, full, details_map, format_details_str
            )
            return

        for note_path, title, tags, is_linked, alias in notes_meta:
            # Build display name (title or stem)
            display = title if title else note_path.stem

            # Build tags string
            tags_str = " ".join(f"[yellow]#{t}[/yellow]" for t in tags) if tags else ""

            # Build base output
            if is_linked:
                if alias:
                    linked_info = f"[cyan]{alias}[/cyan] [dim](linked)[/dim]"
                else:
                    linked_info = "[dim](linked)[/dim]"
                base_parts = [f"  {display}"]
                if tags_str:
                    base_parts.append(tags_str)
                base_parts.append(
                    f"[dim]({note_path if full else note_path.stem})[/dim]"
                )
                base_parts.append(linked_info)
            else:
                base_parts = [f"  {display}"]
                if tags_str:
                    base_parts.append(tags_str)
                base_parts.append(
                    f"[dim]({note_path if full else note_path.stem})[/dim]"
                )

            base = " ".join(base_parts)

            if details:
                d = details_map.get(note_path)
                details_str = format_details_str(d)
                console.print(f"{base}  {details_str}" if details_str else base)
            else:
                console.print(base)
    elif all_notes:
        # List all notes in all notebooks (one line each)
        all_notes_list = get_all_notes()

        # Apply section filters
        all_notes_list = filter_notes_by_sections(
            all_notes_list, section, exclude_section
        )

        if not all_notes_list:
            msg = "No notes found"
            if section or exclude_section:
                msg += " matching section filters"
            console.print(f"[dim]{msg}.[/dim]")
            return

        # Get details if requested
        if details:
            note_paths = [note_path for note_path, _, _, _ in all_notes_list]
            details_map = get_note_details_batch(note_paths)
        else:
            details_map = {}

        current_notebook = None
        for note_path, title, nb_name, tags in all_notes_list:
            if nb_name != current_notebook:
                color, icon = get_notebook_display_info(nb_name)
                icon_prefix = f"{icon} " if icon else ""
                console.print(f"[bold {color}]{icon_prefix}{nb_name}[/bold {color}]")
                current_notebook = nb_name
            display = title if title else note_path.stem
            tags_str = " ".join(f"[yellow]#{t}[/yellow]" for t in tags) if tags else ""

            base_parts = [f"  {display}"]
            if tags_str:
                base_parts.append(tags_str)
            base_parts.append(f"[dim]({note_path if full else note_path.stem})[/dim]")
            base = " ".join(base_parts)

            if details:
                d = details_map.get(note_path)
                details_str = format_details_str(d)
                console.print(f"{base}  {details_str}" if details_str else base)
            else:
                console.print(base)
    else:
        # Default: List N most recently modified notes from each notebook
        notes_by_notebook = get_latest_notes_per_notebook(limit=limit)

        if not notes_by_notebook:
            console.print("[dim]No notes found.[/dim]")
            return

        # Apply section filters to each notebook's notes
        if section or exclude_section:
            filtered_by_notebook = {}
            for nb_name, nb_notes in notes_by_notebook.items():
                filtered = filter_notes_by_sections(nb_notes, section, exclude_section)
                if filtered:
                    filtered_by_notebook[nb_name] = filtered
            notes_by_notebook = filtered_by_notebook

            if not notes_by_notebook:
                console.print("[dim]No notes found matching section filters.[/dim]")
                return

        # Get details if requested
        if details:
            all_paths: list[Path] = []
            for nb_notes in notes_by_notebook.values():
                all_paths.extend(note_path for note_path, _, _ in nb_notes)
            details_map = get_note_details_batch(all_paths)
        else:
            details_map = {}

        for nb_name in sorted(notes_by_notebook.keys()):
            nb_notes_list = notes_by_notebook[nb_name]
            color, icon = get_notebook_display_info(nb_name)
            icon_prefix = f"{icon} " if icon else ""
            console.print(f"[bold {color}]{icon_prefix}{nb_name}[/bold {color}]")
            for note_path, title, tags in nb_notes_list:
                display = title if title else note_path.stem
                tags_str = (
                    " ".join(f"[yellow]#{t}[/yellow]" for t in tags) if tags else ""
                )

                base_parts = [f"  {display}"]
                if tags_str:
                    base_parts.append(tags_str)
                base_parts.append(
                    f"[dim]({note_path if full else note_path.stem})[/dim]"
                )
                base = " ".join(base_parts)

                if details:
                    d = details_map.get(note_path)
                    details_str = format_details_str(d)
                    console.print(f"{base}  {details_str}" if details_str else base)
                else:
                    console.print(base)


@click.command("delete")
@click.argument("note_ref", shell_complete=complete_note_ref)
@click.option(
    "--notebook",
    "-n",
    help="Notebook containing the note",
    shell_complete=complete_notebook,
)
@click.option("--force", "-f", is_flag=True, help="Skip confirmation")
def delete_note_cmd(note_ref: str, notebook: str | None, force: bool) -> None:
    """Delete a note from the filesystem and database.

    NOTE_REF can be a note path, name, alias, or date (for daily notes).
    Use --notebook/-n to specify which notebook the note is in.

    This will also delete all todos from that note.

    Note: Linked notes cannot be deleted. Use 'nb unlink' to remove them.

    \b
    Examples:
      nb delete friday                 # Delete Friday's daily note
      nb delete myproject -n work      # Delete work/myproject.md
      nb delete work/myproject         # Delete using notebook/note format
      nb delete friday -f              # Skip confirmation
    """
    from rich.prompt import Confirm

    from nb.cli.utils import get_display_path

    config = get_config()

    try:
        path = resolve_note_ref(note_ref, notebook=notebook)
    except UserCancelled:
        console.print("[dim]Cancelled.[/dim]")
        raise SystemExit(1) from None

    if not path:
        console.print(f"[red]Could not resolve note: {note_ref}[/red]")
        raise SystemExit(1)

    # Get display path for user feedback
    display_path = get_display_path(path)

    # Show confirmation unless --force
    if not force:
        console.print(f"\n[bold]Delete note:[/bold] {display_path}")

        if not Confirm.ask("Are you sure?", default=False):
            console.print("[dim]Cancelled.[/dim]")
            raise SystemExit(0)

    # Delete the note
    try:
        delete_note(path, notes_root=config.notes_root)
        console.print(f"[green]Deleted:[/green] {display_path}")
    except FileNotFoundError:
        console.print(f"[red]Note not found: {display_path}[/red]")
        raise SystemExit(1) from None
    except ValueError as e:
        console.print(f"[red]{e}[/red]")
        raise SystemExit(1) from None


@click.command("where")
@click.argument("ref", shell_complete=complete_note_ref)
@click.option(
    "--notebook",
    "-n",
    help="Notebook context for resolving note",
    shell_complete=complete_notebook,
)
def where_cmd(ref: str, notebook: str | None) -> None:
    """Print the full path to a notebook, note, or alias.

    REF can be:
    - A notebook name: prints path to notebook directory
    - A note name/path/date: prints path to note file
    - A linked note alias: prints path to linked file

    When multiple matches exist, all paths are printed (one per line).

    \b
    Examples:
      nb where daily              # Path to daily notebook directory
      nb where friday             # Path to Friday's daily note
      nb where myproject -n work  # Path to work/myproject.md
    """
    from nb.core.links import get_linked_note, get_linked_note_in_notebook

    config = get_config()
    paths_found: list[Path] = []

    # 1. Check if it's a notebook name
    nb_config = config.get_notebook(ref)
    if nb_config:
        nb_path = config.get_notebook_path(ref)
        if nb_path and nb_path.exists():
            paths_found.append(nb_path)

    # 3. Check linked notes
    if notebook:
        linked = get_linked_note_in_notebook(notebook, ref)
        if linked and linked.path.exists() and linked.path not in paths_found:
            paths_found.append(linked.path)
    else:
        linked = get_linked_note(ref)
        if linked and linked.path.exists() and linked.path not in paths_found:
            paths_found.append(linked.path)

    # 4. Try to resolve as a note reference (non-interactive)
    try:
        note_path = resolve_note_ref(
            ref,
            notebook=notebook,
            interactive=False,
        )
        if note_path and note_path.exists() and note_path not in paths_found:
            paths_found.append(note_path)
    except UserCancelled:
        pass

    # Output results
    if not paths_found:
        console.print(f"[red]Not found: {ref}[/red]")
        raise SystemExit(1)

    for p in paths_found:
        # Print absolute path (plain text for piping)
        print(str(p.resolve()))


@click.command("mv")
@click.argument("source_ref", shell_complete=complete_note_ref)
@click.argument("dest_ref")
@click.option("--force", "-f", is_flag=True, help="Overwrite destination if exists")
def mv_cmd(source_ref: str, dest_ref: str, force: bool) -> None:
    """Move a note to a new location.

    SOURCE_REF and DEST_REF can be:
    - notebook/note format (e.g., work/project -> archive/project)
    - Just a note name with notebook context
    - A date (that day's daily)

    Moving a note will:
    - Move the file to the new location
    - Update the database index
    - Generate new todo IDs (since IDs include the file path)

    \b
    Examples:
      nb mv work/old-project archive/old-project
      nb mv daily/friday archive/2025-01-10
      nb mv myproject work/myproject        # Move myproject.md to work/
      nb mv work/draft work/final -f        # Overwrite if exists
    """
    from nb.cli.utils import get_display_path

    config = get_config()

    # Resolve source path
    try:
        source_path = resolve_note_ref(source_ref)
    except UserCancelled:
        console.print("[dim]Cancelled.[/dim]")
        raise SystemExit(1) from None

    if not source_path:
        console.print(f"[red]Could not resolve source note: {source_ref}[/red]")
        raise SystemExit(1)

    # Parse destination - could be notebook/note or just notebook
    dest_parts = dest_ref.split("/", 1)
    if len(dest_parts) == 1:
        # Just a name, put in same notebook as source
        dest_path = source_path.parent / f"{dest_ref}.md"
    else:
        # Full notebook/note path
        dest_path = config.notes_root / f"{dest_ref}.md"

    source_display = get_display_path(source_path)

    try:
        result = move_note(
            source_path, dest_path, notes_root=config.notes_root, force=force
        )
        console.print(
            f"[green]Moved:[/green] {source_display} -> {get_display_path(result)}"
        )
    except FileNotFoundError as e:
        console.print(f"[red]{e}[/red]")
        raise SystemExit(1) from None
    except FileExistsError as e:
        console.print(f"[red]{e}[/red]")
        raise SystemExit(1) from None
    except ValueError as e:
        console.print(f"[red]{e}[/red]")
        raise SystemExit(1) from None


@click.command("cp")
@click.argument("source_ref", shell_complete=complete_note_ref)
@click.argument("dest_ref")
def cp_cmd(source_ref: str, dest_ref: str) -> None:
    """Copy a note to a new location.

    SOURCE_REF and DEST_REF can be:
    - notebook/note format (e.g., work/template -> work/new-project)
    - Just a note name with notebook context
    - A date (that day's daily)

    Copying a note will:
    - Create a copy at the new location
    - Index the new note
    - Generate new todo IDs for the copy (since IDs include the file path)

    \b
    Examples:
      nb cp work/template work/new-project
      nb cp daily/friday archive/2025-01-10
      nb cp mytemplate work/myproject        # Copy to work/
    """
    from nb.cli.utils import get_display_path

    config = get_config()

    # Resolve source path
    try:
        source_path = resolve_note_ref(source_ref)
    except UserCancelled:
        console.print("[dim]Cancelled.[/dim]")
        raise SystemExit(1) from None

    if not source_path:
        console.print(f"[red]Could not resolve source note: {source_ref}[/red]")
        raise SystemExit(1)

    # Parse destination - could be notebook/note or just notebook
    dest_parts = dest_ref.split("/", 1)
    if len(dest_parts) == 1:
        # Just a name, put in same notebook as source
        dest_path = source_path.parent / f"{dest_ref}.md"
    else:
        # Full notebook/note path
        dest_path = config.notes_root / f"{dest_ref}.md"

    source_display = get_display_path(source_path)

    try:
        result = copy_note(source_path, dest_path, notes_root=config.notes_root)
        console.print(
            f"[green]Copied:[/green] {source_display} -> {get_display_path(result)}"
        )
    except FileNotFoundError as e:
        console.print(f"[red]{e}[/red]")
        raise SystemExit(1) from None
    except FileExistsError as e:
        console.print(f"[red]{e}[/red]")
        raise SystemExit(1) from None
    except ValueError as e:
        console.print(f"[red]{e}[/red]")
        raise SystemExit(1) from None
