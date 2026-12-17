"""Registering the tools on a FastMCP server, per profile.

- `full` (default): everything below.
- `memory`: the reading tools plus `remember` and `list_notebooks`, for chat apps where an
  agent shouldn't edit the user's notes and todos.

The docstrings here are what the agent reads, so they say when to use each tool.
"""

from __future__ import annotations

import functools
from collections.abc import Callable
from typing import Any

from . import tools
from . import tools_memory as memory
from .tools_memory import MemoryContext

READ_TOOLS = (
    "search",
    "read",
    "list_notebooks",
    "list_notes",
    "today",
    "week",
    "todos",
    "recordings",
    "get_transcript",
)
WRITE_TOOLS = (
    "append_daily",
    "add_todo",
    "complete_todo",
    "move_todo",
    "new_note",
    "add_file",
)
PROFILES = {
    "full": (*READ_TOOLS, "remember", *WRITE_TOOLS),
    "memory": (*READ_TOOLS, "remember"),
}

INSTRUCTIONS = """\
The user's notes: markdown notebooks (some are code repositories), each with dailies,
sections (subfolders) and todo lists, plus a General todo list. Markdown files are the
source of truth.

Tools act on the notebook of the directory the server was started in (usually the
project you're working in) unless you pass `notebook` ("name" or "name/section").
Use `search` and `read` before answering questions about the user's work, decisions or
meetings; `todos` for what's open. Write findings worth keeping into the project with
`new_note`, progress with `append_daily`, and tasks with `add_todo`. `remember` is for
facts about the user that matter across projects."""


def _guard(fn: Callable[..., str]) -> Callable[..., str]:
    """Expected failures (ToolProblem) come back as text, not as tool errors."""

    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> str:
        try:
            return fn(*args, **kwargs)
        except tools.ToolProblem as e:
            return str(e)

    return wrapper


