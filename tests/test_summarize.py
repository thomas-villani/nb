"""Tests for nb summarize."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from click.testing import CliRunner

from nb.cli import cli
from nb.config import Config

# =============================================================================
# Test Fixtures
# =============================================================================


@pytest.fixture
def sample_note_with_frontmatter() -> str:
    """Sample note with frontmatter for testing."""
    return """\
---
date: 2025-11-28
tags:
  - project
  - planning
---

# Project Planning Meeting

We discussed the Q1 roadmap.

## Action Items

- [ ] Create project timeline @due(friday)
- [ ] Review budget estimates @priority(1)
- [x] Send meeting invite

## Decisions

- Use React for frontend
- PostgreSQL for database
"""


@pytest.fixture
def sample_simple_note() -> str:
    """Simple note without frontmatter."""
    return """\
# Quick Notes

Just some random thoughts about the project.
Need to follow up on API design.
"""


# =============================================================================
# resolve_target Tests
# =============================================================================


class TestResolveTarget:
    """Tests for target resolution logic."""

    def test_resolve_no_args_returns_today(self, mock_cli_config: Config, monkeypatch):
        """No args should resolve to today's daily note."""
        from datetime import date

        from nb.core.ai.summarize import resolve_target
        from nb.core.notes import ensure_daily_note

        # Use actual today's date (don't mock) - simpler approach
        today = date.today()

        # Create today's note
        ensure_daily_note(today, mock_cli_config.notes_root)

        target = resolve_target(notes_root=mock_cli_config.notes_root)

        assert target.target_type == "single_note"
        assert len(target.notes) == 1
        assert "today" in target.description

    def test_resolve_no_args_raises_if_no_today_note(self, mock_cli_config: Config):
        """Should raise if today's note doesn't exist."""
        from nb.core.ai.summarize import resolve_target

        with pytest.raises(ValueError, match="No daily note exists for today"):
            resolve_target(notes_root=mock_cli_config.notes_root)

    def test_resolve_yesterday(
        self, mock_cli_config: Config, fixed_today: date, monkeypatch
    ):
        """'yesterday' should resolve to yesterday's note."""
        from nb.core.ai.summarize import resolve_target
        from nb.core.notes import ensure_daily_note

        # Patch date.today in summarize module
        monkeypatch.setattr("nb.core.ai.summarize.date", type(fixed_today))

        yesterday = fixed_today - timedelta(days=1)
        ensure_daily_note(yesterday, mock_cli_config.notes_root)

        target = resolve_target(
            target="yesterday", notes_root=mock_cli_config.notes_root
        )

        assert target.target_type == "single_note"
        assert len(target.notes) == 1
        assert "yesterday" in target.description

    def test_resolve_specific_note_path(
        self, mock_cli_config: Config, sample_simple_note: str
    ):
        """path/note should resolve to specific note."""
        from nb.core.ai.summarize import resolve_target

        # Create a specific note
        note_path = mock_cli_config.notes_root / "work" / "meeting.md"
        note_path.parent.mkdir(parents=True, exist_ok=True)
        note_path.write_text(sample_simple_note, encoding="utf-8")

        target = resolve_target(
            target="work/meeting", notes_root=mock_cli_config.notes_root
        )

        assert target.target_type == "single_note"
        assert len(target.notes) == 1
        assert target.notes[0].path == Path("work/meeting.md")

    def test_resolve_notebook_name(
        self, mock_cli_config: Config, sample_simple_note: str
    ):
        """Notebook name (no /) should resolve to all notes in notebook."""
        from nb.core.ai.summarize import resolve_target

        # Create multiple notes in the notebook
        work_dir = mock_cli_config.notes_root / "work"
        work_dir.mkdir(parents=True, exist_ok=True)
        for i in range(3):
            note_path = work_dir / f"note{i}.md"
            note_path.write_text(sample_simple_note, encoding="utf-8")

        target = resolve_target(target="work", notes_root=mock_cli_config.notes_root)

        assert target.target_type == "notebook"
        assert len(target.notes) == 3
        assert "work notebook" in target.description

    def test_resolve_with_days_filter(
        self,
        mock_cli_config: Config,
        sample_note_with_frontmatter: str,
        cli_runner: CliRunner,
    ):
        """--days should limit to last N days."""
        from nb.core.ai.summarize import resolve_target

        # Create notes with different dates
        for i in range(5):
            note_date = date.today() - timedelta(days=i)
            content = sample_note_with_frontmatter.replace(
                "2025-11-28", note_date.isoformat()
            )
            note_path = mock_cli_config.notes_root / "work" / f"note{i}.md"
            note_path.write_text(content, encoding="utf-8")

        # Index
        cli_runner.invoke(cli, ["index"])

        target = resolve_target(
            target="work", days=3, notes_root=mock_cli_config.notes_root
        )

        assert target.target_type == "notebook"
        assert len(target.notes) <= 3
        assert "last 3 days" in target.description

    def test_resolve_note_not_found(self, mock_cli_config: Config):
        """Should raise if specific note doesn't exist."""
        from nb.core.ai.summarize import resolve_target

        with pytest.raises(ValueError, match="Note not found"):
            resolve_target(
                target="work/nonexistent", notes_root=mock_cli_config.notes_root
            )


