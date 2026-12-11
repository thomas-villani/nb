"""Tests for nb.core.notes module."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from nb.core.notes import (
    create_note,
    get_note,
    get_notebook_for_path,
    list_notes,
)


class TestCreateNote:
    """Tests for create_note function."""

    def test_creates_note_with_template(self, mock_config):
        notes_root = mock_config.notes_root

        path = create_note(
            Path("projects/myproject/ideas.md"),
            title="Project Ideas",
            dt=date(2025, 11, 26),
            tags=["brainstorm"],
            notes_root=notes_root,
        )

        assert path.exists()
        content = path.read_text()
        assert "# Project Ideas" in content
        assert "brainstorm" in content
        assert "date:" in content

    def test_adds_md_extension(self, mock_config):
        notes_root = mock_config.notes_root

        path = create_note(
            Path("projects/test-note"),  # No extension
            title="Test",
            notes_root=notes_root,
        )

        assert path.suffix == ".md"

    def test_raises_if_exists(self, mock_config):
        notes_root = mock_config.notes_root

        # Create first note
        create_note(Path("test.md"), notes_root=notes_root)

        # Try to create again
        with pytest.raises(FileExistsError):
            create_note(Path("test.md"), notes_root=notes_root)

    def test_creates_parent_directories(self, mock_config):
        notes_root = mock_config.notes_root

        path = create_note(
            Path("deep/nested/path/note.md"),
            notes_root=notes_root,
        )

        assert path.exists()
        assert (notes_root / "deep" / "nested" / "path").is_dir()


class TestGetNote:
    """Tests for get_note function."""

    def test_parses_note_with_frontmatter(
        self, mock_config, create_note, sample_note_content
    ):
        notes_root = mock_config.notes_root

        # Create a note with frontmatter
        note_path = create_note("projects", "test.md", sample_note_content)

        note = get_note(note_path, notes_root)

        assert note is not None
        assert note.title == "Team Standup"
        assert note.date == date(2025, 11, 26)
        assert "meeting" in note.tags
        assert "project" in note.tags
        assert note.notebook == "projects"

    def test_extracts_wiki_links(self, mock_config, create_note):
        notes_root = mock_config.notes_root

        content = """\
---
date: 2025-11-26
---

