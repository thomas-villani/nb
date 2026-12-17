"""Tests for the SQLite FTS5 search backend (nb/index/search.py)."""

from __future__ import annotations

from pathlib import Path

import pytest

from nb.index.db import get_db
from nb.index.scanner import index_note, remove_deleted_notes
from nb.index.search import build_match_query, get_search


class TestBuildMatchQuery:
    def test_words_are_quoted_and_joined(self):
        assert build_match_query("foo bar") == '"foo" AND "bar"'

    def test_or_operator(self):
        assert build_match_query("foo bar", "OR") == '"foo" OR "bar"'

    def test_phrase_kept_together(self):
        assert (
            build_match_query('"design review" notes') == '"design review" AND "notes"'
        )

    def test_prefix_kept(self):
        assert build_match_query("meet*") == '"meet"*'

    def test_operator_words_are_literal(self):
        # Bare FTS5 operators must not leak into the MATCH expression.
        assert build_match_query("cats or dogs") == '"cats" AND "or" AND "dogs"'

    def test_no_tokens(self):
        assert build_match_query("  !!! ()  ") is None


@pytest.fixture
def notes(mock_cli_config):
    root: Path = mock_cli_config.notes_root

    def write(rel: str, content: str) -> Path:
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        index_note(path, root)
        return path

    return write


class TestNoteSearch:
    def test_ranks_title_matches_higher(self, notes):
        notes("projects/body.md", "# Misc\n\nwe talked about the tomato trellis once")
        notes("projects/title.md", "# Tomato Trellis\n\nbuild notes")

        results = get_search().search("tomato trellis")
        assert [Path(r.path).name for r in results][:2] == ["title.md", "body.md"]

    def test_falls_back_to_any_word(self, notes):
        notes("projects/a.md", "# A\n\nonly apples here")

        results = get_search().search("apples zebra")
        assert [Path(r.path).name for r in results] == ["a.md"]

    def test_stemming(self, notes):
        notes("projects/run.md", "# Log\n\nI was running all day")

        assert get_search().search("runs")

    def test_snippet_contains_match(self, notes):
        notes("projects/s.md", "# S\n\n" + "filler " * 50 + "needle " + "filler " * 50)

        (result,) = get_search().search("needle")
        assert "needle" in result.snippet

    def test_notebook_and_tag_filters(self, notes):
        notes("projects/p.md", "---\ntags: [garden]\n---\n# P\n\nshared word")
        notes("work/w.md", "# W\n\nshared word")

        by_nb = get_search().search("shared", filters={"notebook": "work"})
        assert [Path(r.path).name for r in by_nb] == ["w.md"]

        by_tag = get_search().search(
            "shared", filters={"tags": {"$contains": "garden"}}
        )
        assert [Path(r.path).name for r in by_tag] == ["p.md"]
        assert by_tag[0].tags == ["garden"]

    def test_reindex_replaces_old_content(self, notes):
        path = notes("projects/r.md", "# R\n\noldword")
        notes("projects/r.md", "# R\n\nnewword")

        search = get_search()
        assert search.search("oldword") == []
        assert len(search.search("newword")) == 1
        # INSERT OR REPLACE must not leave a stale FTS row behind (recursive_triggers).
        count = get_db().fetchone(
            "SELECT count(*) AS n FROM notes_fts WHERE notes_fts MATCH 'oldword'"
        )
        assert count["n"] == 0
        assert path.exists()

    def test_deleted_note_leaves_index(self, notes, mock_cli_config):
        path = notes("projects/gone.md", "# Gone\n\nephemeral")
        path.unlink()
        remove_deleted_notes()

        assert get_search().search("ephemeral") == []
