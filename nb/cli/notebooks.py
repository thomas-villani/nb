"""Notebook-related CLI commands."""

from __future__ import annotations

from pathlib import Path

import click
from rich.table import Table

from nb.cli.utils import console
from nb.config import get_config
from nb.core.notebooks import get_notebook_notes


def register_notebook_commands(cli: click.Group) -> None:
    """Register all notebook-related commands with the CLI."""
    cli.add_command(notebooks_cmd)


@click.group("notebooks", invoke_without_command=True)
@click.option("--verbose", "-v", is_flag=True, help="Show note counts")
@click.pass_context
def notebooks_cmd(ctx: click.Context, verbose: bool) -> None:
    """Manage notebooks.

    Run without a subcommand to list all notebooks.
    """
    if ctx.invoked_subcommand is None:
        _list_notebooks(verbose)


def _display_path(path: Path) -> str:
    try:
        return "~/" + path.relative_to(Path.home()).as_posix()
    except ValueError:
        return path.as_posix()


def _list_notebooks(verbose: bool = False) -> None:
    """List registered notebooks with their directory and reference members."""
    from nb.core.context import context_from_path
    from nb.core.manifest import load_manifest

    config = get_config()
    if not config.notebooks:
        console.print(
            "[dim]No notebooks yet. Run 'nb init' in a project directory.[/dim]"
        )
        return

    here = context_from_path(Path.cwd(), config)
    default = config.effective_default_notebook()

    table = Table(show_header=True, box=None, pad_edge=False)
    table.add_column("")
    table.add_column("Notebook")
    table.add_column("Path")
    table.add_column("Members", justify="right")
    if verbose:
        table.add_column("Notes", justify="right")
    table.add_column("")

    for nb in config.notebooks:
        root = config.notebook_root(nb)
        manifest = load_manifest(root)
        members = len(manifest.members) if manifest else 0
        marker = "[green]*[/green]" if here and here.notebook == nb.name else ""
        tags = []
        if nb.name == default:
            tags.append("default")
        if not root.exists():
            tags.append("[red]missing[/red]")
        row = [
            marker,
            nb.name,
            _display_path(root),
            str(members) if members else "[dim]-[/dim]",
        ]
        if verbose:
            row.append(str(len(get_notebook_notes(nb.name))) if root.exists() else "-")
        row.append(f"[dim]{', '.join(tags)}[/dim]")
        table.add_row(*row)

    console.print(table)
    if here:
        console.print(f"[dim]* current directory: {here.label}[/dim]")


@notebooks_cmd.command("list")
@click.option("--verbose", "-v", is_flag=True, help="Show details")
def notebooks_list(verbose: bool) -> None:
    """List all notebooks."""
    _list_notebooks(verbose)


@notebooks_cmd.command("remove")
@click.argument("name")
@click.option("--force", "-f", is_flag=True, help="Skip confirmation")
def notebooks_remove(name: str, force: bool) -> None:
    """Remove a notebook from configuration.

    Note: This only removes the notebook from nb's configuration.
    The actual files are NOT deleted.
    """
    from nb.config import remove_notebook

    config = get_config()
    nb = config.get_notebook(name)

    if nb is None:
        console.print(f"[red]Notebook not found:[/red] {name}")
        raise SystemExit(1)

    if not force:
        if nb.is_external:
            console.print(f"Remove external notebook '{name}' from configuration?")
            console.print(f"[dim]Path: {nb.path}[/dim]")
        else:
            console.print(f"Remove notebook '{name}' from configuration?")
            console.print("[dim]Files will NOT be deleted.[/dim]")

        if not click.confirm("Continue?"):
            console.print("[dim]Cancelled.[/dim]")
            return

    if remove_notebook(name):
        console.print(f"[green]Removed notebook:[/green] {name}")
    else:
        console.print(f"[red]Failed to remove notebook:[/red] {name}")
