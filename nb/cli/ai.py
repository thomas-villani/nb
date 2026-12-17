"""`nb summarize`: AI summaries of notes.

Conversational features (ask, planning, research, review) were removed in favor of the
MCP server, where an MCP-connected agent does them better. See docs/design/simplification.md.
"""

from __future__ import annotations

import sys

import click
from rich.console import Console
from rich.markdown import Markdown

from nb.cli.completion import complete_notebook

console = Console()


@click.command(name="summarize")
@click.argument("target", required=False)
@click.option(
    "--notebook",
    "-n",
    "notebook",
    help="Summarize this notebook's notes.",
    shell_complete=complete_notebook,
)
@click.option("--tag", "-t", help="Only notes with this tag.")
@click.option("--days", "-d", type=int, help="Only notes from the last N days.")
@click.option(
    "--output",
    "-o",
    "output",
    is_flag=False,
    flag_value="today",
    default=None,
    help="Save to a note: NOTEBOOK/NOTE, NOTEBOOK (new note), or 'today'.",
)
@click.option(
    "--front-matter",
    "-fm",
    is_flag=True,
    help="Store the summary in the note's YAML frontmatter (single note only).",
)
@click.option("--prompt", "-p", "custom_prompt", help="Extra instructions.")
@click.option(
    "--stream/--no-stream", default=True, help="Stream the response (default: stream)."
)
@click.option(
    "--smart/--fast",
    "use_smart",
    default=True,
    help="Smart model (better) or fast model (cheaper). Default: smart.",
)
@click.option(
    "--copy", "-C", "copy_to_clip", is_flag=True, help="Copy summary to clipboard."
)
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

    For a notebook or tag, every matching note goes into one request, including files
    added with `nb add` (documents as their converted text). If they don't all fit,
    the longest notes are trimmed to their beginning and end.

    \b
    Examples:
        nb summarize                      # Today's note
        nb summarize yesterday            # Yesterday's note
        nb summarize work                 # Everything in the work notebook
        nb summarize work/meeting-notes   # One note
        nb summarize --tag project-x      # Notes with a tag
        nb summarize work --days 7        # The last week of a notebook
        nb summarize work -p "focus on decisions"
        nb summarize -o today             # Append the summary to today's note
    """
    from datetime import date
    from pathlib import Path

    from nb.core.ai.summarize import (
        append_summary_to_note,
        resolve_target,
        summarize,
        summarize_stream,
        update_note_frontmatter_summary,
    )
    from nb.core.clip import slugify
    from nb.core.llm import LLMConfigError, LLMError

    try:
        with console.status("[bold blue]Finding notes to summarize...[/bold blue]"):
            resolved = resolve_target(
                target=target, notebook=notebook, tag=tag, days=days
            )
        if not resolved.notes:
            console.print("[yellow]No notes found to summarize.[/yellow]")
            sys.exit(1)
        if front_matter and len(resolved.notes) > 1:
            console.print(
                "[yellow]--front-matter works on a single note; "
                f"this target has {len(resolved.notes)}.[/yellow]"
            )
            sys.exit(1)

        console.print(
            f"[dim]Summarizing: {resolved.description} "
            f"({len(resolved.notes)} note(s))[/dim]\n"
        )

        if stream:
            console.print("[bold]Summary:[/bold]")
            text = ""
            input_tokens = output_tokens = 0
            for chunk in summarize_stream(resolved, custom_prompt, use_smart):
                if chunk.content:
                    console.print(chunk.content, end="")
                    text += chunk.content
                if chunk.is_final:
                    input_tokens = chunk.input_tokens or 0
                    output_tokens = chunk.output_tokens or 0
            console.print()
        else:
            with console.status("[bold blue]Generating summary...[/bold blue]"):
                result = summarize(resolved, custom_prompt, use_smart)
            console.print("[bold]Summary:[/bold]")
            console.print(Markdown(result.summary))
            text = result.summary
            input_tokens, output_tokens = result.input_tokens, result.output_tokens

        if front_matter:
            update_note_frontmatter_summary(resolved.notes[0].path, text)
            console.print("\n[green]Updated the note's frontmatter[/green]")

        if output:
            if output == "today":
                note_path = None
            elif "/" in output or output.endswith(".md"):
                note_path = Path(output)
            else:
                slug = slugify(resolved.description)
                note_path = (
                    Path(output) / f"{date.today().isoformat()}-summary-{slug}.md"
                )
            saved = append_summary_to_note(
                text, resolved.description, note_path=note_path
            )
            console.print(f"\n[green]Summary saved to {saved}[/green]")

        if input_tokens or output_tokens:
            console.print(
                f"\n[dim]Tokens: {input_tokens} in, {output_tokens} out[/dim]"
            )

        if copy_to_clip and text:
            from nb.cli.utils import copy_to_clipboard

            if copy_to_clipboard(text):
                console.print("[dim]Copied summary to clipboard.[/dim]")

    except LLMConfigError as e:
        console.print(f"[red]Configuration error:[/red] {e}")
        console.print(
            "\n[dim]Hint: set ANTHROPIC_API_KEY in your environment or .nb/.env[/dim]"
        )
        sys.exit(1)
    except LLMError as e:
        console.print(f"[red]LLM error:[/red] {e}")
        sys.exit(1)
    except ValueError as e:
        console.print(f"[yellow]{e}[/yellow]")
        sys.exit(1)


def register_ai_commands(cli: click.Group) -> None:
    """Register AI commands with the main CLI."""
    cli.add_command(summarize_command)