# =============================================================================
# Frontmatter Tests
# =============================================================================


class TestFrontmatterUpdate:
    """Tests for frontmatter summary storage."""

    def test_updates_existing_frontmatter(
        self, mock_cli_config: Config, sample_note_with_frontmatter: str
    ):
        """Should update existing frontmatter with summary key."""
        import frontmatter

        from nb.core.ai.summarize import update_note_frontmatter_summary

        note_path = mock_cli_config.notes_root / "work" / "test.md"
        note_path.parent.mkdir(parents=True, exist_ok=True)
        note_path.write_text(sample_note_with_frontmatter, encoding="utf-8")

        summary = "This is a test summary."
        update_note_frontmatter_summary(
            Path("work/test.md"), summary, mock_cli_config.notes_root
        )

        # Verify
        with note_path.open(encoding="utf-8") as f:
            post = frontmatter.load(f)

        assert post.metadata["summary"] == summary
        assert "date" in post.metadata  # Other keys preserved
        assert "tags" in post.metadata

    def test_adds_frontmatter_to_note_without(
        self, mock_cli_config: Config, sample_simple_note: str
    ):
        """Should add frontmatter to note that doesn't have it."""
        import frontmatter

        from nb.core.ai.summarize import update_note_frontmatter_summary

        note_path = mock_cli_config.notes_root / "work" / "simple.md"
        note_path.parent.mkdir(parents=True, exist_ok=True)
        note_path.write_text(sample_simple_note, encoding="utf-8")

        summary = "A brief summary of the note."
        update_note_frontmatter_summary(
            Path("work/simple.md"), summary, mock_cli_config.notes_root
        )

        # Verify
        with note_path.open(encoding="utf-8") as f:
            post = frontmatter.load(f)

        assert post.metadata["summary"] == summary


# =============================================================================
# CLI Command Tests
# =============================================================================


class TestSummarizeCommand:
    """Tests for nb summarize CLI command."""

    def test_summarize_help(self, cli_runner: CliRunner):
        """Test summarize command shows help."""
        result = cli_runner.invoke(cli, ["summarize", "--help"])

        assert result.exit_code == 0
        assert "Summarize notes with AI" in result.output
        assert "--notebook" in result.output
        assert "--front-matter" in result.output

    def test_summarize_no_note_error(
        self, cli_runner: CliRunner, mock_cli_config: Config
    ):
        """Should show error when no daily note exists."""
        result = cli_runner.invoke(cli, ["summarize"])

        assert result.exit_code == 1
        assert "No daily note exists for today" in result.output

    @patch("nb.core.ai.summarize.get_llm_client")
    def test_summarize_single_note(
        self,
        mock_get_client,
        cli_runner: CliRunner,
        mock_cli_config: Config,
        sample_note_with_frontmatter: str,
    ):
        """Test summarizing a single note."""
        # Create note
        note_path = mock_cli_config.notes_root / "work" / "meeting.md"
        note_path.parent.mkdir(parents=True, exist_ok=True)
        note_path.write_text(sample_note_with_frontmatter, encoding="utf-8")

        # Mock LLM response
        mock_client = MagicMock()
        mock_response = MagicMock()
        mock_response.content = "This is a summary of the meeting notes."
        mock_response.input_tokens = 100
        mock_response.output_tokens = 50
        mock_client.complete.return_value = mock_response
        mock_get_client.return_value = mock_client

        result = cli_runner.invoke(cli, ["summarize", "work/meeting", "--no-stream"])

        assert result.exit_code == 0
        assert "Summary:" in result.output
        mock_client.complete.assert_called_once()


