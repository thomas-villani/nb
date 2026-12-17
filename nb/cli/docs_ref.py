"""Render the command reference (`nb/docs/commands.md`) from the Click help.

The reference is generated so it can't drift from the code; `tests/test_docs.py` fails
when the committed file is out of date. Regenerate with:

    .venv/Scripts/python.exe -m nb.cli.docs_ref
"""

from __future__ import annotations

from pathlib import Path

import click

WIDTH = 88
REFERENCE = Path(__file__).resolve().parent.parent / "docs" / "commands.md"

_INTRO = """\
# Command reference

Every command and option, as `nb <command> --help` prints it. This page is generated
from the code (`python -m nb.cli.docs_ref`); the other pages explain how the pieces fit.

"""


def _walk(
    cmd: click.Command, ctx: click.Context, path: list[str]
) -> list[tuple[list[str], click.Command, click.Context]]:
    """Every (path, command, context) under CMD, depth first, sorted by name."""
    found = [(path, cmd, ctx)]
    if isinstance(cmd, click.Group):
        for name in sorted(cmd.list_commands(ctx)):
            sub = cmd.get_command(ctx, name)
            if sub is None or sub.hidden:
                continue
            sub_ctx = click.Context(
                sub,
                info_name=name,
                parent=ctx,
                terminal_width=WIDTH,
                max_content_width=WIDTH,
            )
            found += _walk(sub, sub_ctx, [*path, name])
    return found


def render_reference() -> str:
    """The command reference as markdown."""
    from nb.cli import cli

    root = click.Context(
        cli, info_name="nb", terminal_width=WIDTH, max_content_width=WIDTH
    )
    entries = _walk(cli, root, ["nb"])

    out = [_INTRO]
    out.append("Commands:\n")
    for path, _cmd, _ctx in entries[1:]:
        title = " ".join(path)
        anchor = "-".join(path)
        out.append(f"- [`{title}`](#{anchor})")
    out.append("")
    for path, cmd, ctx in entries:
        out.append(f"## {' '.join(path)}\n")
        out.append("```text")
        out.append(cmd.get_help(ctx).rstrip())
        out.append("```\n")
    return "\n".join(out)


def main() -> None:
    REFERENCE.write_text(render_reference(), encoding="utf-8", newline="\n")
    print(f"Wrote {REFERENCE}")


if __name__ == "__main__":
    main()
