"""`nb open` and `nb last` follow the working directory's notebook."""

from __future__ import annotations

import os
import time

from click.testing import CliRunner

from nb.cli import cli
from nb.config import Config, NotebookConfig


def _external_notebook(config: Config, tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    config.notebooks.append(NotebookConfig(name="repo", path=repo))
    return repo


def test_open_finds_note_in_cwd_notebook(
    cli_runner: CliRunner, mock_cli_config: Config, tmp_path, monkeypatch
):
    repo = _external_notebook(mock_cli_config, tmp_path)
    (repo / "ideas.md").write_text("# Ideas\n\nrepo idea\n", encoding="utf-8")
    monkeypatch.chdir(repo)

    result = cli_runner.invoke(cli, ["-s", "open", "ideas"])
    assert result.exit_code == 0, result.output
    assert "repo idea" in result.output
    assert "No note found" not in result.output


def test_open_prefers_cwd_notebook_over_notes_root(
    cli_runner: CliRunner, mock_cli_config: Config, tmp_path, monkeypatch
):
    repo = _external_notebook(mock_cli_config, tmp_path)
    (repo / "ideas.md").write_text("repo version\n", encoding="utf-8")
    (mock_cli_config.notes_root / "work" / "ideas.md").write_text(
        "work version\n", encoding="utf-8"
    )
    monkeypatch.chdir(repo)

    result = cli_runner.invoke(cli, ["-s", "open", "ideas"])
    assert result.exit_code == 0, result.output
    assert "repo version" in result.output


def test_open_falls_back_outside_the_cwd_notebook(
    cli_runner: CliRunner, mock_cli_config: Config, tmp_path, monkeypatch
):
    repo = _external_notebook(mock_cli_config, tmp_path)
    (mock_cli_config.notes_root / "work" / "plans.md").write_text(
        "work plans\n", encoding="utf-8"
    )
    monkeypatch.chdir(repo)

    result = cli_runner.invoke(cli, ["-s", "open", "plans"])
    assert result.exit_code == 0, result.output
    assert "work plans" in result.output


def test_last_is_scoped_to_cwd_notebook(
    cli_runner: CliRunner, mock_cli_config: Config, tmp_path, monkeypatch
):
    repo = _external_notebook(mock_cli_config, tmp_path)
    mine = repo / "mine.md"
    mine.write_text("in the repo\n", encoding="utf-8")
    other = mock_cli_config.notes_root / "work" / "newer.md"
    other.write_text("elsewhere\n", encoding="utf-8")
    now = time.time()
    os.utime(mine, (now - 60, now - 60))
    os.utime(other, (now, now))

    from nb.index.scanner import index_all_notes

    index_all_notes()
    monkeypatch.chdir(repo)

    # Created after the last index run: `nb last` reindexes the notebook first
    result = cli_runner.invoke(cli, ["-s", "last"])
    assert result.exit_code == 0, result.output
    assert "in the repo" in result.output

    result = cli_runner.invoke(cli, ["-s", "last", "--all"])
    assert result.exit_code == 0, result.output
    assert "elsewhere" in result.output


def test_history_is_scoped_to_cwd_notebook(
    cli_runner: CliRunner, mock_cli_config: Config, tmp_path, monkeypatch
):
    repo = _external_notebook(mock_cli_config, tmp_path)
    (repo / "repo-note.md").write_text("in the repo\n", encoding="utf-8")
    (mock_cli_config.notes_root / "work" / "work-note.md").write_text(
        "elsewhere\n", encoding="utf-8"
    )
    from nb.index.scanner import index_all_notes

    index_all_notes()
    monkeypatch.chdir(repo)

    result = cli_runner.invoke(cli, ["history"])
    assert result.exit_code == 0, result.output
    assert "repo-note" in result.output
    assert "work-note" not in result.output

    result = cli_runner.invoke(cli, ["history", "--all"])
    assert result.exit_code == 0, result.output
    assert "repo-note" in result.output and "work-note" in result.output


def test_retired_commands_are_gone(cli_runner: CliRunner):
    for name in ("links", "backlinks", "stream", "git", "cp", "yesterday"):
        result = cli_runner.invoke(cli, [name])
        assert result.exit_code != 0
        assert "No such command" in result.output


def test_retired_todo_subcommands_are_gone(cli_runner: CliRunner):
    for sub in ("review", "cp", "all-done", "completed"):
        result = cli_runner.invoke(cli, ["todo", sub])
        assert result.exit_code != 0
        assert "No such command" in result.output


def test_show_is_open_dash_s(cli_runner: CliRunner, mock_cli_config: Config):
    (mock_cli_config.notes_root / "work" / "plan.md").write_text(
        "the plan\n", encoding="utf-8"
    )
    result = cli_runner.invoke(cli, ["show", "plan"])
    assert result.exit_code == 0, result.output
    assert "the plan" in result.output


def test_serve_is_gone(cli_runner: CliRunner):
    result = cli_runner.invoke(cli, ["serve"])
    assert result.exit_code != 0
