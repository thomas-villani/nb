"""`nb sync`: notes on several devices through a git repository (see nb/core/sync.py)."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

import click
from rich.console import Console
from rich.markup import escape

import nb.config as _config

console = Console()

MAX_LISTED = 15


def register_sync_commands(cli: click.Group) -> None:
    cli.add_command(sync_group)


def _size(n: int) -> str:
    if n >= 1_000_000_000:
        return f"{n / 1e9:.1f} GB"
    if n >= 1_000_000:
        return f"{n / 1e6:.1f} MB"
    return f"{max(n, 1) / 1e3:.0f} KB" if n >= 1000 else f"{n} B"


def _count(n: int) -> str:
    return f"{n} file{'' if n == 1 else 's'}"


def _list_paths(paths: list[str], mark: str = " ") -> None:
    for path in paths[:MAX_LISTED]:
        console.print(f"  {mark} {escape(path)}", highlight=False)
    if len(paths) > MAX_LISTED:
        console.print(f"    [dim]... and {len(paths) - MAX_LISTED} more[/dim]")


def _by_type(files: dict[str, int], limit: int = 8) -> str:
    """`.md 30.9 MB (726), .txt ...`, largest first."""
    sizes: dict[str, int] = defaultdict(int)
    counts: dict[str, int] = defaultdict(int)
    for path, size in files.items():
        name = path.rpartition("/")[2]
        kind = Path(name).suffix.lower() or name
        sizes[kind] += size
        counts[kind] += 1
    kinds = sorted(sizes, key=lambda k: -sizes[k])
    parts = [f"{k} {_size(sizes[k])} ({counts[k]})" for k in kinds[:limit]]
    if len(kinds) > limit:
        parts.append(f"{len(kinds) - limit} more types")
    return escape(", ".join(parts))


def _print_preview(plan) -> None:
    sel = plan.selection
    total = sum(sel.files.values())
    console.print(f"[bold]Synced:[/bold] {_count(len(sel.files))}, {_size(total)}")
    if sel.files:
        console.print(f"  [dim]{_by_type(sel.files)}[/dim]", highlight=False)

    if not (plan.added or plan.changed or plan.deleted):
        console.print("\nNo changes here since the last sync.")
    else:
        console.print("\n[bold]Would commit:[/bold]")
        _list_paths(plan.added, "[green]+[/green]")
        _list_paths(plan.changed, "[yellow]~[/yellow]")
        _list_paths(plan.deleted, "[red]-[/red]")

    if sel.skipped:
        size = _size(sum(sel.skipped.values()))
        console.print(
            f"\n[bold]Left out (not notes or source):[/bold] "
            f"{_count(len(sel.skipped))}, {size}"
        )
        console.print(f"  [dim]{_by_type(sel.skipped)}[/dim]", highlight=False)
    if sel.too_big:
        console.print("\n[bold]Left out (too big):[/bold]")
        _list_paths([f"{p}  {_size(n)}" for p, n in sel.too_big.items()])
    if sel.repos:
        console.print("\n[bold]Left out (git repositories of their own):[/bold]")
        _list_paths(sel.repos)
    if sel.blocked:
        console.print("\n[bold]Never synced (credentials):[/bold]")
        _list_paths(sel.blocked)
    if sel.skipped or sel.too_big:
        console.print(
            "\n[dim]To include a file anyway, list it in its notebook's .nb.toml:\n  "
            'sync = \\["My Library.bib"][/dim]'
        )
    if plan.secrets:
        console.print("\n[red]These seem to contain API keys or passwords:[/red]")
        _list_paths(plan.secrets)


def _refresh_index() -> None:
    from nb.index.scanner import index_all_notes, remove_deleted_notes

    index_all_notes()
    remove_deleted_notes()


def _run(allow_secrets: bool) -> None:
    from nb.core import sync as core

    root = _config.get_config().notes_root
    try:
        with console.status("Syncing...") as status:
            result = core.sync(
                root, allow_secrets, on_step=lambda s: status.update(f"{s}...")
            )
            if result.received:
                status.update("Updating the index...")
                _refresh_index()
    except core.SecretsFound as e:
        console.print(f"[red]Nothing synced.[/red] {e}:")
        _list_paths(e.paths)
        console.print(
            "Take the key out, or if it's a false alarm: nb sync --allow-secrets"
        )
        raise SystemExit(1) from None
    except core.SyncConflict as e:
        console.print(
            f"[yellow]Not merged.[/yellow] {e} (your files are unchanged here):"
        )
        _list_paths(e.paths)
        console.print(
            "To merge them by hand:\n"
            f"  1. cd {escape(str(root))}\n"
            f"  2. git merge {' '.join(e.merge_args)}\n"
            "  3. edit the files: keep what you want between the <<<<<<< and >>>>>>> lines\n"
            "  4. git add -u && git commit --no-edit\n"
            "  5. nb sync",
            highlight=False,
            soft_wrap=True,
        )
        raise SystemExit(1) from None
    except core.Offline as e:
        console.print(
            "[yellow]Couldn't reach the repository.[/yellow] Your changes are committed "
            "here; the next sync sends them."
        )
        console.print(f"[dim]{escape(str(e))}[/dim]")
        raise SystemExit(1) from None
    except core.SyncError as e:
        console.print(f"[red]Sync stopped.[/red] {escape(str(e))}")
        raise SystemExit(1) from None

    if not (result.committed or result.received or result.pushed):
        console.print("Already up to date.")
        return
    parts = []
    if result.pushed:
        parts.append(
            f"sent {_count(len(result.committed))}"
            if result.committed
            else "sent earlier changes"
        )
    if result.received:
        parts.append(f"received {_count(len(result.received))}")
    console.print(f"[green]Synced:[/green] {', '.join(parts) or 'done'}")
    if result.received:
        _list_paths(result.received, "[cyan]<[/cyan]")
    if result.merged:
        console.print(
            "[yellow]Changed on both devices and merged[/yellow] "
            "(a quick look for doubled lines is worthwhile):"
        )
        _list_paths(result.merged)
    if result.registered:
        names = ", ".join(result.registered)
        console.print(f"New notebooks on this device: [cyan]{escape(names)}[/cyan]")


@click.group("sync", invoke_without_command=True)
@click.option(
    "--dry-run", is_flag=True, help="Show what would be synced and what is left out"
)
@click.option(
    "--allow-secrets",
    is_flag=True,
    help="Sync even if a file seems to contain an API key (after checking it)",
)
@click.pass_context
def sync_group(ctx: click.Context, dry_run: bool, allow_secrets: bool) -> None:
    """Sync your notes with your other devices, through a git repository.

    Commits what changed under the notes root, merges what the other devices sent, and
    pushes. Set each device up once with `nb sync init URL`; use a private repository.

    Notes, text and source files are synced. Data, media, built files, dependency folders,
    .env files and recordings are not (--dry-run lists them). Include others with a `sync`
    list in a notebook's .nb.toml.

    \b
    Examples:
      nb sync init https://github.com/you/notes.git
      nb sync --dry-run
      nb sync
    """
    if ctx.invoked_subcommand is not None:
        return
    if not dry_run:
        _run(allow_secrets)
        return
    from nb.core import sync as core

    try:
        plan = core.preview(_config.get_config().notes_root)
    except core.SyncError as e:
        console.print(f"[red]{escape(str(e))}[/red]")
        raise SystemExit(1) from None
    _print_preview(plan)


@sync_group.command("init")
@click.argument("url")
@click.option("--yes", "-y", is_flag=True, help="Run the first sync without asking")
def sync_init(url: str, yes: bool) -> None:
    """Set this device up to sync with the git repository at URL.

    Run it on every device with the same URL. The first one fills the empty repository;
    the others receive its notes and add their own. It shows what would be sent and asks
    before anything leaves this device.
    """
    from nb.core import sync as core

    root = _config.get_config().notes_root
    try:
        core.init_repo(root, url)
        plan = core.preview(root)
    except core.SyncError as e:
        console.print(f"[red]Not set up.[/red] {escape(str(e))}")
        raise SystemExit(1) from None
    console.print(
        f"[green]Set up[/green] {escape(str(root))} to sync with {escape(url)}\n"
    )
    _print_preview(plan)
    console.print("\n[yellow]Make sure the repository is private.[/yellow]")
    if not yes and not click.confirm("Run the first sync now?", default=False):
        console.print("Nothing sent. When you're ready: nb sync")
        return
    _run(allow_secrets=False)
