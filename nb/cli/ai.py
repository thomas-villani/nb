"""AI-powered CLI commands: note summarization (`nb summarize`, `nb tldr`).

Conversational features (ask, planning, research, review) were removed in favor of the
MCP server — an MCP-connected agent does them better. See docs/simplification.md.
"""

from __future__ import annotations

import sys
from typing import Literal

import click
from rich.console import Console
from rich.markdown import Markdown

from nb.cli.completion import complete_notebook

console = Console()
# ============================================================================
# Summarize Command
# ============================================================================


def _base_summarize_options(f):
    """Base options for summarize and tldr commands (without model selection)."""
    # Apply options in reverse order (Click decorator stacking)
    f = click.option(
        "--copy",
        "-C",
        "copy_to_clip",
        is_flag=True,
        help="Copy summary to clipboard.",
    )(f)
    f = click.option(
        "--stream/--no-stream",
        default=True,
        help="Stream the response (default: stream).",
    )(f)
    f = click.option(
        "--prompt",
        "-p",
        "custom_prompt",
        help="Custom instructions for the summary.",
    )(f)
    f = click.option(
        "--front-matter",
        "-fm",
        is_flag=True,
        help="Store summary in source note's YAML frontmatter.",
    )(f)
    f = click.option(
        "--output",
        "-o",
        "output",
        is_flag=False,
        flag_value="today",
        default=None,
        help="Save output to note. NOTEBOOK/NOTE for specific note, NOTEBOOK for new note, or 'today'.",
    )(f)
    f = click.option(
        "--days",
        "-d",
        type=int,
        help="Limit to last N days (for notebook/tag summaries).",
    )(f)
    f = click.option(
        "--tag",
        "-t",
        help="Filter to notes with this tag.",
    )(f)
    f = click.option(
        "--notebook",
        "-n",
        "notebook",
        help="Filter to notes from this notebook.",
        shell_complete=complete_notebook,
    )(f)
    f = click.argument("target", required=False)(f)
    return f


def summarize_options(f):
    """Options for summarize command (uses smart model by default)."""
    f = click.option(
        "--smart/--fast",
        "use_smart",
        default=True,
        help="Use smart model (better) or fast model (cheaper). Default: smart.",
    )(f)
    f = _base_summarize_options(f)
    return f


def tldr_options(f):
    """Options for tldr command (uses fast model by default)."""
    f = click.option(
        "--smart/--fast",
        "use_smart",
        default=False,
        help="Use smart model (better) or fast model (cheaper). Default: fast.",
    )(f)
    f = _base_summarize_options(f)
    return f


@click.command(name="summarize")
@summarize_options
def summarize_command(
    target: str | None,
    notebook: str | None,
    tag: str | None,
    days: int | None,
    output: str | None,
    front_matter: bool,
    custom_prompt: str | None,
    stream: bool,
    use_smart: bool,
    copy_to_clip: bool,
) -> None:
    """Summarize notes with AI.

    Generates a comprehensive summary of one or more notes.

    \b
    Examples:
        nb summarize                      # Summarize today's note
        nb summarize yesterday            # Summarize yesterday's note
        nb summarize work                 # Summarize all notes in work notebook
        nb summarize work/meeting-notes   # Summarize specific note
        nb summarize --tag project-x      # Summarize notes with tag
        nb summarize work --days 7        # Week summary for notebook
        nb summarize -o today             # Save to today's note
        nb summarize -o work              # Save to new note in work notebook
        nb summarize --front-matter       # Store in source's frontmatter
    """
    _run_summarize(
        target=target,
        notebook=notebook,
        tag=tag,
        days=days,
        output=output,
        front_matter=front_matter,
        custom_prompt=custom_prompt,
        stream=stream,
        use_smart=use_smart,
        mode="summarize",
        copy_to_clip=copy_to_clip,
    )


