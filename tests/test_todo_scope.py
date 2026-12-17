"""Scoped `nb todo` listing and context-aware `nb todo add` (nb.core.todo_scope)."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from nb.cli import cli
from nb.config import Config, NotebookConfig
from nb.core.context import NotebookContext
from nb.core.todo_scope import add_target, plan_groups, todo_file_for, todo_section
from nb.models import Todo, TodoSource, TodoStatus


def _todo(content, notebook=None, sections=(), inbox=False) -> Todo:
    from datetime import date

    return Todo(
        id=content,
        content=content,
        raw_content=content,
        status=TodoStatus.PENDING,
        source=TodoSource(
            type="inbox" if inbox else "note", path=Path(f"{content}.md")
        ),
        line_number=1,
        created_date=date(2026, 11, 23),
        notebook=notebook,
        sections=list(sections),
    )


TODOS = [
    _todo("general", inbox=True),
    _todo("root", "repo"),
    _todo("daily", "repo", ["daily"]),
    _todo("client", "repo", ["clients"]),
    _todo("deep client", "repo", ["clients", "acme"]),
    _todo("design", "repo", ["design"]),
    _todo("work item", "work"),
]


@pytest.fixture
def repo_config(mock_config: Config, tmp_path) -> Config:
    repo = tmp_path / "repo"
    (repo / "clients").mkdir(parents=True)
    (repo / "design").mkdir()
    mock_config.notebooks.append(NotebookConfig(name="repo", path=repo))
    return mock_config


def _titles(groups):
    return [(g.title, [t.content for t in g.todos], g.collapsed) for g in groups]


class TestPlanGroups:
    def test_daily_folder_is_not_a_section(self):
        assert todo_section(_todo("x", "repo", ["daily"])) is None
        assert todo_section(_todo("x", "repo", ["clients", "acme"])) == "clients"

    def test_in_a_section(self, repo_config):
        ctx = NotebookContext("repo", "clients", "cwd")
        groups, others = plan_groups(TODOS, ctx)
        assert _titles(groups) == [
            ("General", ["general"], False),
            ("repo/clients", ["client", "deep client"], False),
            ("repo", ["root", "daily"], True),
            ("repo/design", ["design"], True),
        ]
        assert others == {}

    def test_expand(self, repo_config):
        ctx = NotebookContext("repo", "clients", "cwd")
        groups, _ = plan_groups(TODOS, ctx, expand=True)
        assert not any(g.collapsed for g in groups)

    def test_at_notebook_root_everything_is_expanded(self, repo_config):
        groups, _ = plan_groups(TODOS, NotebookContext("repo", None, "cwd"))
        assert _titles(groups) == [
            ("General", ["general"], False),
            ("repo", ["root", "daily", "client", "deep client", "design"], False),
        ]

    def test_outside_any_notebook_counts_the_rest(self, repo_config):
        groups, others = plan_groups(TODOS, NotebookContext("work", None, "default"))
        assert _titles(groups) == [
            ("General", ["general"], False),
            ("work", ["work item"], False),
        ]
        assert others == {"repo": 5}

    def test_all(self, repo_config):
        groups, _ = plan_groups(TODOS, None, all_notebooks=True)
        assert [g.title for g in groups] == ["General", "work", "repo"]

    def test_general_group_is_always_present(self, repo_config):
        groups, _ = plan_groups([], NotebookContext("repo", None, "cwd"))
        assert groups[0].title == "General" and groups[0].todos == []


class TestAddTarget:
    def test_general_flag_and_no_context(self, repo_config):
        assert add_target(None).kind == "general"
        ctx = NotebookContext("repo", "clients", "cwd")
        assert add_target(ctx, general=True).kind == "general"
        assert add_target(NotebookContext("work", None, "default")).kind == "general"

    def test_section_and_notebook_files(self, repo_config, tmp_path):
        t = add_target(NotebookContext("repo", "clients", "cwd"))
        assert (t.kind, t.path) == ("file", tmp_path / "repo" / "clients" / "todo.md")
        assert not t.path.exists()  # resolving the target creates nothing
        t = add_target(NotebookContext("repo", None, "flag"))
        assert t.path == tmp_path / "repo" / "todo.md"

    def test_today_and_the_daily_notebook(self, repo_config):
        t = add_target(NotebookContext("repo", "clients", "cwd"), today=True)
        assert (t.kind, t.notebook) == ("daily", "repo")
        t = add_target(NotebookContext("work", None, "default"), today=True)
        assert (t.kind, t.notebook) == ("daily", "work")
        assert add_target(NotebookContext("daily", None, "cwd")).kind == "daily"

    def test_existing_uppercase_todo_file_is_reused(self, repo_config, tmp_path):
        existing = tmp_path / "repo" / "TODO.md"
        existing.write_text("# TODO\n", encoding="utf-8")
        assert todo_file_for("repo", None) == existing

    def test_new_file_gets_a_title(self, repo_config, tmp_path):
        path = todo_file_for("repo", "design")
        assert path.read_text(encoding="utf-8").startswith("# Todo: repo/design")


class TestCommands:
    @pytest.fixture
    def repo(self, mock_cli_config: Config, tmp_path) -> Path:
        repo = tmp_path / "repo"
        (repo / "clients").mkdir(parents=True)
        mock_cli_config.notebooks.append(NotebookConfig(name="repo", path=repo))
        return repo

    def test_add_in_section_then_list(
        self, cli_runner: CliRunner, mock_cli_config: Config, repo: Path, monkeypatch
    ):
        monkeypatch.chdir(repo / "clients")
        result = cli_runner.invoke(cli, ["todo", "add", "invoice acme"])
        assert result.exit_code == 0, result.output
        assert "repo (clients/todo.md)" in result.output
        assert "- [ ] invoice acme" in (repo / "clients" / "todo.md").read_text(
            encoding="utf-8"
        )

        cli_runner.invoke(cli, ["todo", "add", "-g", "renew passport"])
        monkeypatch.chdir(repo)
        cli_runner.invoke(cli, ["todo", "add", "root task"])

        monkeypatch.chdir(repo / "clients")
        result = cli_runner.invoke(cli, ["todo"])
        assert result.exit_code == 0, result.output
        out = result.output
        assert out.index("General") < out.index("renew passport")
        assert out.index("repo/clients") < out.index("invoice acme")
        assert "root task" not in out  # collapsed
        assert "Also here: repo 1" in out

        result = cli_runner.invoke(cli, ["todo", "-e"])
        assert "root task" in result.output

    def test_add_outside_goes_to_general(
        self, cli_runner: CliRunner, mock_cli_config: Config, monkeypatch
    ):
        monkeypatch.chdir(mock_cli_config.notes_root.parent)
        result = cli_runner.invoke(cli, ["todo", "add", "loose end"])
        assert result.exit_code == 0, result.output
        assert "Added to General" in result.output
        inbox = mock_cli_config.notes_root / "todo.md"
        assert "- [ ] loose end" in inbox.read_text(encoding="utf-8")

    def test_add_with_notebook_section(
        self, cli_runner: CliRunner, mock_cli_config: Config, repo: Path
    ):
        result = cli_runner.invoke(cli, ["todo", "add", "-n", "repo/clients", "x"])
        assert result.exit_code == 0, result.output
        assert (repo / "clients" / "todo.md").exists()

    def test_outside_lists_other_notebook_counts(
        self, cli_runner: CliRunner, mock_cli_config: Config, repo: Path, monkeypatch
    ):
        cli_runner.invoke(cli, ["todo", "add", "-n", "repo", "repo thing"])
        monkeypatch.chdir(mock_cli_config.notes_root.parent)
        result = cli_runner.invoke(cli, ["todo"])
        assert result.exit_code == 0, result.output
        assert "Other notebooks: repo 1" in result.output
        assert "repo thing" not in result.output
        result = cli_runner.invoke(cli, ["todo", "--all"])
        assert "repo thing" in result.output
        result = cli_runner.invoke(cli, ["todo", "--all", "-n", "repo"])
        assert "repo thing" in result.output and "Other notebooks" not in result.output

    @pytest.fixture
    def mixed(self, cli_runner: CliRunner, repo: Path) -> Path:
        cli_runner.invoke(cli, ["todo", "add", "-g", "renew passport"])
        cli_runner.invoke(cli, ["todo", "add", "-n", "repo", "root task"])
        cli_runner.invoke(cli, ["todo", "add", "-n", "repo/clients", "invoice acme"])
        return repo

    def test_explicit_notebook_leaves_general_out(
        self, cli_runner: CliRunner, mock_cli_config: Config, mixed: Path, monkeypatch
    ):
        result = cli_runner.invoke(cli, ["todo", "-n", "repo"])
        assert result.exit_code == 0, result.output
        assert "root task" in result.output and "invoice acme" in result.output
        assert "General" not in result.output
        assert "renew passport" not in result.output

        monkeypatch.chdir(mixed)  # by location, General still leads
        result = cli_runner.invoke(cli, ["todo"])
        assert "renew passport" in result.output and "root task" in result.output

    def test_general_only(
        self, cli_runner: CliRunner, mock_cli_config: Config, mixed: Path, monkeypatch
    ):
        monkeypatch.chdir(mixed)
        result = cli_runner.invoke(cli, ["todo", "-g"])
        assert result.exit_code == 0, result.output
        assert "General" in result.output and "renew passport" in result.output
        assert "root task" not in result.output and "repo" not in result.output

        result = cli_runner.invoke(cli, ["todo", "-g", "-n", "repo"])
        assert result.exit_code == 2
        assert "can't be combined" in result.output

    def test_files_view(
        self, cli_runner: CliRunner, mock_cli_config: Config, mixed: Path, monkeypatch
    ):
        monkeypatch.chdir(mixed)
        result = cli_runner.invoke(cli, ["todo", "-F", "-e"])
        assert result.exit_code == 0, result.output
        out = result.output
        assert "NO DUE DATE" not in out
        assert out.index("clients/todo.md") < out.index("invoice acme")
        assert out.index("\ntodo.md") < out.index("renew passport")
        assert "o root task" in out

        result = cli_runner.invoke(cli, ["todo", "-F", "-n", "repo", "-n", "work"])
        assert "repo/clients/todo.md" in result.output  # flat list: notebook named