def register_tools(mcp: Any, ctx: MemoryContext, profile: str = "full") -> list[str]:
    """Register the profile's tools; returns their names."""
    wanted = set(PROFILES.get(profile, PROFILES["full"]))
    registered: list[str] = []

    def tool(fn: Callable[..., str]) -> Callable[..., str]:
        name = fn.__name__
        if name in wanted:
            mcp.tool(name=name)(_guard(fn))
            registered.append(name)
        return fn

    # ------------------------------------------------------------------ reading

    @tool
    def search(
        query: str,
        notebook: str | None = None,
        all_notebooks: bool = False,
        limit: int = 10,
        since: str | None = None,
    ) -> str:
        """Full-text search over the user's notes (ranked; all words must match, then any).

        Searches the current project's notebook, or everything when the server isn't in
        one. Use "quoted phrases" for exact phrases and word* for prefixes. Results give
        paths to pass to `read`.

        Args:
            query: Words to look for.
            notebook: Search this notebook instead ("name" or "name/section").
            all_notebooks: Search every notebook.
            limit: Max results (1-50).
            since: Only notes dated on/after this ("2026-11-01", "last monday").
        """
        return tools.search(ctx, query, notebook, all_notebooks, limit, since)

    @tool
    def read(ref: str, notebook: str | None = None) -> str:
        """Read a note's full text.

        Args:
            ref: A path from `search`/`list_notes`, or a name, partial path
                ("clients/acme"), title, or date ("friday", "2026-11-20" = that daily).
                Several matches come back as a list to choose from.
            notebook: Look only in this notebook.
        """
        return tools.read(ctx, ref, notebook)

    @tool
    def list_notebooks() -> str:
        """List the user's notebooks with note counts."""
        return memory.list_notebooks(ctx)

    @tool
    def list_notes(
        notebook: str | None = None, section: str | None = None, limit: int = 100
    ) -> str:
        """List the notes in a notebook (or one section of it), newest first.

        Args:
            notebook: Which notebook (default: the current project's).
            section: A subfolder of the notebook.
            limit: Max notes listed.
        """
        return tools.list_notes(ctx, notebook, section, limit)

    @tool
    def today(notebook: str | None = None) -> str:
        """Today's daily note of a notebook, plus open todos left in earlier dailies."""
        return tools.today(ctx, notebook)

    @tool
    def week(notebook: str | None = None, offset: int = 0) -> str:
        """A week's daily notes, oldest first: what happened, decisions, progress.

        Args:
            notebook: Which notebook (default: the current project's).
            offset: 0 = this week, -1 = last week, and so on.
        """
        return tools.week(ctx, notebook, offset)

    @tool
    def todos(notebook: str | None = None, all_notebooks: bool = False) -> str:
        """Open todos: the General list first, then the notebook's, by file and section.

        Each line has an id for `complete_todo` / `move_todo`.

        Args:
            notebook: Which notebook ("name" or "name/section"; default: the current project's).
            all_notebooks: Every notebook's todos.
        """
        return tools.todos(ctx, notebook, all_notebooks)

    @tool
    def recordings(notebook: str | None = None) -> str:
        """Recorded and transcribed meetings, newest first, with where their notes are.

        Args:
            notebook: Only meetings whose note is in this notebook.
        """
        return tools.recordings(ctx, notebook)

    @tool
    def get_transcript(recording_id: str) -> str:
        """A meeting's note (summary, the user's notes and the transcript) by recording id
        (from `recordings`, e.g. "2026-11-20_1400_standup")."""
        return tools.get_transcript(ctx, recording_id)

    @tool
    def remember(content: str, tags: list[str] | None = None) -> str:
        """Store a durable fact or preference about the user (across projects), in their
        memory notebook. For project material, use `new_note` instead.

        Args:
            content: The fact, as clear standalone prose.
            tags: Optional topical tags (without #).
        """
        return memory.remember(ctx, content, tags=tags)

    # ------------------------------------------------------------------ writing

    @tool
    def append_daily(text: str, notebook: str | None = None) -> str:
        """Append a timestamped line to today's daily note (progress, a decision, a finding).

        Args:
            text: What to log.
            notebook: Whose daily (default: the current project's).
        """
        return tools.append_daily(ctx, text, notebook)

    @tool
    def add_todo(text: str, target: str | None = None) -> str:
        """Add a todo. Text may carry @due(YYYY-MM-DD), @priority(1-3) and #tags
        (@due(friday) etc. are written as the date they mean now).

        Args:
            text: The todo.
            target: "general" (the General list), "today" (today's daily), or
                "notebook[/section]" (its todo.md). Default: the current project's
                todo file (or General outside a project).
        """
        return tools.add_todo(ctx, text, target)

    @tool
    def complete_todo(todo_id: str) -> str:
        """Mark a todo done, by the id from `todos` (6+ characters)."""
        return tools.complete_todo(ctx, todo_id)

    @tool
    def move_todo(todo_id: str, target: str) -> str:
        """Move a todo to "general" or to "notebook[/section]" (its todo.md).

        Args:
            todo_id: The id from `todos`.
            target: Where to.
        """
        return tools.move_todo(ctx, todo_id, target)

    @tool
    def new_note(
        title: str,
        content: str,
        notebook: str | None = None,
        section: str | None = None,
    ) -> str:
        """Create a markdown note (research, a design, meeting prep) in a notebook. The file
        is named after the title; an existing note is never overwritten.

        Args:
            title: The note's title.
            content: Markdown body.
            notebook: Which notebook (default: the current project's).
            section: Subfolder to put it in.
        """
        return tools.new_note(ctx, title, content, notebook, section)

    @tool
    def add_file(
        path: str,
        notebook: str | None = None,
        section: str | None = None,
        copy: bool = False,
    ) -> str:
        """Add a file or folder to a notebook so it's searchable (PDF, DOCX, HTML and other
        documents are converted). By default it's referenced where it is.

        Args:
            path: The file or folder (relative paths: from the server's directory).
            notebook: Which notebook (default: the current project's).
            section: Section to file it under.
            copy: Copy it into the notebook instead of referencing it.
        """
        return tools.add_file(ctx, path, notebook, section, copy)

    return registered
