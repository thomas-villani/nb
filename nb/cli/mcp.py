"""CLI commands for the MCP memory server (`nb mcp ...`; the server itself is `nb-mcp`).

Exposes an nb notes store as portable, cross-tool memory over the Model Context
Protocol. See etc/mcp-memory-spec.md.
"""

from __future__ import annotations

import json
import time

import click
from rich.console import Console

from nb.config import get_config

console = Console()


def register_mcp_commands(cli: click.Group) -> None:
    """Register the `mcp` inspection group."""

    # ----------------------------------------------------------------- mcp grp #
    @cli.group()
    def mcp() -> None:
        """Inspect and configure the MCP memory server.

        MCP clients run the server itself as `nb-mcp`. These subcommands are for
        the human: review the write log and emit client config.
        """
        pass

    @mcp.command("log")
    @click.option("-n", "--lines", default=20, help="Number of recent lines to show.")
    @click.option(
        "-f", "--follow", is_flag=True, help="Follow the log (Ctrl-C to stop)."
    )
    def mcp_log(lines: int, follow: bool) -> None:
        """Show the MCP write audit log (.nb/mcp.log)."""
        from nb.mcp import audit

        config = get_config()
        log_path = audit.get_log_path(config.notes_root)

        for line in audit.read_log(config.notes_root, limit=lines):
            console.print(line)

        if not follow:
            if not log_path.exists():
                console.print("[dim]No MCP writes logged yet.[/dim]")
            return

        # Follow mode: poll for appended lines.
        console.print("[dim]Following… press Ctrl-C to stop.[/dim]")
        try:
            last_size = log_path.stat().st_size if log_path.exists() else 0
            while True:
                time.sleep(0.5)
                if not log_path.exists():
                    continue
                size = log_path.stat().st_size
                if size > last_size:
                    with log_path.open("r", encoding="utf-8") as f:
                        f.seek(last_size)
                        for line in f.read().splitlines():
                            console.print(line)
                    last_size = size
        except KeyboardInterrupt:
            pass

    @mcp.command("print-config")
    @click.option(
        "--name", "server_name", default="nb-memory", help="MCP server entry name."
    )
    @click.option(
        "--memory-notebook",
        "memory_notebook",
        default=None,
        help="Memory notebook to bake into the config (default: resolved config).",
    )
    @click.option(
        "--client",
        "client",
        default=None,
        help="Client label recorded in memory provenance (e.g. claude-desktop).",
    )
    def mcp_print_config(
        server_name: str, memory_notebook: str | None, client: str | None
    ) -> None:
        """Emit a ready-to-paste MCP client config block."""
        from nb.mcp.server import resolve_memory_notebook

        config = get_config()
        nb_name = resolve_memory_notebook(config, memory_notebook)

        env: dict[str, str] = {"NB_MCP_MEMORY_NOTEBOOK": nb_name}
        if client:
            env["NB_MCP_CLIENT"] = client

        block = {
            "mcpServers": {
                server_name: {
                    "command": "nb-mcp",
                    "args": ["--profile", "memory"],
                    "env": env,
                }
            }
        }
        # Plain echo (not Rich) so the JSON is copy-paste clean.
        click.echo(json.dumps(block, indent=2))
