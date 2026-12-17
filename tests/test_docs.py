"""The manual (nb/docs): generated reference current, pages listed, links resolve, nb help."""

from __future__ import annotations

import re
from pathlib import Path

from click.testing import CliRunner

from nb.cli import cli, manual
from nb.cli.docs_ref import REFERENCE, render_reference

REPO = Path(__file__).resolve().parent.parent
HEADING = re.compile(r"^#{1,6} (.+)$", re.MULTILINE)
FENCE = re.compile(r"^```.*?^```", re.MULTILINE | re.DOTALL)


def _headings(text: str) -> list[str]:
    return HEADING.findall(FENCE.sub("", text))


def test_command_reference_is_current():
    assert (
        REFERENCE.read_text(encoding="utf-8") == render_reference()
    ), "nb/docs/commands.md is stale: run `python -m nb.cli.docs_ref`"


def test_pages_match_the_files_and_the_mkdocs_nav():
    files = {p.stem for p in manual.DOCS_DIR.glob("*.md")}
    assert files == set(manual.PAGES)
    nav = re.findall(
        r"^\s+- [^:]+: ([\w-]+)\.md$", (REPO / "mkdocs.yml").read_text(), re.M
    )
    assert tuple(nav) == manual.PAGES


def test_links_between_pages_resolve():
    from all2md.tui.layout import github_slug

    pages = {p.name: p for p in manual.load_pages()}
    slugs = {
        name: [github_slug(h) for h in _headings(p.text)] for name, p in pages.items()
    }
    every_slug = [s for names in slugs.values() for s in names]
    for page in pages.values():
        for match in manual._PAGE_LINK.finditer(page.text):
            target, fragment = match.group("page"), match.group("fragment")
            assert target in pages, f"{page.name}: link to missing page {target}.md"
            if fragment:
                assert (
                    fragment in slugs[target]
                ), f"{page.name}: no #{fragment} in {target}.md"
                # In the joined manual the fragment must name one heading only
                assert (
                    every_slug.count(fragment) == 1
                ), f"#{fragment} is not unique in the manual"


def test_joined_manual_has_only_in_document_links():
    text = manual.joined_manual()
    assert not manual._PAGE_LINK.search(text)
    assert "](#todos)" in text  # index.md's link to todos.md


def test_manual_renders_and_every_link_lands():
    """The viewer's own layout: renders (a rich too old for all2md fails here) and every
    in-document link in the joined manual resolves to a heading."""
    from all2md import to_ast
    from all2md.options.terminal import TerminalRendererOptions
    from all2md.tui.layout import DocumentLayout

    text = manual.joined_manual()
    layout = DocumentLayout(
        to_ast(text.encode("utf-8"), source_format="markdown"),
        TerminalRendererOptions(),
    )
    assert layout.text(100)
    assert len(layout.outline) == len(manual.PAGES)
    for fragment in re.findall(r"\]\(#([\w-]+)\)", text):
        assert layout.resolve_fragment(fragment) is not None, fragment


def test_single_page_turns_other_pages_into_hints():
    page, _ = manual.find_page("capture")
    assert page is not None
    text = manual.single_page(page)
    assert "](nb help todos)" in text


def test_find_page():
    assert manual.find_page("todos")[0].name == "todos"
    assert manual.find_page("meet")[0].name == "meetings"
    assert manual.find_page("agent")[0].name == "agents"
    assert manual.find_page("mcp")[0].name == "agents"  # by title: "Agents (MCP)"
    assert manual.find_page("zzz") == (None, [])


def test_nb_help_piped_prints_markdown():
    runner = CliRunner()
    result = runner.invoke(cli, ["help", "todos"])
    assert result.exit_code == 0, result.output
    assert result.output.startswith("# Todos")

    result = runner.invoke(cli, ["help"])
    assert result.exit_code == 0
    assert "# The nb manual" in result.output and "# Command reference" in result.output

    result = runner.invoke(cli, ["help", "zzz"])
    assert result.exit_code == 1
    assert "No page matches" in result.output
