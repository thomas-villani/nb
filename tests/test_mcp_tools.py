"""The MCP tool set (nb/mcp/tools.py, register.py): scoping, reads, writes, meetings,
the allowlist, and the server over the real MCP protocol."""

from __future__ import annotations

import asyncio
import json
from datetime import date, timedelta

import pytest

from nb.config import Config
from nb.index.scanner import index_all_notes
from nb.mcp import audit, tools
from nb.mcp.tools_memory import MemoryContext


@pytest.fixture
def ctx(mock_cli_config: Config, tmp_path, monkeypatch) -> MemoryContext:
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    monkeypatch.chdir(outside)  # not in any notebook: the default notebook applies
    return MemoryContext(
        config=mock_cli_config, memory_notebook="memory", client="test", session="s1"
    )


def write(config: Config, notebook: str, rel: str, text: str):
    path = config.notebook_dir(notebook) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def notes(ctx):
    c = ctx.config
    write(
        c,
        "projects",
        "garden/irrigation.md",
        "# Irrigation\n\nDrip lines with a zebra timer.\n",
    )
    write(
        c,
        "projects",
        "roadmap.md",
        "# Roadmap\n\nShip the zebra feature.\n- [ ] draft plan\n",
    )
    write(
        c,
        "work",
        "clients/acme.md",
        "# Acme\n\nZebra pricing call.\n- [ ] send acme quote @due(2026-12-01)\n",
    )
    (c.notes_root / "todo.md").write_text(
        "# Todo\n\n- [ ] buy shears\n", encoding="utf-8"
    )
    index_all_notes()
    return c


def in_notebook(monkeypatch, config: Config, notebook: str, sub: str = "") -> None:
    d = config.notebook_dir(notebook) / sub
    d.mkdir(parents=True, exist_ok=True)
    monkeypatch.chdir(d)


# --- reading -----------------------------------------------------------------------------


class TestSearch:
    def test_everything_outside_a_notebook(self, ctx, notes):
        out = tools.search(ctx, "zebra")
        assert "irrigation" in out and "acme" in out

    def test_scoped_to_the_working_directory(self, ctx, notes, monkeypatch):
        in_notebook(monkeypatch, notes, "projects")
        out = tools.search(ctx, "zebra")
        assert "roadmap" in out and "acme" not in out
        assert "all_notebooks=true" in out
        assert "acme" in tools.search(ctx, "zebra", all_notebooks=True)

    def test_explicit_notebook(self, ctx, notes):
        out = tools.search(ctx, "zebra", notebook="wor")  # prefix match
        assert "acme" in out and "roadmap" not in out

    def test_unknown_notebook(self, ctx, notes):
        with pytest.raises(tools.ToolProblem, match="No single notebook"):
            tools.search(ctx, "zebra", notebook="zzzz")

    def test_no_match(self, ctx, notes):
        assert "No notes match" in tools.search(ctx, "xylophone")


def test_read_by_name_and_notebook(ctx, notes):
    assert "Drip lines" in tools.read(ctx, "irrigation")
    assert "Zebra pricing" in tools.read(ctx, "clients/acme", notebook="work")


def test_list_notes_and_sections(ctx, notes):
    out = tools.list_notes(ctx, notebook="projects")
    assert "garden/irrigation.md" in out and "roadmap.md" in out
    only = tools.list_notes(ctx, notebook="projects", section="garden")
    assert "irrigation" in only and "roadmap" not in only


def test_today_and_carry_over(ctx, notes):
    from nb.core.daily import daily_path

    yesterday = date.today() - timedelta(days=1)
    path = daily_path(yesterday, "work")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("# yesterday\n\n- [ ] follow up with acme\n", encoding="utf-8")
    out = tools.today(ctx, notebook="work")
    assert "no daily for today yet" in out
    assert "follow up with acme" in out and yesterday.isoformat() in out
    tools.append_daily(ctx, "met with acme", notebook="work")
    assert "met with acme" in tools.today(ctx, notebook="work")


def test_week(ctx, notes):
    tools.append_daily(ctx, "progress on the plan", notebook="projects")
    out = tools.week(ctx, notebook="projects")
    assert date.today().isoformat() in out and "progress on the plan" in out
    assert "no dailies" in tools.week(ctx, notebook="projects", offset=-3)


class TestTodos:
    def test_general_first_then_the_notebook(self, ctx, notes, monkeypatch):
        in_notebook(monkeypatch, notes, "work")
        out = tools.todos(ctx)
        assert out.index("## General") < out.index("## work")
        assert "buy shears" in out and "send acme quote" in out
        assert "draft plan" not in out
        assert "(id " in out and "work/clients/acme.md" in out

    def test_all_notebooks(self, ctx, notes):
        out = tools.todos(ctx, all_notebooks=True)
        assert "draft plan" in out and "send acme quote" in out


