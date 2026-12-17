"""CLI package for nb."""

from __future__ import annotations

import sys
from typing import ClassVar

# Ensure stdout handles Unicode when piped (e.g., `nb show today | more`)
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import click

from nb import __version__

# Command name -> (module, register function). Modules are imported only when one of
# their commands is invoked, so `nb todo` doesn't pay for recorder, inbox or AI imports.
# tests/test_cli_lazy.py checks this table against what each register function adds.
LAZY_COMMANDS: dict[str, tuple[str, str]] = {
    **dict.fromkeys(
        (
            "delete",
            "history",
            "last",
            "list",
            "log",
            "mv",
            "new",
            "open",
            "today",
            "week",
            "where",
        ),
        ("nb.cli.notes", "register_note_commands"),
    ),
    **dict.fromkeys(
        ("grep", "index", "search"),
        ("nb.cli.search", "register_search_commands"),
    ),
    "summarize": ("nb.cli.ai", "register_ai_commands"),
    "mcp": ("nb.cli.mcp", "register_mcp_commands"),
    "clip": ("nb.cli.clip", "register_clip_commands"),
    "completion": ("nb.cli.completion", "register_completion_commands"),
    "config": ("nb.cli.config_cmd", "register_config_commands"),
    "inbox": ("nb.cli.inbox", "register_inbox_commands"),
    "notebooks": ("nb.cli.notebooks", "register_notebook_commands"),
    "phone": ("nb.cli.phone", "register_phone_commands"),
    **dict.fromkeys(
        ("init", "add", "remove"), ("nb.cli.project", "register_project_commands")
    ),
    "quickcapture": ("nb.quickcapture.cli", "register_quickcapture_commands"),
    "record": ("nb.cli.record", "register_record_commands"),
    "sync": ("nb.cli.sync", "register_sync_commands"),
    "tags": ("nb.cli.tags", "register_tags_commands"),
    "todo": ("nb.cli.todos", "register_todo_commands"),
    "transcribe": ("nb.cli.transcribe", "register_transcribe_commands"),
}


def _load_lazy(name: str) -> click.Command | None:
    """Import the module that owns command NAME and return the command."""
    import importlib

    target = LAZY_COMMANDS.get(name)
    if target is None:
        return None
    module_name, register_name = target
    holder = click.Group()
    getattr(importlib.import_module(module_name), register_name)(holder)
    return holder.commands.get(name)


def _complete_notebook(ctx, param, incomplete):
    from nb.cli.completion import complete_notebook

    return complete_notebook(ctx, param, incomplete)


class AliasedGroup(click.Group):
    """Click group that supports command aliases with proper flag passthrough."""

    ALIASES: ClassVar[dict[str, str]] = {
        "t": "today",
        "l": "last",
        "o": "open",
        "s": "search",
        "ls": "list",
        "nbs": "notebooks",
        "td": "todo",
        "rec": "record",
        "c": "clip",
    }

    # Special aliases that need argument injection
    SPECIAL_ALIASES: ClassVar[dict[str, tuple[str, list[str]]]] = {
        "ta": ("todo", ["add"]),  # ta -> todo add
        "tdd": ("todo", ["done"]),  # tdd -> todo done
        "now": ("todo", ["--today"]),  # now -> todo --today
        "show": ("open", ["-s"]),  # show REF -> open -s REF
        "edit": ("open", ["--no-prompt"]),  # edit REF -> open an existing note
        "y": ("open", ["yesterday"]),  # y -> yesterday's daily
    }

    def list_commands(self, ctx: click.Context) -> list[str]:
        return sorted(set(super().list_commands(ctx)) | set(LAZY_COMMANDS))

    def _get(self, ctx: click.Context, name: str) -> click.Command | None:
        rv = super().get_command(ctx, name)
        if rv is None:
            rv = _load_lazy(name)
            if rv is not None:
                self.add_command(rv, name)
        return rv

    def get_command(self, ctx: click.Context, cmd_name: str) -> click.Command | None:
        rv = self._get(ctx, cmd_name)
        if rv is not None:
            return rv

        # Check simple aliases
        if cmd_name in self.ALIASES:
            return self._get(ctx, self.ALIASES[cmd_name])

        # Check special aliases (they'll be handled in resolve_command)
        if cmd_name in self.SPECIAL_ALIASES:
            return self._get(ctx, self.SPECIAL_ALIASES[cmd_name][0])

        return None

    def resolve_command(
        self, ctx: click.Context, args: list[str]
    ) -> tuple[str | None, click.Command | None, list[str]]:
        # Handle special aliases that inject arguments
        if args:
            cmd_name = args[0]
            if cmd_name in self.SPECIAL_ALIASES:
                target_cmd, inject_args = self.SPECIAL_ALIASES[cmd_name]
                # Replace alias with target command and inject args
                args = [target_cmd] + inject_args + args[1:]

        return super().resolve_command(ctx, args)


