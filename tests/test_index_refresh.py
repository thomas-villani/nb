"""Incremental refresh: stat-first change detection, scoped scans, search freshness."""

from __future__ import annotations

import os

from click.testing import CliRunner

from nb.cli import cli
from nb.config import Config, NotebookConfig
from nb.index.db import get_db
from nb.index.scanner import _native_files, index_all_notes, needs_reindex


def test_unchanged_mtime_skips_hashing(mock_config: Config, monkeypatch):
    note = mock_config.notes_root / "work" / "a.md"
    note.write_text("# A\n", encoding="utf-8")
    index_all_notes()

    def boom(_path):
        raise AssertionError("hashed an unchanged file")

    monkeypatch.setattr("nb.index.scanner.get_file_hash", boom)
    assert needs_reindex(note) is False


def test_touched_but_identical_is_not_reindexed(mock_config: Config):
    note = mock_config.notes_root / "work" / "a.md"
    note.write_text("# A\n", encoding="utf-8")
    index_all_notes()
    st = note.stat()
    os.utime(note, (st.st_atime, st.st_mtime + 10))
    assert needs_reindex(note) is False


def test_edit_is_detected(mock_config: Config):
    note = mock_config.notes_root / "work" / "a.md"
    note.write_text("# A\n", encoding="utf-8")
    index_all_notes()
    st = note.stat()
    note.write_text("# A\n\nmore\n", encoding="utf-8")
    os.utime(note, (st.st_atime, st.st_mtime + 10))
    assert needs_reindex(note) is True


def test_scoped_files_exclude_nested_notebooks(mock_config: Config):
    root = mock_config.notes_root / "work"
    (root / "a.md").write_text("a", encoding="utf-8")
    inner = root / "inner"
    inner.mkdir()
    (inner / "b.md").write_text("b", encoding="utf-8")
    (root / "plain").mkdir()
    (root / "plain" / "c.md").write_text("c", encoding="utf-8")
    mock_config.notebooks.append(NotebookConfig(name="inner", path=inner))

    names = {p.name for p in _native_files(mock_config, mock_config.notes_root, "work")}
    assert names == {"a.md", "c.md"}
    inner_names = {
        p.name for p in _native_files(mock_config, mock_config.notes_root, "inner")
    }
    assert inner_names == {"b.md"}


def test_scoped_files_respect_notes_root_ignores(mock_config: Config):
    (mock_config.notes_root / ".nbignore").write_text(
        "work/drafts/\n", encoding="utf-8"
    )
    root = mock_config.notes_root / "work"
    (root / "drafts").mkdir()
    (root / "drafts" / "x.md").write_text("x", encoding="utf-8")
    (root / "kept.md").write_text("k", encoding="utf-8")

    scoped = {
        p.name for p in _native_files(mock_config, mock_config.notes_root, "work")
    }
    assert "x.md" not in scoped and "kept.md" in scoped


def test_search_sees_edits_made_outside_nb(
    cli_runner: CliRunner, mock_cli_config: Config, monkeypatch
):
    note = mock_cli_config.notes_root / "work" / "a.md"
    note.write_text("# A\n", encoding="utf-8")
    index_all_notes()
    st = note.stat()
    note.write_text("# A\n\nquokkasaurus\n", encoding="utf-8")
    os.utime(note, (st.st_atime, st.st_mtime + 10))

    monkeypatch.chdir(mock_cli_config.notes_root / "work")
    result = cli_runner.invoke(cli, ["search", "quokkasaurus"])
    assert result.exit_code == 0, result.output
    assert "Found 1 results" in result.output


def test_list_last_and_history_fill_an_empty_index(
    cli_runner: CliRunner, mock_cli_config: Config, tmp_path, monkeypatch
):
    """After a schema bump the cache is empty; listing must not show an empty notebook."""
    monkeypatch.chdir(tmp_path)  # outside every notebook
    root = mock_cli_config.notes_root
    for name in ("daily/2025-11-27.md", "work/plan.md"):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("# X\n", encoding="utf-8")

    for args in (["list", "daily"], ["list"], ["list", "--all"], ["history", "--all"]):
        get_db().execute("DELETE FROM notes")
        get_db().commit()
        result = cli_runner.invoke(cli, args)
        assert result.exit_code == 0, result.output
        assert "2025-11-27" in result.output, (args, result.output)

    get_db().execute("DELETE FROM notes")
    get_db().commit()
    assert cli_runner.invoke(cli, ["-s", "last", "--all"]).exit_code == 0


def test_invalid_frontmatter_is_indexed(
    cli_runner: CliRunner, mock_cli_config: Config, tmp_path
):
    """nb add --copy crashed on it, and index runs skipped the file."""
    src = tmp_path / "bad.md"
    src.write_text(
        "---\nsources: a: b\n---\n\n# Zebra\n\n- [ ] Call Sam\n", encoding="utf-8"
    )
    result = cli_runner.invoke(cli, ["add", str(src), "-n", "work", "--copy"])
    assert result.exit_code == 0, result.output
    row = get_db().fetchone("SELECT title FROM notes WHERE path = ?", ("work/bad.md",))
    assert row["title"] == "Zebra"


def test_list_details(cli_runner: CliRunner, mock_cli_config: Config, tmp_path):
    """Todo counts and dates show, in notes_root and for notebooks outside it."""
    repo = tmp_path / "outside"
    repo.mkdir()
    mock_cli_config.notebooks.append(NotebookConfig(name="outside", path=repo))
    for note in (mock_cli_config.notes_root / "work" / "a.md", repo / "b.md"):
        note.write_text("# X@- [ ] one@- [ ] two@".replace("@", chr(10)), "utf-8")

    for name in ("work", "outside"):
        result = cli_runner.invoke(cli, ["list", name, "--details"])
        assert "2 todos" in result.output and "just now" in result.output, result.output
