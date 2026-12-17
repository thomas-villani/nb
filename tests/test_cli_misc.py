"""CLI tests for misc commands (tags, stats, attachments)."""

from __future__ import annotations

from click.testing import CliRunner

from nb.cli import cli
from nb.config import Config


class TestTagsCommand:
    """Tests for 'nb tags' command."""

    def test_tags_empty(self, cli_runner: CliRunner, mock_cli_config: Config):
        """Test tags when no tags exist."""
        result = cli_runner.invoke(cli, ["tags"])
        assert result.exit_code == 0
        assert "No tags" in result.output

    def test_tags_shows_tags(self, cli_runner: CliRunner, mock_cli_config: Config):
        """Test tags command shows existing tags."""
        (mock_cli_config.notes_root / "projects" / "tagged.md").write_text(
            "# Tagged\n- [ ] Task 1 #work\n- [ ] Task 2 #work #urgent\n"
        )
        cli_runner.invoke(cli, ["index"])

        result = cli_runner.invoke(cli, ["tags"])
        assert result.exit_code == 0
        assert "work" in result.output

    def test_tags_sort_alpha(self, cli_runner: CliRunner, mock_cli_config: Config):
        """Test tags sorted alphabetically."""
        (mock_cli_config.notes_root / "projects" / "multi.md").write_text(
            "# Multi\n- [ ] A #zebra\n- [ ] B #alpha\n- [ ] C #middle\n"
        )
        cli_runner.invoke(cli, ["index"])

        result = cli_runner.invoke(cli, ["tags", "--sort", "alpha"])
        assert result.exit_code == 0

    def test_tags_with_sources(self, cli_runner: CliRunner, mock_cli_config: Config):
        """Test tags with --sources shows note info."""
        (mock_cli_config.notes_root / "projects" / "src.md").write_text(
            "# Source\n- [ ] Task #tracked\n"
        )
        cli_runner.invoke(cli, ["index"])

        result = cli_runner.invoke(cli, ["tags", "-s"])
        assert result.exit_code == 0
        assert "tracked" in result.output

    def test_tags_with_limit(self, cli_runner: CliRunner, mock_cli_config: Config):
        """Test tags with --limit."""
        (mock_cli_config.notes_root / "projects" / "many.md").write_text(
            "# Many\n" + "\n".join([f"- [ ] Task {i} #tag{i}" for i in range(10)])
        )
        cli_runner.invoke(cli, ["index"])

        result = cli_runner.invoke(cli, ["tags", "-l", "3"])
        assert result.exit_code == 0

    def test_tags_filter_by_notebook(
        self, cli_runner: CliRunner, mock_cli_config: Config
    ):
        """Test tags filtered by notebook."""
        (mock_cli_config.notes_root / "projects" / "p.md").write_text(
            "# P\n- [ ] Task #project\n"
        )
        (mock_cli_config.notes_root / "work" / "w.md").write_text(
            "# W\n- [ ] Task #worktag\n"
        )
        cli_runner.invoke(cli, ["index"])

        result = cli_runner.invoke(cli, ["tags", "-n", "projects"])
        assert result.exit_code == 0
