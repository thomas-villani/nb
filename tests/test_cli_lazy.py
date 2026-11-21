"""Guards for lazy CLI loading (startup time).

`nb/cli/__init__.py` maps command names to the module that registers them, so a command
only imports its own module. These tests keep that table honest and stop heavy imports
from creeping back onto the startup path.
"""

from __future__ import annotations

import importlib
import json
import subprocess
import sys
from collections import defaultdict

import click

from nb.cli import LAZY_COMMANDS, cli

# Modules that must never load just to start `nb` or run `nb todo`.
HEAVY_MODULES = [
    "httpx",
    "all2md",
    "rich.markdown",
    "markdown_it",
    "numpy",
    "sounddevice",
    "deepgram",
    "fastmcp",
    "nb.recorder",
    "nb.core.inbox",
    "nb.core.ai",
]


def test_lazy_table_matches_register_functions():
    """Every register function adds exactly the commands the table assigns to it."""
    expected: dict[tuple[str, str], set[str]] = defaultdict(set)
    for name, target in LAZY_COMMANDS.items():
        expected[target].add(name)

    for (module_name, register_name), names in expected.items():
        group = click.Group()
        getattr(importlib.import_module(module_name), register_name)(group)
        assert set(group.commands) == names, f"{module_name}.{register_name}"


def test_every_command_resolves():
    ctx = click.Context(cli)
    for name in LAZY_COMMANDS:
        assert cli.get_command(ctx, name) is not None, name


def _loaded_after(code: str) -> list[str]:
    probe = (
        f"import sys\n{code}\n"
        f"import json; print(json.dumps([m for m in {HEAVY_MODULES!r} if m in sys.modules]))"
    )
    out = subprocess.run(
        [sys.executable, "-c", probe], capture_output=True, text=True, check=True
    )
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_importing_cli_stays_light():
    assert _loaded_after("import nb.cli") == []


def test_todo_command_stays_light():
    code = "import click\nfrom nb.cli import cli\ncli.get_command(click.Context(cli), 'todo')"
    assert _loaded_after(code) == []
