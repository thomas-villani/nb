"""CLI tests for `nb init`, `nb add` and `nb remove`."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from nb.cli import cli
from nb.config import Config
from nb.core.manifest import MANIFEST_NAME, load_manifest
from nb.index.db import get_db


def _notes(notebook: str) -> list[str]:
    rows = get_db().fetchall(
        "SELECT path FROM notes WHERE notebook = ? ORDER BY path", (notebook,)
    )
    return [r["path"] for r in rows]


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A code-repo-like directory outside notes_root, used as the cwd."""
    repo = tmp_path / "repos" / "Vizier App"
    (repo / "docs").mkdir(parents=True)
    (repo / "node_modules" / "pkg").mkdir(parents=True)
    (repo / "generated").mkdir()
    (repo / "README.md").write_text("# Vizier\n\n- [ ] ship it\n", encoding="utf-8")
    (repo / "docs" / "design.md").write_text("# Design\n", encoding="utf-8")
    (repo / "node_modules" / "pkg" / "README.md").write_text(
        "# dep\n", encoding="utf-8"
    )
    (repo / "generated" / "out.md").write_text("# generated\n", encoding="utf-8")
    (repo / ".gitignore").write_text("generated/\n", encoding="utf-8")
    monkeypatch.chdir(repo)
    return repo


class TestInit:
    def test_creates_and_registers(
        self, cli_runner: CliRunner, mock_cli_config: Config, repo: Path
    ):
        result = cli_runner.invoke(cli, ["init"])
        assert result.exit_code == 0, result.output
        assert "Created notebook" in result.output

        nb = mock_cli_config.get_notebook("vizier-app")
        assert nb is not None and nb.path == repo.resolve()
        assert load_manifest(repo).name == "vizier-app"
        assert "vizier-app" in (mock_cli_config.config_path).read_text(encoding="utf-8")

        indexed = _notes("vizier-app")
        assert any(p.endswith("README.md") and "node_modules" not in p for p in indexed)
        assert any(p.endswith("docs/design.md") for p in indexed)
        assert not any("node_modules" in p or "generated" in p for p in indexed)

    def test_named(self, cli_runner: CliRunner, mock_cli_config: Config, repo: Path):
        result = cli_runner.invoke(cli, ["init", "viz"])
        assert result.exit_code == 0, result.output
        assert mock_cli_config.get_notebook("viz") is not None

    def test_rerun_reports(
        self, cli_runner: CliRunner, mock_cli_config: Config, repo: Path
    ):
        cli_runner.invoke(cli, ["init"])
        result = cli_runner.invoke(cli, ["init"])
        assert result.exit_code == 0
        assert "Already a notebook" in result.output
        assert mock_cli_config.notebook_names().count("vizier-app") == 1

    def test_refuses_nested(
        self,
        cli_runner: CliRunner,
        mock_cli_config: Config,
        repo: Path,
        monkeypatch: pytest.MonkeyPatch,
    ):
        cli_runner.invoke(cli, ["init"])
        monkeypatch.chdir(repo / "docs")
        result = cli_runner.invoke(cli, ["init"])
        assert result.exit_code == 1
        assert "Nested notebooks" in result.output
        assert not (repo / "docs" / MANIFEST_NAME).exists()

    def test_refuses_notes_root(
        self, cli_runner: CliRunner, mock_cli_config: Config, monkeypatch
    ):
        monkeypatch.chdir(mock_cli_config.notes_root)
        result = cli_runner.invoke(cli, ["init"])
        assert result.exit_code == 1
        assert "home base" in result.output

    def test_existing_registered_notebook(
        self, cli_runner: CliRunner, mock_cli_config: Config, monkeypatch
    ):
        projects = mock_cli_config.notes_root / "projects"
        monkeypatch.chdir(projects)
        result = cli_runner.invoke(cli, ["init"])
        assert result.exit_code == 0, result.output
        assert load_manifest(projects).name == "projects"
        assert mock_cli_config.notebook_names().count("projects") == 1

    def test_name_clash(
        self, cli_runner: CliRunner, mock_cli_config: Config, repo: Path
    ):
        result = cli_runner.invoke(cli, ["init", "work"])
        assert result.exit_code == 1
        assert "already exists" in result.output


