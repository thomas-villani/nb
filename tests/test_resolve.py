"""The staged note resolver (nb.core.resolve) and the commands built on it."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from click.testing import CliRunner

from nb.cli import cli
from nb.config import Config, NotebookConfig
from nb.core import daily
from nb.core.resolve import resolve_ref


def _write(path: Path, text: str = "") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def notes(mock_config: Config, tmp_path, monkeypatch):
    """projects/tomato and a repo notebook outside notes_root; cwd is neutral."""
    root = mock_config.notes_root
    repo = tmp_path / "repo"
    repo.mkdir()
    mock_config.notebooks.append(NotebookConfig(name="repo", path=repo))
    files = {
        "growing": _write(
            root / "projects" / "tomato" / "meeting-about-growing-them.md",
            "# Growing\n",
        ),
        "selling": _write(root / "projects" / "tomato" / "selling.md", "# Selling\n"),
        "meet1": _write(root / "work" / "meeting-monday.md", "# Monday sync\n"),
        "meet2": _write(root / "work" / "meeting-tuesday.md", "# Tuesday sync\n"),
        "budget": _write(root / "work" / "budget-2026.md", "# Ideas for the budget\n"),
        "repo_ideas": _write(repo / "ideas.md", "# Ideas\n"),
        "work_ideas": _write(root / "work" / "ideas.md", "# Work ideas\n"),
        "retro": _write(repo / "friday-retro.md", "# Retro\n"),
    }
    neutral = tmp_path / "elsewhere"
    neutral.mkdir()
    monkeypatch.chdir(neutral)
    return {"root": root, "repo": repo, **files}


class TestStages:
    def test_partial_path_with_notebook_prefix(self, notes):
        res = resolve_ref("projects/tomato/meeting-about-gr")
        assert res.path == notes["growing"] and res.stage == "path-prefix"

    def test_section_prefix_inside_notebook(self, notes):
        assert resolve_ref("tomato/sel", notebook="projects").path == notes["selling"]

    def test_exact_stem_case_insensitive(self, notes):
        assert resolve_ref("SELLING").path == notes["selling"]

    def test_with_md_and_backslashes(self, notes):
        assert resolve_ref("projects\\tomato\\selling.md").path == notes["selling"]

    def test_stem_prefix(self, notes):
        # top-level in work, so "budget" is already a path prefix there
        assert resolve_ref("budget").path == notes["budget"]
        res = resolve_ref("meeting-ab")  # nested two levels down: only the stem matches
        assert res.path == notes["growing"] and res.stage == "stem-prefix"

    def test_substring(self, notes):
        res = resolve_ref("growing")
        assert res.path == notes["growing"] and res.stage == "substring"

    def test_title(self, notes):
        res = resolve_ref("tuesday sync")
        assert res.path == notes["meet2"] and res.stage == "title"

    def test_several_in_one_stage_is_a_pick_not_a_fall_through(self, notes):
        # path-prefix hits both work notes, so the nested tomato note (a stem-prefix
        # hit) is not offered
        res = resolve_ref("meeting-")
        assert res.ambiguous and res.stage == "path-prefix"
        assert {c.path for c in res.matches} == {notes["meet1"], notes["meet2"]}

    def test_exact_beats_prefix(self, notes):
        # "ideas" is an exact stem in two notebooks: that tie is offered, nothing looser
        res = resolve_ref("ideas")
        assert {c.path for c in res.matches} == {
            notes["repo_ideas"],
            notes["work_ideas"],
        }

    def test_suggestions_on_typo(self, notes):
        res = resolve_ref("sellnig")
        assert res.path is None and not res.matches
        assert res.suggestions[0].path == notes["selling"]

    def test_existing_file_path(self, notes):
        assert resolve_ref(str(notes["retro"])).path == notes["retro"]

    def test_readable_filter(self, notes):
        res = resolve_ref("ideas", use_cwd=False, readable=lambda nb: nb == "repo")
        assert res.path == notes["repo_ideas"]

    def test_index_refresh_sees_new_files(self, notes):
        assert resolve_ref("selling").path == notes["selling"]
        new = _write(notes["root"] / "projects" / "fresh-plan.md")
        assert resolve_ref("fresh-pl").path == new


def test_segments_match_inside_each_part(notes):
    dated = _write(notes["root"] / "work" / "clients" / "2026-11-02_acme-kickoff.md")
    res = resolve_ref("clients/acme", notebook="work")
    assert res.path == dated and res.stage == "segments"
    assert resolve_ref("tom/grow", notebook="projects").path == notes["growing"]


class TestContext:
    def test_cwd_notebook_first(self, notes, monkeypatch):
        monkeypatch.chdir(notes["repo"])
        res = resolve_ref("ideas")
        assert res.path == notes["repo_ideas"]

    def test_falls_back_to_every_notebook(self, notes, monkeypatch):
        monkeypatch.chdir(notes["repo"])
        assert resolve_ref("selling").path == notes["selling"]

    def test_explicit_notebook_does_not_fall_back(self, notes):
        res = resolve_ref("selling", notebook="work")
        assert res.path is None and not res.matches


class TestDates:
    def test_weekday_is_the_context_daily(self, notes, monkeypatch, fixed_today):
        monkeypatch.chdir(notes["repo"])
        res = resolve_ref("friday", create_daily=True)
        assert res.stage == "date" and res.path == daily.daily_path(
            date(2025, 11, 28), "repo"
        )
        assert res.path.exists()

    def test_note_named_like_a_date_prefix_still_found(self, notes, monkeypatch):
        monkeypatch.chdir(notes["repo"])
        assert resolve_ref("friday-retro").path == notes["retro"]

    def test_exact_note_name_beats_date(self, notes, monkeypatch):
        monkeypatch.chdir(notes["repo"])
        note = _write(notes["repo"] / "friday.md", "# A note called friday\n")
        assert resolve_ref("friday").path == note

    def test_iso_date_outside_notebooks_is_default_daily(self, notes):
        for nb in ("work", "projects"):
            daily.ensure_daily(date(2025, 11, 20), nb)
        res = resolve_ref("2025-11-20")
        assert res.stage == "date"
        assert res.notebook == "daily"

    def test_bare_month_is_not_a_date(self, notes):
        march = _write(notes["root"] / "work" / "march-review.md")
        assert resolve_ref("march").path == march

    def test_missing_daily_without_create(self, notes):
        res = resolve_ref("2020-01-01")
        assert res.when == date(2020, 1, 1) and res.path is None


class TestCommands:
    def test_open_picker_on_tie(
        self, cli_runner: CliRunner, mock_cli_config: Config, tmp_path, monkeypatch
    ):
        root = mock_cli_config.notes_root
        _write(root / "work" / "meeting-monday.md", "monday body\n")
        _write(root / "work" / "meeting-tuesday.md", "tuesday body\n")
        monkeypatch.chdir(tmp_path)
        result = cli_runner.invoke(cli, ["-s", "open", "meeting"], input="2\n")
        assert result.exit_code == 0, result.output
        assert "Several notes match" in result.output
        assert (
            "work/meeting-monday" in result.output
            and "work/meeting-tuesday" in result.output
        )

    def test_open_creates_in_cwd_notebook(
        self, cli_runner: CliRunner, mock_cli_config: Config, tmp_path, monkeypatch
    ):
        repo = tmp_path / "repo"
        (repo / "clients").mkdir(parents=True)
        mock_cli_config.notebooks.append(NotebookConfig(name="repo", path=repo))
        monkeypatch.chdir(repo / "clients")
        monkeypatch.setattr("nb.cli.notes.open_or_show_note", lambda *a, **k: None)
        result = cli_runner.invoke(cli, ["open", "kickoff"], input="y\n")
        assert result.exit_code == 0, result.output
        assert (repo / "clients" / "kickoff.md").exists()

    def test_edit_uses_resolver(
        self, cli_runner: CliRunner, mock_cli_config: Config, tmp_path, monkeypatch
    ):
        note = _write(mock_cli_config.notes_root / "projects" / "roadmap-2027.md")
        opened = []
        monkeypatch.setattr(
            "nb.cli.notes.open_or_show_note", lambda p, **k: opened.append(p)
        )
        monkeypatch.chdir(tmp_path)
        result = cli_runner.invoke(cli, ["edit", "roadmap"])
        assert result.exit_code == 0, result.output
        assert opened == [note]

    def test_edit_never_creates(
        self, cli_runner: CliRunner, mock_cli_config: Config, tmp_path, monkeypatch
    ):
        monkeypatch.chdir(tmp_path)
        result = cli_runner.invoke(cli, ["edit", "zzqqxx"])
        assert result.exit_code == 1 and "Note not found" in result.output


def test_mcp_read_note_by_name_and_ambiguity(mock_cli_config: Config):
    from nb.mcp.server import ensure_memory_notebook
    from nb.mcp.tools_memory import MemoryContext, read_note

    ensure_memory_notebook("memory")
    ctx = MemoryContext(
        config=mock_cli_config, memory_notebook="memory", client="t", session="s"
    )
    root = mock_cli_config.notes_root
    _write(root / "projects" / "design-doc.md", "# Design\n\nThe plan is X.\n")
    _write(root / "work" / "notes-a.md", "a\n")
    _write(root / "work" / "notes-b.md", "b\n")

    assert "The plan is X." in read_note(ctx, "design")
    out = read_note(ctx, "notes-")
    assert "Several notes match" in out and "work/notes-a" in out