# =============================================================================
# Save to Note Tests
# =============================================================================


class TestAppendSummaryToNote:
    """Tests for saving summary to a note."""

    def test_append_to_existing_note(
        self, mock_cli_config: Config, sample_simple_note: str
    ):
        """Should append summary to existing note."""
        from nb.core.ai.summarize import append_summary_to_note

        note_path = mock_cli_config.notes_root / "work" / "target.md"
        note_path.parent.mkdir(parents=True, exist_ok=True)
        note_path.write_text(sample_simple_note, encoding="utf-8")

        result_path = append_summary_to_note(
            summary="This is the summary.",
            target_description="work notebook",
            note_path=Path("work/target.md"),
            notes_root=mock_cli_config.notes_root,
        )

        assert result_path == note_path
        content = note_path.read_text(encoding="utf-8")
        assert "## Summary: work notebook" in content
        assert "This is the summary." in content

    def test_append_creates_note_if_missing(self, mock_cli_config: Config):
        """Should create note if it doesn't exist."""
        from nb.core.ai.summarize import append_summary_to_note

        result_path = append_summary_to_note(
            summary="New summary.",
            target_description="test",
            note_path=Path("work/new-note.md"),
            notes_root=mock_cli_config.notes_root,
        )

        assert result_path.exists()
        content = result_path.read_text(encoding="utf-8")
        assert "New summary." in content

    def test_append_to_today_note(
        self, mock_cli_config: Config, fixed_today: date, monkeypatch
    ):
        """Should append to today's daily note when note_path is None."""
        from nb.core.ai.summarize import append_summary_to_note
        from nb.core.notes import ensure_daily_note

        # Patch date.today in summarize module
        monkeypatch.setattr("nb.core.ai.summarize.date", type(fixed_today))

        ensure_daily_note(fixed_today, mock_cli_config.notes_root)

        result_path = append_summary_to_note(
            summary="Today's summary.",
            target_description="daily summary",
            note_path=None,
            notes_root=mock_cli_config.notes_root,
        )

        assert result_path.exists()
        content = result_path.read_text(encoding="utf-8")
        assert "Today's summary." in content


# =============================================================================
# Map-Reduce Tests
# =============================================================================


# =============================================================================
# Fitting notes into one request
# =============================================================================


