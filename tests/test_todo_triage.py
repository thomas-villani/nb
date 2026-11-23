"""`nb todo triage`: move / done / delete / skip over the general list."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from nb.cli import cli
from nb.config import Config, NotebookConfig


@pytest.fixture
def general(mock_cli_config: Config, tmp_path) -> Path:
    repo = tmp_path / "repo"
    (repo / "clients").mkdir(parents=True)
    mock_cli_config.notebooks.append(NotebookConfig(name="repo", path=repo))
    inbox = mock_cli_config.notes_root / "todo.md"
    inbox.write_text(
        "# Todo\n\n- [ ] file me\n- [ ] finish me\n- [ ] drop me\n- [ ] later\n",
        encoding="utf-8",
    )
    return inbox


def test_triage_each_action(
    cli_runner: CliRunner, mock_cli_config: Config, general: Path, tmp_path
):
    # file me -> m repo/clients; finish me -> d; drop me -> x; later -> s
    result = cli_runner.invoke(
        cli, ["todo", "triage"], input="m\nrepo/clients\nd\nx\ns\n"
    )
    assert result.exit_code == 0, result.output
    assert "Triaged 3, skipped 1" in result.output

    text = general.read_text(encoding="utf-8")
    assert "file me" not in text and "drop me" not in text
    assert "- [x] finish me" in text
    assert "- [ ] later" in text
    moved = (tmp_path / "repo" / "clients" / "todo.md").read_text(encoding="utf-8")
    assert "- [ ] file me" in moved


def test_triage_quit_and_new_section_confirmation(
    cli_runner: CliRunner, mock_cli_config: Config, general: Path, tmp_path
):
    # move to a section that doesn't exist: decline, go back (empty), then quit
    result = cli_runner.invoke(
        cli, ["todo", "triage"], input="m\nrepo/newsec\nn\n\nq\n"
    )
    assert result.exit_code == 0, result.output
    assert "not a section of repo yet" in result.output
    assert not (tmp_path / "repo" / "newsec").exists()
    assert "Triaged 0" in result.output


def test_triage_defaults_destination_to_cwd_notebook(
    cli_runner: CliRunner, mock_cli_config: Config, general: Path, tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path / "repo" / "clients")
    result = cli_runner.invoke(cli, ["todo", "triage"], input="m\n\nq\n")
    assert result.exit_code == 0, result.output
    assert "file me" in (tmp_path / "repo" / "clients" / "todo.md").read_text(
        encoding="utf-8"
    )


def test_triage_empty(cli_runner: CliRunner, mock_cli_config: Config):
    result = cli_runner.invoke(cli, ["todo", "triage"])
    assert result.exit_code == 0, result.output
    assert "Nothing to triage" in result.output


def test_triage_marks_in_progress(
    cli_runner: CliRunner, mock_cli_config: Config, general: Path
):
    # file me -> p (stays, moves on); finish me -> q
    result = cli_runner.invoke(cli, ["todo", "triage"], input="p\nq\n")
    assert result.exit_code == 0, result.output
    assert "In progress" in result.output and "Triaged 1" in result.output
    assert "finish me" in result.output  # went on to the next item
    text = general.read_text(encoding="utf-8")
    assert "- [^] file me" in text and "- [ ] finish me" in text