@click.command(name="tldr")
@tldr_options
def tldr_command(
    target: str | None,
    notebook: str | None,
    tag: str | None,
    days: int | None,
    output: str | None,
    front_matter: bool,
    custom_prompt: str | None,
    stream: bool,
    use_smart: bool,
    copy_to_clip: bool,
) -> None:
    """Quick 1-2 sentence summary of notes.

    Like 'summarize' but produces ultra-brief summaries.
    Uses the fast model by default (use --smart to override).

    \b
    Examples:
        nb tldr                           # TLDR today's note
        nb tldr work --days 7             # Week TLDR for work
        nb tldr --tag meeting             # TLDR meeting notes
        nb tldr -o work                   # Save TLDR to new note in work
    """
    _run_summarize(
        target=target,
        notebook=notebook,
        tag=tag,
        days=days,
        output=output,
        front_matter=front_matter,
        custom_prompt=custom_prompt,
        stream=stream,
        use_smart=use_smart,
        mode="tldr",
        copy_to_clip=copy_to_clip,
    )


def _run_summarize(
    target: str | None,
    notebook: str | None,
    tag: str | None,
    days: int | None,
    output: str | None,
    front_matter: bool,
    custom_prompt: str | None,
    stream: bool,
    use_smart: bool,
    mode: Literal["summarize", "tldr"],
    copy_to_clip: bool = False,
) -> None:
    """Shared implementation for summarize and tldr commands."""
    from datetime import date
    from pathlib import Path

    from nb.core.ai.summarize import (
        append_summary_to_note,
        resolve_target,
        update_note_frontmatter_summary,
    )
    from nb.core.clip import slugify
    from nb.core.llm import LLMConfigError, LLMError

    try:
        # Resolve target to notes
        with console.status("[bold blue]Finding notes to summarize...[/bold blue]"):
            resolved = resolve_target(
                target=target,
                notebook=notebook,
                tag=tag,
                days=days,
            )

        if not resolved.notes:
            console.print("[yellow]No notes found to summarize.[/yellow]")
            sys.exit(1)

        # Display what we're summarizing
        console.print(
            f"[dim]Summarizing: {resolved.description} ({len(resolved.notes)} note(s))[/dim]"
        )
        console.print()

        # Single note vs multi-note handling
        if len(resolved.notes) == 1:
            # Single note - direct summarization
            result = _summarize_single_note(
                resolved.notes[0],
                mode=mode,
                custom_prompt=custom_prompt,
                stream=stream,
                use_smart=use_smart,
            )
        else:
            # Multi-note - map-reduce
            result = _summarize_multiple_notes(
                resolved,
                mode=mode,
                custom_prompt=custom_prompt,
                use_smart=use_smart,
            )

        # Handle --front-matter: update source note(s)
        if front_matter:
            for note in resolved.notes:
                # Find individual summary for this note
                individual = next(
                    (s for s in result.individual_summaries if s.path == note.path),
                    None,
                )
                summary_text = individual.summary if individual else result.summary
                update_note_frontmatter_summary(note.path, summary_text)
            console.print(
                f"\n[green]Updated frontmatter in {len(resolved.notes)} note(s)[/green]"
            )

        # Handle --output: save to output note
        if output:
            if output == "today":
                note_path = None  # Will use today's note
            elif "/" in output or output.endswith(".md"):
                # Explicit path: NOTEBOOK/NOTE or path.md
                note_path = Path(output)
            else:
                # Just notebook name - create new note with date prefix
                today = date.today().isoformat()
                slug = slugify(resolved.description)
                note_path = Path(output) / f"{today}-summary-{slug}.md"

            saved_path = append_summary_to_note(
                result.summary,
                resolved.description,
                note_path=note_path,
            )
            console.print(f"\n[green]Summary saved to {saved_path}[/green]")

        # Token usage
        if result.input_tokens or result.output_tokens:
            console.print(
                f"\n[dim]Tokens: {result.input_tokens} in, {result.output_tokens} out[/dim]"
            )

        # Copy to clipboard if requested
        if copy_to_clip and result.summary:
            from nb.cli.utils import copy_to_clipboard

            if copy_to_clipboard(result.summary):
                console.print("[dim]Copied summary to clipboard.[/dim]")

    except LLMConfigError as e:
        console.print(f"[red]Configuration error:[/red] {e}")
        console.print(
            "\n[dim]Hint: Set ANTHROPIC_API_KEY environment variable or configure "
            "with 'nb config set llm.api_key <key>'[/dim]"
        )
        sys.exit(1)
    except LLMError as e:
        console.print(f"[red]LLM error:[/red] {e}")
        sys.exit(1)
    except ValueError as e:
        console.print(f"[yellow]{e}[/yellow]")
        sys.exit(1)