@pytest.fixture
def outside(tmp_path: Path) -> Path:
    d = tmp_path / "elsewhere"
    d.mkdir()
    (d / "TODO.md").write_text("# Outside\n\n- [ ] trellis repair\n", encoding="utf-8")
    (d / "notes.txt").write_text("plain text about irrigation\n", encoding="utf-8")
    sub = d / "docs"
    sub.mkdir()
    (sub / "a.md").write_text("# A\n", encoding="utf-8")
    (sub / "deeper").mkdir()
    (sub / "deeper" / "b.md").write_text("# B\n", encoding="utf-8")
    return d


class TestAdd:
    def test_reference_file(
        self, cli_runner: CliRunner, mock_cli_config: Config, outside: Path
    ):
        result = cli_runner.invoke(
            cli, ["add", str(outside / "TODO.md"), "-n", "projects", "-s", "garden"]
        )
        assert result.exit_code == 0, result.output
        assert "Added" in result.output

        manifest = load_manifest(mock_cli_config.notes_root / "projects")
        assert len(manifest.members) == 1
        assert manifest.members[0].section == "garden"
        # The source is referenced, not copied
        assert not (mock_cli_config.notes_root / "projects" / "TODO.md").exists()
        assert any(p.endswith("elsewhere/TODO.md") for p in _notes("projects"))

        result = cli_runner.invoke(cli, ["search", "trellis"])
        assert "trellis" in result.output.lower()

    def test_member_todos_listed(
        self, cli_runner: CliRunner, mock_cli_config: Config, outside: Path
    ):
        cli_runner.invoke(cli, ["add", str(outside / "TODO.md"), "-n", "projects"])
        result = cli_runner.invoke(cli, ["todo", "-n", "projects"])
        assert "trellis repair" in result.output

    def test_member_changes_picked_up_incrementally(
        self, cli_runner: CliRunner, mock_cli_config: Config, outside: Path
    ):
        cli_runner.invoke(cli, ["add", str(outside / "TODO.md"), "-n", "projects"])
        (outside / "TODO.md").write_text("- [ ] prune tomatoes\n", encoding="utf-8")
        result = cli_runner.invoke(cli, ["todo", "-n", "projects"])
        assert "prune tomatoes" in result.output
        assert "trellis" not in result.output

    def test_text_file(
        self, cli_runner: CliRunner, mock_cli_config: Config, outside: Path
    ):
        result = cli_runner.invoke(
            cli, ["add", str(outside / "notes.txt"), "-n", "work"]
        )
        assert result.exit_code == 0, result.output
        assert any(p.endswith("notes.txt") for p in _notes("work"))

    def test_directory_recursive_and_not(
        self, cli_runner: CliRunner, mock_cli_config: Config, outside: Path
    ):
        result = cli_runner.invoke(cli, ["add", str(outside / "docs"), "-n", "work"])
        assert "2 file(s)" in result.output
        cli_runner.invoke(cli, ["remove", "docs"])
        result = cli_runner.invoke(
            cli, ["add", str(outside / "docs"), "-n", "work", "--no-recursive"]
        )
        assert "1 file(s)" in result.output

    def test_copy(self, cli_runner: CliRunner, mock_cli_config: Config, outside: Path):
        result = cli_runner.invoke(
            cli, ["add", str(outside / "TODO.md"), "-n", "work/inbox", "--copy"]
        )
        assert result.exit_code == 0, result.output
        dest = mock_cli_config.notes_root / "work" / "inbox" / "TODO.md"
        assert dest.exists()
        assert load_manifest(mock_cli_config.notes_root / "work") is None
        assert "work/inbox/TODO.md" in _notes("work")

    def test_uses_directory_context(
        self,
        cli_runner: CliRunner,
        mock_cli_config: Config,
        outside: Path,
        monkeypatch: pytest.MonkeyPatch,
    ):
        section_dir = mock_cli_config.notes_root / "work" / "clients"
        section_dir.mkdir()
        monkeypatch.chdir(section_dir)
        result = cli_runner.invoke(cli, ["add", str(outside / "TODO.md")])
        assert result.exit_code == 0, result.output
        assert "work/clients" in result.output
        member = load_manifest(mock_cli_config.notes_root / "work").members[0]
        assert member.section == "clients"

    def test_duplicate_refused(
        self, cli_runner: CliRunner, mock_cli_config: Config, outside: Path
    ):
        cli_runner.invoke(cli, ["add", str(outside / "TODO.md"), "-n", "work"])
        result = cli_runner.invoke(cli, ["add", str(outside / "TODO.md"), "-n", "work"])
        assert result.exit_code == 1
        assert "Already in" in result.output

    def test_native_file_is_already_member(
        self, cli_runner: CliRunner, mock_cli_config: Config
    ):
        note = mock_cli_config.notes_root / "work" / "x.md"
        note.write_text("# X\n", encoding="utf-8")
        result = cli_runner.invoke(cli, ["add", str(note), "-n", "work"])
        assert result.exit_code == 0
        assert "Already part of work" in result.output
        assert load_manifest(mock_cli_config.notes_root / "work") is None

    def test_text_instead_of_path_hints_log(
        self, cli_runner: CliRunner, mock_cli_config: Config
    ):
        result = cli_runner.invoke(cli, ["add", "buy pruning shears", "-n", "work"])
        assert result.exit_code == 1
        assert "nb log --plain" in result.output

    def test_unsupported_type(
        self, cli_runner: CliRunner, mock_cli_config: Config, tmp_path: Path
    ):
        f = tmp_path / "photo.jpg"
        f.write_bytes(b"\xff\xd8\xff")
        result = cli_runner.invoke(cli, ["add", str(f), "-n", "work"])
        assert result.exit_code == 1
        assert "Can't index" in result.output


