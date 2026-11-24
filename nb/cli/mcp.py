"""`nb mcp`: run the MCP server (as `nb-mcp` does), read its write log, print client config.

The tools are in nb/mcp (tools.py, registered per profile in register.py).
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
    @cli.group(invoke_without_command=True)
    @click.option(
        "--profile",
        type=click.Choice(["full", "memory"]),
        default=None,
        help="full (default): every tool; memory: read tools plus remember.",
    )
    @click.pass_context
    def mcp(ctx: click.Context, profile: str | None) -> None:
        """The MCP server: your notes, todos and meetings for Claude Code, Claude
                Desktop and other MCP clients.

                With no subcommand, serves over stdio (what an MCP client runs;
        b-mcp is the
                same). Tools act on the notebook of the directory the server starts in, like
                the CLI, unless the agent names one.

                \b
                Setup:
                  claude mcp add nb -- nb-mcp          # Claude Code (user scope: add -s user)
                  nb mcp print-config                  # JSON for Claude Desktop and others
                  nb mcp log                           # what agents wrote
        """
        if ctx.invoked_subcommand is None:
            from nb.mcp.server import run_server

            run_server(profile=profile)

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
    @click.option("--name", "server_name", default="nb", help="MCP server entry name.")
    @click.option(
        "--profile",
        type=click.Choice(["full", "memory"]),
        default=None,
        help="Bake a profile into the config (default: the configured one).",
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
        server_name: str,
        profile: str | None,
        memory_notebook: str | None,
        client: str | None,
    ) -> None:
        """Emit a ready-to-paste MCP client config block."""
        from nb.mcp.server import resolve_memory_notebook

        config = get_config()
        nb_name = resolve_memory_notebook(config, memory_notebook)

        env: dict[str, str] = {"NB_MCP_MEMORY_NOTEBOOK": nb_name}
        if client:
            env["NB_MCP_CLIENT"] = client

        import shutil
        import sys
        from pathlib import Path

        # The full path, so the client finds this install whatever its PATH is.
        exe = shutil.which("nb-mcp") or str(
            Path(sys.executable).with_name(
                "nb-mcp.exe" if sys.platform == "win32" else "nb-mcp"
            )
        )
        server: dict[str, object] = {"command": exe, "args": []}
        if profile:
            server["args"] = ["--profile", profile]
        server["env"] = env
        block = {"mcpServers": {server_name: server}}
        # Plain echo (not Rich) so the JSON is copy-paste clean.
        click.echo(json.dumps(block, indent=2))
