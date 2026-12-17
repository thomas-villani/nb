"""The todo TUI, driven headlessly: grouping by scope, General, and the move key."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

import nb.tui.todos as tui
from nb.config import Config, NotebookConfig
from nb.index.scanner import index_all_notes


class _Dialog:
    """Stands in for TextInputDialog: records the callbacks."""

    last: _Dialog | None = None

    def __init__(self, **kwargs):
        self.on_submit = kwargs["on_submit"]
        self.on_cancel = kwargs["on_cancel"]
        _Dialog.last = self


@pytest.fixture
def app(mock_config: Config, tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    (repo / "clients").mkdir(parents=True)
    mock_config.notebooks.append(NotebookConfig(name="repo", path=repo))
    (repo / "todo.md").write_text("- [ ] root task\n", encoding="utf-8")
    (repo / "clients" / "todo.md").write_text("- [ ] invoice\n", encoding="utf-8")
    (mock_config.notes_root / "todo.md").write_text(
        "# Todo\n\n- [ ] file me\n", encoding="utf-8"
    )
    index_all_notes()

    captured = {}

    class Headless(tui.Wijjit):
        def run(self):
            captured["app"] = self

        def show_modal(self, dialog):
            return None

    monkeypatch.setattr(tui, "Wijjit", Headless)
    monkeypatch.setattr(tui, "TextInputDialog", _Dialog)

    def start(notebooks=None):
        tui.run_interactive_todos(notebooks=notebooks)
        a = captured["app"]
        view = a.views["main"].view_func()
        a.rows = lambda: [o["label"].strip() for o in view["data"]()["todo_options"]]

        def press(key):
            # private, and a list of handlers per key since wijjit 0.1.3
            regs = a._key_handler_registrations[key]
            for reg in regs if isinstance(regs, list) else [regs]:
                reg.callback(SimpleNamespace(key=key))

        a.press = press
        return a

    return start


def _todo_id(a, content: str) -> str:
    return next(t.id for t in a.state["todos"] if t.content == content)


def test_notebook_view_groups_by_section(app):
    a = app(["repo"])
    rows = a.rows()
    assert rows[0] == "── repo (1) ──"
    assert rows.index("── repo/clients (1) ──") > rows.index(
        next(r for r in rows if "root task" in r)
    )
    assert any("invoice" in r and "clients/todo" in r for r in rows)


def test_all_view_puts_general_first(app):
    a = app()
    rows = a.rows()
    assert rows[0] == "── General (1) ──" and "file me" in rows[1]


def test_general_entry_and_move_key(app, tmp_path):
    a = app(["General"])
    assert [r for r in a.rows() if "file me" in r]

    a.state["todo_list"] = _todo_id(a, "file me")
    a.press("m")
    _Dialog.last.on_submit("rep/clients")  # prefix match on the notebook
    assert "Moved to repo/clients" in a.state["message"]
    assert "file me" in (tmp_path / "repo" / "clients" / "todo.md").read_text(
        encoding="utf-8"
    )
    assert not [r for r in a.rows() if "file me" in r]


def test_move_to_unknown_notebook_reports(app):
    a = app(["General"])
    a.state["todo_list"] = _todo_id(a, "file me")
    a.press("m")
    _Dialog.last.on_submit("zzz")
    assert "No single notebook" in a.state["message"]


def test_header_rows_are_not_selectable_todos(app):
    a = app(["repo"])
    a.state["todo_list"] = "_hdr0"
    a.press("d")
    assert a.state["message"] == "Select a todo first"


def test_add_in_notebook_goes_to_its_todo_file(app, tmp_path):
    a = app(["repo"])
    a.press("a")
    _Dialog.last.on_submit("new repo item")
    assert "new repo item" in Path(tmp_path / "repo" / "todo.md").read_text(
        encoding="utf-8"
    )
    assert any("new repo item" in r for r in a.rows())