class TestRemove:
    def test_removes_reference_only(
        self, cli_runner: CliRunner, mock_cli_config: Config, outside: Path
    ):
        cli_runner.invoke(cli, ["add", str(outside / "TODO.md"), "-n", "projects"])
        result = cli_runner.invoke(cli, ["remove", "TODO"])
        assert result.exit_code == 0, result.output
        assert load_manifest(mock_cli_config.notes_root / "projects").members == []
        assert (outside / "TODO.md").exists()
        assert not any("elsewhere" in p for p in _notes("projects"))
        result = cli_runner.invoke(cli, ["todo", "-n", "projects"])
        assert "trellis" not in result.output

    def test_by_path(
        self, cli_runner: CliRunner, mock_cli_config: Config, outside: Path
    ):
        cli_runner.invoke(cli, ["add", str(outside / "TODO.md"), "-n", "projects"])
        result = cli_runner.invoke(cli, ["remove", str(outside / "TODO.md")])
        assert result.exit_code == 0, result.output

    def test_not_found(self, cli_runner: CliRunner, mock_cli_config: Config):
        result = cli_runner.invoke(cli, ["remove", "nothing"])
        assert result.exit_code == 1
        assert "Not a member" in result.output


class TestNotebooksListing:
    def test_shows_paths_members_and_current(
        self,
        cli_runner: CliRunner,
        mock_cli_config: Config,
        outside: Path,
        monkeypatch: pytest.MonkeyPatch,
    ):
        cli_runner.invoke(cli, ["add", str(outside / "TODO.md"), "-n", "projects"])
        monkeypatch.chdir(mock_cli_config.notes_root / "projects")
        result = cli_runner.invoke(cli, ["notebooks"], terminal_width=200)
        assert result.exit_code == 0, result.output
        assert "projects" in result.output
        assert "current directory: projects" in result.output
        assert "default" in result.output  # daily is the default notebook