def _src(name: str, size: int, day: int | None = None):
    from nb.core.ai.summarize import NoteSource

    return NoteSource(
        path=Path(f"work/{name}.md"),
        title=name,
        content="\n".join(["line " + "x" * 60] * (size // 66 + 1))[:size],
        date=date(2026, 1, day) if day else None,
        notebook="work",
    )


class TestFitNotes:
    def test_excerpt_keeps_beginning_and_end(self):
        from nb.core.ai.summarize import excerpt

        text = "START\n" + "middle line\n" * 2000 + "END\n"
        out = excerpt(text, 1000)
        assert out.startswith("START")
        assert out.rstrip().endswith("END")
        assert "characters omitted" in out
        assert len(out) < 1100

    def test_excerpt_short_text_unchanged(self):
        from nb.core.ai.summarize import excerpt

        assert excerpt("short", 100) == "short"

    def test_everything_fits(self):
        from nb.core.ai.summarize import fit_notes

        notes = [_src("a", 500), _src("b", 800)]
        fitted, trimmed, dropped = fit_notes(notes, budget=10_000)
        assert (trimmed, dropped) == (0, 0)
        assert [n.content for n in fitted] == [n.content for n in notes]

    def test_only_long_notes_trimmed(self):
        from nb.core.ai.summarize import fit_notes

        notes = [_src("short1", 2_000), _src("long", 50_000), _src("short2", 2_000)]
        fitted, trimmed, dropped = fit_notes(
            notes, budget=20_000, per_note_max=40_000, per_note_min=1_000
        )
        assert (trimmed, dropped) == (1, 0)
        assert fitted[0].content == notes[0].content
        assert fitted[2].content == notes[2].content
        assert "characters omitted" in fitted[1].content
        assert sum(len(n.content) for n in fitted) <= 20_000 + 200  # marker slack

    def test_per_note_cap_applies_even_when_budget_allows(self):
        from nb.core.ai.summarize import fit_notes

        fitted, trimmed, _ = fit_notes(
            [_src("huge", 100_000)], budget=1_000_000, per_note_max=10_000
        )
        assert trimmed == 1 and len(fitted[0].content) < 10_200

    def test_drops_oldest_when_nothing_else_works(self):
        from nb.core.ai.summarize import fit_notes

        notes = [_src(f"n{i}", 5_000, day=i + 1) for i in range(10)]  # oldest first
        fitted, _, dropped = fit_notes(notes, budget=5_000, per_note_min=1_000)
        assert dropped == 5
        assert [n.title for n in fitted] == [f"n{i}" for i in range(5, 10)]


class TestNotebookSummary:
    @patch("nb.core.ai.summarize.get_llm_client")
    def test_one_request_with_all_notes_and_members(
        self,
        mock_get_client,
        cli_runner: CliRunner,
        mock_cli_config: Config,
        tmp_path: Path,
    ):
        work = mock_cli_config.notes_root / "work"
        (work / "alpha.md").write_text("# Alpha\n\nquokka plan\n", encoding="utf-8")
        (work / "sub").mkdir()
        (work / "sub" / "beta.md").write_text(
            "# Beta\n\nwombat notes\n", encoding="utf-8"
        )
        member = tmp_path / "member.md"
        member.write_text("# Member\n\nplatypus spec\n", encoding="utf-8")
        assert cli_runner.invoke(cli, ["add", str(member), "-n", "work"]).exit_code == 0

        mock_client = MagicMock()
        mock_client.complete.return_value = MagicMock(
            content="All three.", input_tokens=10, output_tokens=5
        )
        mock_get_client.return_value = mock_client

        result = cli_runner.invoke(cli, ["summarize", "work", "--no-stream"])
        assert result.exit_code == 0, result.output
        assert "3 note(s)" in result.output
        mock_client.complete.assert_called_once()
        prompt = mock_client.complete.call_args.kwargs["messages"][0].content
        for word in ("quokka", "wombat", "platypus"):
            assert word in prompt

    @patch("nb.core.ai.summarize.get_llm_client")
    def test_streams_by_default(
        self, mock_get_client, cli_runner: CliRunner, mock_cli_config: Config
    ):
        from nb.core.llm import StreamChunk

        (mock_cli_config.notes_root / "work" / "a.md").write_text(
            "# A\n", encoding="utf-8"
        )
        mock_client = MagicMock()
        mock_client.complete_stream.return_value = iter(
            [
                StreamChunk(content="Streamed "),
                StreamChunk(content="summary."),
                StreamChunk(content="", is_final=True, input_tokens=7, output_tokens=3),
            ]
        )
        mock_get_client.return_value = mock_client
        result = cli_runner.invoke(cli, ["summarize", "work"])
        assert result.exit_code == 0, result.output
        assert "Streamed summary." in result.output
        assert "Tokens: 7 in, 3 out" in result.output

    def test_front_matter_needs_single_note(
        self, cli_runner: CliRunner, mock_cli_config: Config
    ):
        work = mock_cli_config.notes_root / "work"
        (work / "a.md").write_text("# A\n", encoding="utf-8")
        (work / "b.md").write_text("# B\n", encoding="utf-8")
        result = cli_runner.invoke(cli, ["summarize", "work", "--front-matter"])
        assert result.exit_code == 1
        assert "single note" in result.output

    def test_tldr_is_gone(self, cli_runner: CliRunner, mock_cli_config: Config):
        result = cli_runner.invoke(cli, ["tldr"])
        assert result.exit_code != 0
