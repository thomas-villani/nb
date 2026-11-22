"""Notebook membership commands: `nb init`, `nb add`, `nb remove`."""

from __future__ import annotations

import re
from pathlib import Path

import click

from nb import config as _config
from nb.cli.completion import complete_notebook
from nb.cli.utils import console, resolve_cli_context


def register_project_commands(cli: click.Group) -> None:
    cli.add_command(init_cmd)
    cli.add_command(add_cmd)
    cli.add_command(remove_cmd)


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9._-]+", "-", name.lower()).strip("-") or "notebook"


def _display(path: Path) -> str:
    try:
        return "~/" + path.relative_to(Path.home()).as_posix()
    except ValueError:
        return path.as_posix()


def _index_notebook(name: str) -> int:
    from nb.index.scanner import index_all_notes

    return index_all_notes(notebook=name)


@click.command("init")
@click.argument("name", required=False)
def init_cmd(name: str | None) -> None:
    """Make the current directory a notebook.

    Writes a .nb.toml manifest here and registers the notebook. NAME defaults to the
    directory name. Its markdown files are indexed, skipping hidden, build and
    .gitignore'd paths, so running this inside a code repository is fine.

    \b
    Examples:
      cd ~/repos/vizier && nb init
      nb init python-projects
    """
    from nb.config import add_notebook
    from nb.core.manifest import (
        Manifest,
        find_manifest_root,
        load_manifest,
        save_manifest,
    )

    config = _config.get_config()
    cwd = Path.cwd().resolve()

    if cwd == config.notes_root.resolve():
        console.print(
            "[red]notes_root is home base, not a notebook.[/red] "
            "Run 'nb init' in a notebook directory."
        )
        raise SystemExit(1)

    owner = config.notebook_for_path(cwd)  # registered notebook containing cwd
    registered_here = owner is not None and owner[1] == Path()
    manifest_root = find_manifest_root(cwd)

    if registered_here:
        assert owner is not None
        if manifest_root == cwd:
            console.print(
                f"Already a notebook: [cyan]{owner[0].name}[/cyan] ({_display(cwd)})"
            )
        else:
            # A registered notebook without a manifest yet (e.g. notes_root/projects)
            save_manifest(cwd, Manifest(name=owner[0].name))
            console.print(
                f"[green]Initialized[/green] notebook [cyan]{owner[0].name}[/cyan]"
            )
        return

    if manifest_root == cwd:
        # A manifest that isn't registered (e.g. after a config reset): register it
        manifest = load_manifest(cwd)
        name = name or (manifest.name if manifest else None)

    elif manifest_root is not None or owner is not None:
        inside = owner[0].name if owner else _display(manifest_root or cwd)
        console.print(
            f"[red]Already inside notebook '{inside}'.[/red] Nested notebooks aren't "
            "supported; use a section (a subfolder) instead."
        )
        raise SystemExit(1)

    nb_name = name or _slug(cwd.name)
    existing = config.get_notebook(nb_name)
    if existing is not None:
        console.print(
            f"[red]A notebook named '{nb_name}' already exists[/red] at "
            f"{_display(config.notebook_root(existing))}. Pass a different name: "
            f"nb init <name>"
        )
        raise SystemExit(1)

    internal = cwd == (config.notes_root / nb_name).resolve()
    add_notebook(nb_name, path=None if internal else cwd)
    manifest = load_manifest(cwd) or Manifest(name=nb_name)
    manifest.name = nb_name
    save_manifest(cwd, manifest)
    count = _index_notebook(nb_name)
    console.print(
        f"[green]Created notebook[/green] [cyan]{nb_name}[/cyan] ({_display(cwd)})"
    )
    console.print(
        f"[dim]Indexed {count} note(s). Add outside files with: nb add <path>[/dim]"
    )


