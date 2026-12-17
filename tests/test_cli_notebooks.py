"""CLI tests for notebook commands."""

from __future__ import annotations

from click.testing import CliRunner

from nb.cli import cli
from nb.config import Config


def _register(name: str) -> None:
    from nb.config import add_notebook

    add_notebook(name)


class TestNotebooksList:
    """Tests for 'nb notebooks' list command."""

    def test_notebooks_list(self, cli_runner: CliRunner, mock_cli_config: Config):
        """Test listing all notebooks."""
        result = cli_runner.invoke(cli, ["notebooks"])
        assert result.exit_code == 0
        assert "daily" in result.output
        assert "projects" in result.output
        assert "work" in result.output

    def test_notebooks_list_verbose(
        self, cli_runner: CliRunner, mock_cli_config: Config, indexed_note
    ):
        """Test verbose notebook listing with counts."""
        indexed_note("projects", "note1.md", "# Note 1\n")
        indexed_note("projects", "note2.md", "# Note 2\n")

        result = cli_runner.invoke(cli, ["notebooks", "-v"])
        assert result.exit_code == 0
        assert "Notebook" in result.output

    def test_notebooks_alias(self, cli_runner: CliRunner, mock_cli_config: Config):
        """Test 'nbs' alias."""
        result = cli_runner.invoke(cli, ["nbs"])
        assert result.exit_code == 0
        assert "daily" in result.output


class TestNotebooksRemove:
    """Tests for 'nb notebooks forget' command."""

    def test_remove_notebook_with_force(
        self, cli_runner: CliRunner, mock_cli_config: Config
    ):
        """Test removing a notebook with -f flag."""
        _register("removeme")

        result = cli_runner.invoke(cli, ["notebooks", "forget", "removeme", "-f"])
        assert result.exit_code == 0
        assert "Forgot" in result.output

    def test_remove_notebook_with_confirmation(
        self, cli_runner: CliRunner, mock_cli_config: Config
    ):
        """Test removing a notebook with confirmation."""
        _register("confirm")

        # Cancel removal
        result = cli_runner.invoke(cli, ["notebooks", "forget", "confirm"], input="n\n")
        assert "Cancelled" in result.output

    def test_remove_nonexistent_notebook(
        self, cli_runner: CliRunner, mock_cli_config: Config
    ):
        """Test removing a notebook that doesn't exist."""
        result = cli_runner.invoke(cli, ["notebooks", "forget", "nonexistent", "-f"])
        assert result.exit_code == 1
        assert "not found" in result.output.lower()

    def test_remove_preserves_files(
        self, cli_runner: CliRunner, mock_cli_config: Config
    ):
        """Test that removing a notebook preserves the files."""
        _register("preserve")
        note_path = mock_cli_config.notes_root / "preserve" / "note.md"
        note_path.write_text("# Preserved Note\n")

        cli_runner.invoke(cli, ["notebooks", "forget", "preserve", "-y"])

        # Files should still exist
        assert note_path.exists()


def test_create_and_merge_are_gone(cli_runner: CliRunner, mock_cli_config: Config):
    """`nb init` replaces `notebooks create`; `merge` was cut."""
    for sub in ("create", "merge", "list", "remove"):
        result = cli_runner.invoke(cli, ["notebooks", sub, "x"])
        assert result.exit_code != 0
        assert "No such command" in result.output
