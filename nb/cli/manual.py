"""`nb help`: the manual (nb/docs/*.md), read in the terminal with all2md's viewer.

The pages are plain markdown, so mkdocs can build a site from the same folder. Here they
are joined into one document, because the viewer follows links only within a document:
a link to another page (`todos.md#due-dates`) becomes a jump inside the manual, and the
outline panel lists every page. `nb help TOPIC` shows one page, with links to the others
turned into `nb help <page>` hints. Piped (not a terminal), the markdown is printed.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path

DOCS_DIR = Path(__file__).resolve().parent.parent / "docs"

# Reading order; also the mkdocs nav (tests/test_docs.py keeps the two in step).
PAGES: tuple[str, ...] = (
    "index",
    "getting-started",
    "notebooks",
    "dailies",
    "todos",
    "notes",
    "search",
    "meetings",
    "capture",
    "sync",
    "agents",
    "ai",
    "configuration",
    "migrating",
    "commands",
)

# [text](page.md) or [text](page.md#fragment); external links and #fragments are left alone
_PAGE_LINK = re.compile(r"\]\((?P<page>[\w-]+)\.md(?:#(?P<fragment>[\w-]+))?\)")


@dataclass(frozen=True)
class Page:
    name: str
    text: str

    @property
    def title(self) -> str:
        for line in self.text.splitlines():
            if line.startswith("# "):
                return line[2:].strip()
        return self.name


def load_pages() -> list[Page]:
    return [
        Page(name, (DOCS_DIR / f"{name}.md").read_text(encoding="utf-8"))
        for name in PAGES
    ]


def page_anchor(page: Page) -> str:
    """The anchor of a page's title in the joined manual (GitHub-style slug)."""
    from all2md.tui.layout import github_slug

    return github_slug(page.title)


def joined_manual(pages: list[Page] | None = None) -> str:
    """Every page in reading order, with links between pages made into in-document links."""
    pages = pages if pages is not None else load_pages()
    anchors = {p.name: page_anchor(p) for p in pages}

    def relink(match: re.Match[str]) -> str:
        fragment = match.group("fragment") or anchors.get(match.group("page"), "")
        return f"](#{fragment})"

    return "\n\n".join(_PAGE_LINK.sub(relink, p.text).rstrip() for p in pages) + "\n"


def single_page(page: Page) -> str:
    """One page, with links to the others turned into `nb help <page>` hints."""

    def hint(match: re.Match[str]) -> str:
        if match.group("page") == page.name and match.group("fragment"):
            return f"](#{match.group('fragment')})"
        return f"](nb help {match.group('page')})"

    return _PAGE_LINK.sub(hint, page.text)


def find_page(topic: str) -> tuple[Page | None, list[Page]]:
    """The page TOPIC names (exact name, else a unique prefix or substring of the name or
    title), or (None, the candidates)."""
    pages = load_pages()
    t = topic.lower().strip()
    for match in (
        lambda p: p.name == t,
        lambda p: p.name.startswith(t),
        lambda p: t in p.name or t in p.title.lower(),
    ):
        hits = [p for p in pages if match(p)]
        if len(hits) == 1:
            return hits[0], []
        if hits:
            return None, hits
    return None, []


def show(text: str, title: str) -> None:
    """The viewer in a terminal; the markdown itself when piped."""
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        sys.stdout.write(text)
        return
    from all2md import to_ast
    from all2md.options.terminal import TerminalRendererOptions
    from all2md.tui.app import Viewer, wijjit_available
    from all2md.tui.layout import DocumentLayout

    if not wijjit_available():  # wijjit is a dependency of nb, but be safe
        sys.stdout.write(text)
        return
    layout = DocumentLayout(
        to_ast(text.encode("utf-8"), source_format="markdown"),
        TerminalRendererOptions(),
    )
    Viewer(layout, title).run()