@click.command("add")
@click.argument("paths", nargs=-1, required=True)
@click.option(
    "--notebook",
    "-n",
    help="Target notebook[/section] (default: the current directory's notebook)",
    shell_complete=complete_notebook,
)
@click.option("--section", "-s", help="Section to file it under")
@click.option(
    "--copy",
    "-c",
    is_flag=True,
    help="Copy into the notebook instead of referencing it",
)
@click.option("--alias", "-a", help="Short name for the member (single path only)")
@click.option(
    "--no-recursive", is_flag=True, help="For directories, don't include subdirectories"
)
@click.option(
    "--no-sync", is_flag=True, help="Don't write todo completions back to the source"
)
def add_cmd(
    paths: tuple[str, ...],
    notebook: str | None,
    section: str | None,
    copy: bool,
    alias: str | None,
    no_recursive: bool,
    no_sync: bool,
) -> None:
    """Add files or directories to a notebook.

    By default the file stays where it is and is recorded in the notebook's .nb.toml
    (a reference); --copy puts a copy in the notebook directory instead. Non-markdown
    files (PDF, DOCX, PPTX, HTML, ...) are converted to text for search; the original
    is never modified. Directories contribute their markdown files.

    \b
    Examples:
      nb add ~/repos/vizier/TODO.md -s vizier
      nb add ~/papers/attention.pdf -n research
      nb add ~/Downloads/spec.docx --copy
      nb add ~/repos/vizier/docs -n python-projects/vizier

    To append text to a note, use: nb log --plain "text"
    """
    from nb.core.links import add_linked_note, copy_into_notebook, is_indexable_file
    from nb.index.scanner import index_note, index_single_linked_note

    if alias and len(paths) > 1:
        console.print("[red]--alias only works with a single path.[/red]")
        raise SystemExit(1)

    ctx = resolve_cli_context(notebook)
    target_section = section or ctx.section
    config = _config.get_config()
    nb = config.get_notebook(ctx.notebook)
    if nb is None:
        console.print(f"[red]Notebook not found: {ctx.notebook}[/red]")
        raise SystemExit(1)
    root = config.notebook_root(nb).resolve()
    where = f"{ctx.notebook}/{target_section}" if target_section else ctx.notebook

    failed = False
    for raw in paths:
        path = Path(raw).expanduser()
        if not path.exists():
            hint = ""
            if " " in raw or not Path(raw).suffix:
                hint = (
                    '\n[dim]To append text to a note, use: nb log --plain "text"[/dim]'
                )
            console.print(f"[red]No such file or directory: {raw}[/red]{hint}")
            failed = True
            continue
        path = path.resolve()

        if path.is_file() and not is_indexable_file(path):
            console.print(
                f"[red]Can't index {path.suffix or 'this'} files: {raw}[/red]"
            )
            failed = True
            continue

        inside = path == root or root in path.parents
        if inside and (path.is_dir() or path.suffix.lower() == ".md"):
            console.print(f"[dim]Already part of {ctx.notebook}: {raw}[/dim]")
            continue

        if copy:
            try:
                dest = copy_into_notebook(path, ctx.notebook, target_section)
            except (FileNotFoundError, FileExistsError, ValueError) as e:
                console.print(f"[red]{e}[/red]")
                failed = True
                continue
            if dest.is_file() and dest.suffix.lower() == ".md":
                index_note(dest)
            else:
                _index_notebook(ctx.notebook)
            console.print(f"[green]Copied[/green] {path.name} -> {_display(dest)}")
            continue

        try:
            linked = add_linked_note(
                path,
                notebook=ctx.notebook,
                alias=alias,
                section=target_section,
                recursive=not no_recursive,
                sync=not no_sync,
            )
        except (FileNotFoundError, ValueError) as e:
            console.print(f"[red]{e}[/red]")
            failed = True
            continue
        count = index_single_linked_note(linked.alias, notebook=ctx.notebook)
        detail = f"{count} file(s)" if path.is_dir() else "indexed"
        console.print(
            f"[green]Added[/green] {_display(path)} to [cyan]{where}[/cyan] "
            f"[dim]as '{linked.alias}' ({detail})[/dim]"
        )

    if failed:
        raise SystemExit(1)


@click.command("remove")
@click.argument("ref")
@click.option(
    "--notebook",
    "-n",
    help="Notebook to remove it from (default: any notebook that has it)",
    shell_complete=complete_notebook,
)
def remove_cmd(ref: str, notebook: str | None) -> None:
    """Remove a member added with `nb add` (by name or path).

    Only the notebook's reference is removed; the file itself is never deleted.
    """
    from nb.core.links import (
        get_linked_note,
        get_linked_note_by_path,
        remove_linked_note,
    )
    from nb.index.scanner import remove_deleted_notes

    if notebook:
        notebook = resolve_cli_context(notebook).notebook

    linked = get_linked_note(ref, notebook=notebook)
    if linked is None:
        try:
            linked = get_linked_note_by_path(Path(ref).expanduser())
        except OSError:
            linked = None
    if linked is None or (notebook and linked.notebook != notebook):
        console.print(f"[red]Not a member of any notebook: {ref}[/red]")
        console.print(
            "[dim]See members with: nb notebooks, or the notebook's .nb.toml[/dim]"
        )
        raise SystemExit(1)

    remove_linked_note(linked.alias, notebook=linked.notebook)
    removed = remove_deleted_notes(notebook=linked.notebook)
    console.print(
        f"[green]Removed[/green] '{linked.alias}' from [cyan]{linked.notebook}[/cyan] "
        f"[dim]({removed} indexed file(s) dropped; source untouched)[/dim]"
    )
