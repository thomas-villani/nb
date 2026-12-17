"""Config-related CLI commands."""

from __future__ import annotations

import click

from nb.cli.utils import console
from nb.config import get_config, init_config
from nb.utils.editor import open_in_editor


def register_config_commands(cli: click.Group) -> None:
    """Register all config-related commands with the CLI."""
    cli.add_command(config_cmd)


@click.group("config", invoke_without_command=True)
@click.pass_context
def config_cmd(ctx: click.Context) -> None:
    """Manage configuration settings.

    When called without a subcommand, opens the config file in the editor.

    \b
    Subcommands:
      get <key>           Get a configuration value
      set <key> <value>   Set a configuration value
      list                List all configurable settings
      api-keys            Show detected API keys (masked)

    \b
    Examples:
      nb config              # Open config file in editor
      nb config get editor   # Show current editor setting
      nb config set editor code  # Set editor to 'code'
      nb config list         # Show all configurable settings
      nb config api-keys     # Show which API keys are detected
    """
    if ctx.invoked_subcommand is None:
        # Default: open config file in editor
        config = get_config()

        # Ensure config exists
        if not config.config_path.exists():
            init_config(config.notes_root)

        console.print(f"[dim]Opening {config.config_path}...[/dim]")
        open_in_editor(config.config_path, editor=config.editor)


@config_cmd.command("get")
@click.argument("key")
def config_get(key: str) -> None:
    """Get a configuration value.

    \b
    Common keys:
      editor, date_format, time_format, week_start_day
      search.recency_decay_days
      todo.default_sort, todo.inbox_file
      clip.auto_tag_domain, clip.timeout

    \b
    Notebook-specific keys (notebook.<name>.<setting>):
      color, icon

    \b
    Run 'nb config list' for the full set of configurable settings.
    """
    from nb.config import get_config_value

    value = get_config_value(key)
    if value is None:
        console.print(f"[red]Unknown setting:[/red] {key}")
        console.print("[dim]Use 'nb config list' to see available settings.[/dim]")
        raise SystemExit(1)

    console.print(f"{key} = {value}")


@config_cmd.command("set")
@click.argument("key")
@click.argument("value")
def config_set(key: str, value: str) -> None:
    """Set a configuration value.

    \b
    Common keys:
      editor, date_format, time_format, week_start_day
      search.recency_decay_days
      todo.default_sort, todo.inbox_file
      clip.auto_tag_domain, clip.timeout

    \b
    Notebook-specific keys (notebook.<name>.<setting>):
      color, icon

    \b
    Examples:
      nb config set editor code
      nb config set notebook.work.color blue
      nb config set notebook.projects.icon wrench

    \b
    Run 'nb config list' for the full set of configurable settings.
    """
    from nb.config import set_config_value

    try:
        if set_config_value(key, value):
            console.print(f"[green]Set[/green] {key} = {value}")
        else:
            console.print(f"[red]Unknown setting:[/red] {key}")
            console.print("[dim]Use 'nb config list' to see available settings.[/dim]")
            raise SystemExit(1)
    except ValueError as e:
        console.print(f"[red]Error:[/red] {e}")
        raise SystemExit(1) from None


@config_cmd.command("list")
def config_list() -> None:
    """List all configurable settings."""
    from nb.config import list_config_settings

    settings = list_config_settings()

    console.print("\n[bold]Configurable Settings[/bold]\n")
    for key, (description, value) in settings.items():
        value_str = str(value) if value is not None else "[dim]<not set>[/dim]"
        console.print(f"  [cyan]{key}[/cyan]")
        console.print(f"    {description}")
        console.print(f"    Current: {value_str}")
        console.print()


@config_cmd.command("api-keys")
def config_api_keys() -> None:
    """Show detected API keys and their sources.

    API keys are loaded from environment variables (never from config.yaml).

    \b
    Priority order (first found wins):
      1. Shell environment variables
      2. Custom env_file (if configured)
      3. Default .nb/.env file

    \b
    Supported API keys:
      ANTHROPIC_API_KEY   - For AI summaries (meeting notes, nb summarize)
      DEEPGRAM_API_KEY    - For audio transcription
      RAINDROP_API_KEY    - For inbox/bookmark integration
    """
    import os

    config = get_config()

    # Define all API keys we care about
    api_keys = [
        ("ANTHROPIC_API_KEY", "LLM (Anthropic Claude)", "nb summarize, meeting notes"),
        ("DEEPGRAM_API_KEY", "Audio Transcription", "nb transcribe"),
        ("RAINDROP_API_KEY", "Inbox Integration", "nb inbox"),
        ("NB_CAPTURE_TOKEN", "Phone capture (set by nb phone deploy)", "nb phone"),
    ]

    console.print("\n[bold]API Keys[/bold]\n")

    # Show env file locations
    default_env = config.notes_root / ".nb" / ".env"
    console.print("[dim]Sources (priority order):[/dim]")
    console.print("  1. Shell environment variables")
    if config.env_file:
        exists = (
            "[green]exists[/green]"
            if config.env_file.exists()
            else "[red]not found[/red]"
        )
        console.print(f"  2. Custom env_file: {config.env_file} ({exists})")
        console.print(f"  3. Default: {default_env}", end="")
    else:
        console.print(f"  2. Default: {default_env}", end="")
    if default_env.exists():
        console.print(" [green](exists)[/green]")
    else:
        console.print(" [dim](not found)[/dim]")
    console.print()

    # Show each API key
    found_any = False
    for env_var, description, usage in api_keys:
        value = os.environ.get(env_var)
        if value:
            found_any = True
            masked = _mask_api_key(value)
            console.print(f"  [green]{env_var}[/green]")
            console.print(f"    {description}")
            console.print(f"    Value: {masked}")
            console.print(f"    Used by: {usage}")
        else:
            console.print(f"  [dim]{env_var}[/dim]")
            console.print(f"    {description}")
            console.print("    [dim]<not set>[/dim]")
        console.print()

    if not found_any:
        console.print("[yellow]No API keys detected.[/yellow]")
        console.print("\n[dim]To configure API keys, create a .env file at:[/dim]")
        console.print(f"  {default_env}")
        console.print("\n[dim]Example .env file:[/dim]")
        console.print("  ANTHROPIC_API_KEY=sk-ant-...")
        console.print("  DEEPGRAM_API_KEY=...")


def _mask_api_key(key: str) -> str:
    """Mask an API key for display, showing only first 4 and last 4 chars.

    For very long keys, limits the masked portion to keep display reasonable.
    """
    if len(key) <= 12:
        return "*" * len(key)
    # Limit masked portion to 32 chars for readability
    masked_len = min(len(key) - 8, 32)
    return f"{key[:4]}{'*' * masked_len}{key[-4:]}"


@config_cmd.command("edit")
def config_edit() -> None:
    """Open the config file in your editor.

    Same as running 'nb config' without a subcommand.
    """
    config = get_config()

    # Ensure config exists
    if not config.config_path.exists():
        init_config(config.notes_root)

    console.print(f"[dim]Opening {config.config_path}...[/dim]")
    open_in_editor(config.config_path, editor=config.editor)