_nb_art = f"""
[blue]
               █████
              ░░███
    ████████   ░███████
   ░░███░░███  ░███░░███
    ░███ ░███  ░███ ░███
    ░███ ░███  ░███ ░███
    ████ █████ ████████
   ░░░░ ░░░░░ ░░░░░░░░      v{__version__}
[/blue]
[bright_green]Copyright (c) 2025-2026, Tom Villani, Ph.D.[/bright_green]

[dim][cyan]nb[/cyan] was created because I prefer command line applications
over web apps. This tool allows you to collect todo
items from notes scattered across many notebooks or repos.

Long live the CLI![/dim]"""


def _print_about(ctx, param, value):
    if not value or ctx.resilient_parsing:
        return
    from rich.console import Console
    from rich.panel import Panel

    console = Console()
    console.print(
        Panel(
            _nb_art,
            title="About",
            title_align="left",
            expand=False,
            border_style="bold blue",
        )
    )
    ctx.exit()


@click.group(cls=AliasedGroup, invoke_without_command=True)
@click.version_option(version=__version__, prog_name="nb")
@click.option(
    "--about",
    "-A",
    is_flag=True,
    callback=_print_about,
    expose_value=False,
    is_eager=True,
)
@click.option(
    "-s", "--show", is_flag=True, help="Print note to console instead of opening editor"
)
@click.option(
    "--notebook",
    "-n",
    help="Notebook for default today action",
    shell_complete=_complete_notebook,
)
@click.pass_context
def cli(ctx: click.Context, show: bool, notebook: str | None) -> None:
    """A plaintext-first note-taking and todo management CLI.

    Run 'nb' without arguments to open today's daily note.
    Use -s to print the note to console instead.
    Use -n to specify a notebook for the default action.
    """
    from nb.cli.utils import ensure_setup

    ensure_setup()
    ctx.ensure_object(dict)
    ctx.obj["show"] = show
    if ctx.invoked_subcommand is None:
        # Default action: open today's note
        from nb.cli.notes import today

        ctx.invoke(today, notebook=notebook)


@cli.command("help")
@click.argument("topic", required=False)
def help_cmd(topic: str | None) -> None:
    """Read the manual in the terminal (TOPIC: one page, e.g. todos).

    
    Pages: getting-started, notebooks, dailies, todos, notes, search, meetings,
    capture, sync, agents, ai, configuration, migrating, commands.

    
    Examples:
      nb help                # the whole manual, with an outline to jump around
      nb help todos          # one page
      nb help todos | less   # piped: the markdown itself
    """
    from nb.cli import manual

    if topic is None:
        manual.show(manual.joined_manual(), "nb manual")
        return
    page, candidates = manual.find_page(topic)
    if page is None:
        from rich.console import Console

        names = ", ".join(p.name for p in (candidates or manual.load_pages()))
        what = "Several pages match" if candidates else "No page matches"
        Console().print(f"[yellow]{what} '{topic}':[/yellow] {names}")
        raise SystemExit(1)
    manual.show(manual.single_page(page), page.title)


def main() -> None:
    """Entry point for the CLI."""
    from nb.cli.completion import handle_powershell_completion

    if not handle_powershell_completion(cli):
        cli()


def main_todo() -> None:
    """Entry point for nbt (nb todo alias).

    Injects 'todo' as the first argument so all nb todo flags work.
    """
    sys.argv = [sys.argv[0], "todo"] + sys.argv[1:]
    main()


__all__ = ["cli", "main", "main_todo"]