class TestNewInContext:
    def test_uses_current_section(
        self, cli_runner: CliRunner, mock_cli_config: Config, monkeypatch
    ):
        section = mock_cli_config.notes_root / "work" / "clients"
        section.mkdir()
        monkeypatch.chdir(section)
        result = cli_runner.invoke(cli, ["new", "kickoff"])
        assert result.exit_code == 0, result.output
        assert (section / "kickoff.md").exists()

    def test_outside_notes_root_notebook(
        self, cli_runner: CliRunner, mock_cli_config: Config, repo: Path
    ):
        cli_runner.invoke(cli, ["init", "viz"])
        result = cli_runner.invoke(cli, ["new", "ideas"])
        assert result.exit_code == 0, result.output
        assert (repo / "ideas.md").exists()
        assert not (mock_cli_config.notes_root / "viz").exists()

    def test_notebook_prefix_in_path(
        self, cli_runner: CliRunner, mock_cli_config: Config
    ):
        result = cli_runner.invoke(cli, ["new", "projects/roadmap"])
        assert result.exit_code == 0, result.output
        assert (mock_cli_config.notes_root / "projects" / "roadmap.md").exists()

    def test_section_flag(self, cli_runner: CliRunner, mock_cli_config: Config):
        result = cli_runner.invoke(cli, ["new", "plan", "-n", "work/q3"])
        assert result.exit_code == 0, result.output
        assert (mock_cli_config.notes_root / "work" / "q3" / "plan.md").exists()

    def test_default_notebook_outside_context(
        self,
        cli_runner: CliRunner,
        mock_cli_config: Config,
        tmp_path: Path,
        monkeypatch,
    ):
        monkeypatch.chdir(tmp_path)
        result = cli_runner.invoke(cli, ["new", "loose"])
        assert result.exit_code == 0, result.output
        assert (mock_cli_config.notes_root / "daily" / "loose.md").exists()


class TestSearchScope:
    @pytest.fixture
    def two_notebooks(self, cli_runner: CliRunner, mock_cli_config: Config) -> Config:
        root = mock_cli_config.notes_root
        (root / "work" / "a.md").write_text(
            "# Alpha\n\nquokka sighting\n", encoding="utf-8"
        )
        (root / "projects" / "b.md").write_text(
            "# Beta\n\nquokka habitat\n", encoding="utf-8"
        )
        cli_runner.invoke(cli, ["index"])
        return mock_cli_config

    def test_search_scoped_to_directory(
        self, cli_runner: CliRunner, two_notebooks: Config, monkeypatch
    ):
        monkeypatch.chdir(two_notebooks.notes_root / "work")
        result = cli_runner.invoke(cli, ["search", "quokka"])
        assert "a.md" in result.output and "b.md" not in result.output
        assert "--all" in result.output

        result = cli_runner.invoke(cli, ["search", "quokka", "--all"])
        assert "a.md" in result.output and "b.md" in result.output

    def test_search_everywhere_outside_notebooks(
        self, cli_runner: CliRunner, two_notebooks: Config, tmp_path: Path, monkeypatch
    ):
        monkeypatch.chdir(tmp_path)
        result = cli_runner.invoke(cli, ["search", "quokka"])
        assert "a.md" in result.output and "b.md" in result.output

    def test_grep_scoped_and_includes_members(
        self,
        cli_runner: CliRunner,
        two_notebooks: Config,
        outside: Path,
        monkeypatch,
    ):
        (outside / "TODO.md").write_text("quokka in a member\n", encoding="utf-8")
        cli_runner.invoke(cli, ["add", str(outside / "TODO.md"), "-n", "work"])
        monkeypatch.chdir(two_notebooks.notes_root / "work")
        result = cli_runner.invoke(cli, ["grep", "quokka", "-l"])
        assert "a.md" in result.output
        assert "TODO.md" in result.output
        assert "b.md" not in result.output

        result = cli_runner.invoke(cli, ["grep", "quokka", "-l", "-n", "projects"])
        assert "b.md" in result.output and "a.md" not in result.output


def test_list_notes_for_notebook_outside_notes_root(
    cli_runner: CliRunner, mock_cli_config: Config, repo: Path
):
    """Summaries gather notes via list_notes; it must follow the notebook's real path."""
    from nb.core.ai.summarize import _get_notebook_notes
    from nb.core.notes import list_notes

    cli_runner.invoke(cli, ["init", "viz"])
    found = list_notes("viz")
    assert repo.resolve() / "README.md" in [p.resolve() for p in found]
    assert not any("node_modules" in str(p) or "generated" in str(p) for p in found)

    sources = _get_notebook_notes("viz", None, None, mock_cli_config.notes_root)
    assert {s.notebook for s in sources} == {"viz"}