def _summarize_single_note(
    note,
    mode: Literal["summarize", "tldr"],
    custom_prompt: str | None,
    stream: bool,
    use_smart: bool,
):
    """Summarize a single note, handling streaming vs non-streaming."""
    from nb.core.ai.summarize import (
        NoteSummary,
        SummarizeResult,
        summarize_note,
        summarize_note_stream,
    )

    if stream:
        console.print(f"[bold]{'TLDR' if mode == 'tldr' else 'Summary'}:[/bold]")
        full_response = ""
        final_chunk = None

        for chunk in summarize_note_stream(
            note,
            mode=mode,
            custom_prompt=custom_prompt,
            use_smart_model=use_smart,
        ):
            if chunk.content:
                console.print(chunk.content, end="")
                full_response += chunk.content
            if chunk.is_final:
                final_chunk = chunk

        console.print()  # Final newline

        return SummarizeResult(
            summary=full_response,
            sources=[note],
            individual_summaries=[
                NoteSummary(
                    path=note.path,
                    title=note.title,
                    summary=full_response,
                    notebook=note.notebook,
                )
            ],
            input_tokens=(final_chunk.input_tokens or 0) if final_chunk else 0,
            output_tokens=(final_chunk.output_tokens or 0) if final_chunk else 0,
        )
    else:
        with console.status(
            f"[bold blue]Generating {'TLDR' if mode == 'tldr' else 'summary'}...[/bold blue]"
        ):
            summary = summarize_note(
                note,
                mode=mode,
                custom_prompt=custom_prompt,
                use_smart_model=use_smart,
            )

        console.print(f"[bold]{'TLDR' if mode == 'tldr' else 'Summary'}:[/bold]")
        console.print(Markdown(summary.summary))

        # We don't have token info from non-streaming single note
        return SummarizeResult(
            summary=summary.summary,
            sources=[note],
            individual_summaries=[summary],
        )


def _summarize_multiple_notes(
    target,
    mode: Literal["summarize", "tldr"],
    custom_prompt: str | None,
    use_smart: bool,
):
    """Summarize multiple notes using map-reduce."""
    from rich.progress import Progress, SpinnerColumn, TextColumn

    from nb.core.ai.summarize import summarize_notes_map_reduce

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
    ) as progress:
        task = progress.add_task(
            f"[bold blue]Summarizing {len(target.notes)} notes...[/bold blue]",
            total=len(target.notes),
        )

        def update_progress(current, total, title):
            progress.update(
                task,
                description=f"[bold blue]Summarizing ({current}/{total}): {title}[/bold blue]",
                completed=current,
            )

        result = summarize_notes_map_reduce(
            target,
            mode=mode,
            custom_prompt=custom_prompt,
            use_smart_model=use_smart,
            progress_callback=update_progress,
        )

    console.print(f"\n[bold]{'TLDR' if mode == 'tldr' else 'Summary'}:[/bold]")
    console.print(Markdown(result.summary))

    return result


def register_ai_commands(cli: click.Group) -> None:
    """Register AI commands with the main CLI."""
    cli.add_command(summarize_command)
    cli.add_command(tldr_command)