# --- writing -----------------------------------------------------------------------------


class TestAddTodo:
    def test_default_follows_the_working_directory(self, ctx, notes, monkeypatch):
        in_notebook(monkeypatch, notes, "projects", "garden")
        out = tools.add_todo(ctx, "fix the trellis")
        assert "projects/garden" in out
        todo_file = notes.notebook_dir("projects") / "garden" / "todo.md"
        assert "- [ ] fix the trellis" in todo_file.read_text(encoding="utf-8")

    def test_default_outside_a_notebook_is_general(self, ctx, notes):
        assert "General" in tools.add_todo(ctx, "call mom")
        assert "call mom" in (notes.notes_root / "todo.md").read_text(encoding="utf-8")

    def test_targets(self, ctx, notes):
        assert "General" in tools.add_todo(ctx, "a", target="general")
        assert "work/clients" in tools.add_todo(ctx, "b", target="work/clients")
        assert "work/clients" in tools.add_todo(ctx, "c", target="work/clients")
        text = (notes.notebook_dir("work") / "clients" / "todo.md").read_text(
            encoding="utf-8"
        )
        assert "- [ ] b" in text and "- [ ] c" in text
        assert "daily" in tools.add_todo(ctx, "d", target="today")


def _id_of(ctx, content: str) -> str:
    out = tools.todos(ctx, all_notebooks=True)
    line = next(line for line in out.splitlines() if content in line)
    return line.split("(id ")[1][:6]


def test_complete_todo(ctx, notes):
    todo_id = _id_of(ctx, "draft plan")
    assert tools.complete_todo(ctx, todo_id) == "Done: draft plan"
    assert "- [x] draft plan" in (
        notes.notebook_dir("projects") / "roadmap.md"
    ).read_text(encoding="utf-8")
    assert "Already done" in tools.complete_todo(ctx, todo_id)
    with pytest.raises(tools.ToolProblem, match="No todo"):
        tools.complete_todo(ctx, "ffffff")


def test_move_todo(ctx, notes):
    todo_id = _id_of(ctx, "buy shears")
    assert "Moved to projects/garden" in tools.move_todo(
        ctx, todo_id, "projects/garden"
    )
    assert "buy shears" not in (notes.notes_root / "todo.md").read_text(
        encoding="utf-8"
    )
    garden = notes.notebook_dir("projects") / "garden" / "todo.md"
    assert "- [ ] buy shears" in garden.read_text(encoding="utf-8")


def test_new_note_never_overwrites(ctx, notes, monkeypatch):
    in_notebook(monkeypatch, notes, "projects", "garden")
    first = tools.new_note(ctx, "Soil Test Results", "pH 6.5")
    assert first == "Created projects/garden/soil-test-results.md"
    second = tools.new_note(
        ctx, "Soil Test Results", "again", notebook="projects", section="garden"
    )
    assert second.endswith("soil-test-results-2.md")
    text = (
        notes.notebook_dir("projects") / "garden" / "soil-test-results.md"
    ).read_text(encoding="utf-8")
    assert "source: agent" in text and "agent_client: test" in text
    assert "# Soil Test Results" in text and "pH 6.5" in text
    assert "pH 6.5" in tools.search(ctx, "pH", notebook="projects")


def test_add_file_reference_and_copy(ctx, notes, tmp_path):
    doc = tmp_path / "spec.md"
    doc.write_text("# Spec\n\nQuokka requirements.\n", encoding="utf-8")
    out = tools.add_file(ctx, str(doc), notebook="work")
    assert "Added" in out and "work" in out
    assert "spec" in tools.search(ctx, "quokka", notebook="work")
    other = tmp_path / "notes.md"
    other.write_text("# Copied\n\nWombat facts.\n", encoding="utf-8")
    assert "Copied notes.md into projects" in tools.add_file(
        ctx, str(other), notebook="projects", copy=True
    )
    assert (notes.notebook_dir("projects") / "notes.md").exists()
    assert "No such file" in tools.add_file(ctx, str(tmp_path / "missing.md"))


def test_writes_are_audited(ctx, notes):
    tools.add_todo(ctx, "audited todo", target="general")
    tools.append_daily(ctx, "audited line", notebook="work")
    log = "\n".join(audit.read_log(ctx.notes_root))
    assert "add_todo" in log and "audited todo" in log
    assert "append_daily" in log and "audited line" in log


# --- meetings ----------------------------------------------------------------------------


