"""`nb phone`: capture from your phone through a Cloudflare Worker (see nb/phone)."""

from __future__ import annotations

import click
from rich.console import Console
from rich.markup import escape

console = Console()


def register_phone_commands(cli: click.Group) -> None:
    cli.add_command(phone)


def print_pull_result(result, verbose: bool = True) -> None:
    """Shared by `nb phone pull` and `nb inbox pull`."""
    if result is None:
        return
    if verbose:
        for item, what in result.written:
            first = item.text.strip().splitlines()[0] if item.text.strip() else ""
            console.print(
                f"  [green]+[/green] {escape(first[:70])}  [dim]{escape(what)}[/dim]"
            )
        for item, err in result.failed:
            console.print(
                f"  [red]![/red] {escape(item.text[:70])}  [red]{escape(err)}[/red]"
            )
    if result.error:
        console.print(f"[yellow]Phone:[/yellow] {escape(result.error)}")
    elif not result.written and not result.failed and verbose:
        console.print("[dim]Nothing new from your phone.[/dim]")


def _require_settings() -> tuple[str, str]:
    from nb.config import get_config
    from nb.phone.client import settings

    get_config()  # loads .nb/.env
    found = settings()
    if found is None:
        console.print(
            "[yellow]Phone capture isn't set up.[/yellow] Run [bold]nb phone deploy[/bold]."
        )
        raise SystemExit(1)
    return found


def _show_link(url: str, token: str) -> None:
    from nb.phone.client import setup_link

    link = setup_link(url, token)
    console.print("\nOpen this link on your phone once; it stores the token there:")
    console.print(f"  [bold]{escape(link)}[/bold]")
    try:
        import segno  # optional (the `phone` extra)

        console.print()
        segno.make(link, error="m").terminal(compact=True)
    except ImportError:
        console.print("[dim]For a QR code to scan instead: uv sync --extra phone[/dim]")
    try:
        import pyperclip

        pyperclip.copy(link)
        console.print("[dim]Copied to the clipboard.[/dim]")
    except Exception:
        pass
    console.print(
        '[dim]Then use your browser\'s "Add to Home screen" / "Install app": on Android '
        "it also appears in the share sheet.[/dim]"
    )
    console.print("[yellow]The link holds the token: don't post it anywhere.[/yellow]")


@click.group()
def phone() -> None:
    """Capture todos, notes and links from your phone.

    A small Cloudflare Worker (free tier, a *.workers.dev address) holds what you send
    from a web form on the phone, and nb pulls it in: at the start of `nb todo` and
    `nb today` (at most every 10 minutes), in `nb inbox pull`, from the tray app, or
    with `nb phone pull`.

    \b
    What an item becomes:
      buy pruning shears          todo in the general list
      @work/clients call Bob      todo in work/clients (notebook prefix/fuzzy match)
      n: idea about irrigation    a line in the default notebook's daily
      https://example.com/post    clipped, like a Raindrop item

    \b
    Setup:
      npx wrangler login          once; needs Node.js
      nb phone deploy             create the database, deploy, save URL + token
      nb phone link               the link (and QR code) to open on the phone
    """


@phone.command("deploy")
@click.option(
    "--new-token", is_flag=True, help="Replace the token (phones need the new link)."
)
def deploy_cmd(new_token: bool) -> None:
    """Deploy (or update) the capture Worker on your Cloudflare account."""
    from nb.config import get_config
    from nb.phone.client import env_file
    from nb.phone.deploy import DeployError, deploy

    config = get_config()
    workdir = config.notes_root / ".nb" / "phone"
    try:
        url, token = deploy(
            workdir, new_token=new_token, say=lambda m: console.print(f"[dim]{m}[/dim]")
        )
    except DeployError as e:
        console.print(f"[red]{escape(str(e))}[/red]")
        raise SystemExit(1) from None
    console.print(f"\n[green]Deployed:[/green] {url}")
    console.print(f"[dim]URL and token saved to {env_file()}[/dim]")
    _show_link(url, token)


@phone.command("link")
def link_cmd() -> None:
    """Show the setup link (and QR code) for a phone."""
    url, token = _require_settings()
    _show_link(url, token)


@phone.command("pull")
def pull_cmd() -> None:
    """Pull what you sent from your phone now (links are clipped)."""
    from nb.phone.pull import pull_phone_items

    _require_settings()
    with console.status("Pulling from your phone..."):
        result = pull_phone_items()
    print_pull_result(result)


@phone.command("status")
def status_cmd() -> None:
    """Show the Worker's address, the last pull and what's waiting."""
    from datetime import datetime

    from nb.phone.client import PhoneClient, PhoneError
    from nb.phone.pull import last_pull

    url, token = _require_settings()
    console.print(f"Worker: {url}")
    last = last_pull()
    when = datetime.fromtimestamp(last).strftime("%Y-%m-%d %H:%M") if last else "never"
    console.print(f"Last pull: {when}")
    try:
        pending = PhoneClient(url, token, timeout=5).pending()
    except PhoneError as e:
        console.print(f"[red]{escape(str(e))}[/red]")
        raise SystemExit(1) from None
    console.print(f"Waiting: {len(pending)}")
    for item in pending[:10]:
        console.print(f"  [dim]-[/dim] {escape(item.text.splitlines()[0][:70])}")