See [[other-note]] and [[path/to/note|Display Text]].
"""
        note_path = create_note("projects", "test.md", content)

        note = get_note(note_path, notes_root)

        assert "other-note" in note.links
        assert "path/to/note" in note.links

    def test_returns_none_for_missing_file(self, mock_config):
        notes_root = mock_config.notes_root

        note = get_note(Path("nonexistent.md"), notes_root)

        assert note is None

    def test_relative_path(self, mock_config, create_note):
        notes_root = mock_config.notes_root

        content = "---\ndate: 2025-11-26\n---\n# Test\n"
        create_note("projects", "test.md", content)

        note = get_note(Path("projects/test.md"), notes_root)

        assert note is not None
        assert note.path == Path("projects/test.md")


class TestGetNotebookForPath:
    """Tests for get_notebook_for_path function."""

    def test_extracts_notebook_name(self):
        assert get_notebook_for_path(Path("daily/2025/file.md")) == "daily"
        assert get_notebook_for_path(Path("projects/subdir/note.md")) == "projects"
        assert get_notebook_for_path(Path("work/task.md")) == "work"

    def test_no_notebook_for_root_file(self):
        assert get_notebook_for_path(Path("standalone.md")) == ""


class TestListNotes:
    """Tests for list_notes function."""

    def test_lists_all_notes(self, mock_config, create_note):
        notes_root = mock_config.notes_root

        create_note("projects", "note1.md", "# Note 1\n")
        create_note("projects", "note2.md", "# Note 2\n")
        create_note("work", "task.md", "# Task\n")

        notes = list_notes(notes_root=notes_root)

        assert len(notes) >= 3
        note_names = [n.name for n in notes]
        assert "note1.md" in note_names
        assert "note2.md" in note_names
        assert "task.md" in note_names

    def test_filters_by_notebook(self, mock_config, create_note):
        notes_root = mock_config.notes_root

        create_note("projects", "note1.md", "# Note 1\n")
        create_note("work", "task.md", "# Task\n")

        notes = list_notes(notebook="projects", notes_root=notes_root)

        assert len(notes) == 1
        assert notes[0].name == "note1.md"

    def test_ignores_hidden_directories(self, mock_config, create_note):
        notes_root = mock_config.notes_root

        create_note("projects", "visible.md", "# Visible\n")

        # Create a hidden directory with a note
        hidden_dir = notes_root / ".hidden"
        hidden_dir.mkdir()
        (hidden_dir / "hidden.md").write_text("# Hidden\n")

        notes = list_notes(notes_root=notes_root)

        note_names = [n.name for n in notes]
        assert "visible.md" in note_names
        assert "hidden.md" not in note_names

    def test_empty_notebook(self, mock_config):
        notes_root = mock_config.notes_root

        notes = list_notes(notebook="empty", notes_root=notes_root)

        assert notes == []


class TestSyncNoteAfterEdit:
    """Tests for sync_note_after_edit (the post-editor re-index)."""

    def test_reindex_failure_does_not_raise(self, mock_config, monkeypatch, capsys):
        """A failed re-index must not look like a lost edit - the file is already saved."""
        from nb.core import notes as notes_mod

        path = create_note(Path("projects/edited.md"), title="Edited")

        def boom(*args, **kwargs):
            raise ModuleNotFoundError("No module named 'nb.core.attachments'")

        monkeypatch.setattr(notes_mod, "_reindex_note_after_edit", boom)

        notes_mod.sync_note_after_edit(path, mock_config.notes_root, mtime_before=None)

        err = capsys.readouterr().err
        assert "failed" in err
        assert "nb index" in err

    def test_skips_when_file_unchanged(self, mock_config, monkeypatch):
        from nb.core import notes as notes_mod

        path = create_note(Path("projects/untouched.md"), title="Untouched")
        called = []
        monkeypatch.setattr(
            notes_mod, "_reindex_note_after_edit", lambda *a, **k: called.append(a)
        )

        notes_mod.sync_note_after_edit(
            path, mock_config.notes_root, mtime_before=path.stat().st_mtime
        )

        assert called == []

    def test_reindexes_when_file_changed(self, mock_config, monkeypatch):
        from nb.core import notes as notes_mod

        path = create_note(Path("projects/changed.md"), title="Changed")
        called = []
        monkeypatch.setattr(
            notes_mod, "_reindex_note_after_edit", lambda *a, **k: called.append(a)
        )

        notes_mod.sync_note_after_edit(
            path, mock_config.notes_root, mtime_before=path.stat().st_mtime - 10
        )

        assert len(called) == 1

    def test_resolves_relative_due_on_lines_typed_in_the_editor(
        self, mock_config, fixed_today
    ):
        from nb.core import notes as notes_mod

        path = create_note(Path("projects/due.md"), title="Due")
        before = path.read_text(encoding="utf-8") + "- [ ] Old one @due(friday)\n"
        path.write_bytes(
            (
                before
                + "- [ ] Make account @due(today)\r\n"
                + "plain text @due(today)\n"
                + "```\n- [ ] in code @due(today)\n```\n"
            ).encode("utf-8")
        )

        notes_mod.sync_note_after_edit(path, mock_config.notes_root, None, before)

        after = path.read_bytes().decode("utf-8")
        assert "- [ ] Make account @due(2025-11-28)\r\n" in after
        assert (
            "- [ ] Old one @due(friday)\n" in after
        )  # there before the session: not ours to date
        assert "plain text @due(today)\n" in after
        assert "- [ ] in code @due(today)\n" in after

    def test_leaves_file_alone_without_a_snapshot(self, mock_config, fixed_today):
        from nb.core import notes as notes_mod

        path = create_note(Path("projects/nosnap.md"), title="No snapshot")
        with path.open("a", encoding="utf-8") as f:
            f.write("- [ ] Thing @due(today)\n")
        text = path.read_text(encoding="utf-8")

        notes_mod.sync_note_after_edit(path, mock_config.notes_root, None)

        assert path.read_text(encoding="utf-8") == text