@pytest.fixture
def meeting(ctx, notes):
    from nb.recorder.formatter import to_json
    from nb.recorder.transcriber import TranscriptResult, Utterance

    rec = notes.nb_dir / "recordings"
    rec.mkdir(parents=True, exist_ok=True)
    for rid in ("2026-11-20_1400_acme-sync", "2026-11-21_0900_standup"):
        result = TranscriptResult(
            recording_id=rid,
            duration=60.0,
            utterances=[
                Utterance(
                    speaker=0, channel=0, start=65.0, end=70.0, text=f"hello from {rid}"
                )
            ],
        )
        to_json(result, rec / f"{rid}.json", speaker_names={0: "Tom"})
    write(
        notes,
        "work",
        "clients/2026-11-20_1400_acme-sync.md",
        "# Acme sync\n\n## Summary\n\nPricing agreed.\n",
    )
    index_all_notes()


def test_recordings_lists_notes(ctx, meeting):
    out = tools.recordings(ctx)
    assert out.index("standup") < out.index("acme-sync")  # newest first
    assert "work/clients/2026-11-20_1400_acme-sync.md" in out
    assert "no note" in out
    only = tools.recordings(ctx, notebook="work")
    assert "acme-sync" in only and "standup" not in only


def test_get_transcript(ctx, meeting):
    assert "Pricing agreed" in tools.get_transcript(ctx, "2026-11-20_1400_acme-sync")
    raw = tools.get_transcript(
        ctx, "standup"
    )  # no note: the raw transcript, partial id
    assert "[1:05] Tom: hello from 2026-11-21_0900_standup" in raw
    assert "No recording" in tools.get_transcript(ctx, "nothing-like-it")


# --- the allowlist -------------------------------------------------------------------------


def test_readable_notebooks_limit_every_tool(ctx, notes):
    ctx.readable_notebooks = ["work"]
    with pytest.raises(tools.ToolProblem, match="not available"):
        tools.search(ctx, "zebra", notebook="projects")
    out = tools.search(ctx, "zebra")
    assert "acme" in out and "roadmap" not in out
    assert "draft plan" not in tools.todos(ctx, all_notebooks=True)
    with pytest.raises(tools.ToolProblem):
        tools.add_todo(ctx, "x", target="projects")
    assert "not available" in tools.complete_todo(ctx, _id_of_raw(ctx, "draft plan"))


def _id_of_raw(ctx, content: str) -> str:
    from nb.index.todos_repo import query_todos

    return next(t.id for t in query_todos(completed=False) if t.content == content)


# --- the server -----------------------------------------------------------------------------


def _call(profile: str, tool: str | None = None, args: dict | None = None):
    from fastmcp import Client

    from nb.mcp.server import create_server

    server, _ = create_server(profile=profile)

    async def go():
        async with Client(server) as client:
            names = sorted(t.name for t in await client.list_tools())
            result = await client.call_tool(tool, args or {}) if tool else None
            return names, result

    return asyncio.run(go())


def test_server_full_profile_over_mcp(ctx, notes):
    pytest.importorskip("fastmcp")
    names, result = _call("full", "todos", {"all_notebooks": True})
    assert {
        "search",
        "read",
        "todos",
        "add_todo",
        "new_note",
        "remember",
        "get_transcript",
    } <= set(names)
    assert "recall" not in names
    text = result.content[0].text
    assert "buy shears" in text and "draft plan" in text


def test_server_memory_profile_has_no_writes(ctx, notes):
    pytest.importorskip("fastmcp")
    names, _ = _call("memory")
    assert "remember" in names and "search" in names
    assert not {"add_todo", "new_note", "append_daily", "complete_todo"} & set(names)


def test_memory_notebook_is_created_on_first_remember_only(ctx, notes):
    pytest.importorskip("fastmcp")
    from nb.config import get_config

    _call("full")
    assert (
        get_config().get_notebook("memory") is None
    )  # starting the server adds nothing
    _call("full", "remember", {"content": "Prefers uv."})
    assert get_config().get_notebook("memory") is not None


def test_expected_failures_come_back_as_text(ctx, notes):
    pytest.importorskip("fastmcp")
    _, result = _call("full", "search", {"query": "zebra", "notebook": "zzzz"})
    assert not result.is_error
    assert "No single notebook" in result.content[0].text


def test_print_config_points_at_this_install(cli_runner, mock_cli_config):
    from nb.cli import cli

    r = cli_runner.invoke(cli, ["mcp", "print-config", "--profile", "memory"])
    assert r.exit_code == 0, r.output
    server = json.loads(r.output)["mcpServers"]["nb"]
    assert server["command"].lower().endswith(("nb-mcp", "nb-mcp.exe"))
    assert server["args"] == ["--profile", "memory"]
