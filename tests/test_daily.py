"""Tests for per-notebook dailies (nb.core.daily) and nb today / yesterday / week."""

from __future__ import annotations

from datetime import date

import pytest
from click.testing import CliRunner

from nb.cli import cli
from nb.config import Config
from nb.core import daily

WED = date(2025, 11, 26)  # Monday of that week is 2025-11-24


def _write(path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"---\ndate: {path.stem}\n---\n\n# {path.stem}\n\n{body}\n", encoding="utf-8"
    )


class TestLayout:
    def test_daily_notebook_keeps_dailies_at_its_root(self, mock_config: Config):
        assert (
            daily.daily_path(WED, "daily")
            == mock_config.notes_root / "daily" / "2025-11-26.md"
        )

    def test_other_notebooks_use_a_daily_folder(self, mock_config: Config):
        assert daily.daily_path(WED, "work") == (
            mock_config.notes_root / "work" / "daily" / "2025-11-26.md"
        )

    def test_external_notebook(self, mock_config: Config, tmp_path):
        from nb.config import NotebookConfig

        ext = tmp_path / "repo"
        mock_config.notebooks.append(NotebookConfig(name="repo", path=ext))
        assert daily.daily_path(WED, "repo") == ext / "daily" / "2025-11-26.md"

    def test_ensure_creates_template_once(self, mock_config: Config):
        path = daily.ensure_daily(WED, "work")
        text = path.read_text(encoding="utf-8")
        assert "date: 2025-11-26" in text
        assert "# Wednesday, November 26, 2025" in text
        path.write_text(text + "kept\n", encoding="utf-8")
        assert "kept" in daily.ensure_daily(WED, "work").read_text(encoding="utf-8")

    def test_append_adds_a_paragraph(self, mock_config: Config):
        path = daily.append_daily("first", WED, "work")
        daily.append_daily("second", WED, "work")
        text = path.read_text(encoding="utf-8")
        assert text.endswith("first\n\nsecond\n")

    def test_default_is_the_context_notebook(self, mock_config: Config, monkeypatch):
        monkeypatch.chdir(mock_config.notes_root / "projects")
        assert (
            daily.daily_path(WED).parent
            == mock_config.notes_root / "projects" / "daily"
        )
        monkeypatch.chdir(mock_config.notes_root.parent)
        assert daily.daily_path(WED).parent == mock_config.notes_root / "daily"


class TestListing:
    def test_list_and_week(self, mock_config: Config):
        for d in (17, 23, 24, 26, 30, 31):  # Nov 17 .. Dec 1 (31 -> Dec 1 below)
            dt = date(2025, 11, d) if d <= 30 else date(2025, 12, 1)
            daily.ensure_daily(dt, "work")
        (daily.daily_dir("work") / "notes.md").write_text(
            "not a daily", encoding="utf-8"
        )

        listed = [
            dt
            for dt, _ in daily.list_dailies(
                "work", date(2025, 11, 20), date(2025, 11, 30)
            )
        ]
        assert listed == [
            date(2025, 11, 30),
            date(2025, 11, 26),
            date(2025, 11, 24),
            date(2025, 11, 23),
        ]

        week = [dt for dt, _ in daily.week_dailies("work", WED)]
        assert week == [date(2025, 11, 24), date(2025, 11, 26), date(2025, 11, 30)]
        last = [dt for dt, _ in daily.week_dailies("work", WED, offset=-1)]
        assert last == [date(2025, 11, 17), date(2025, 11, 23)]

    def test_notebooks_with_daily(self, mock_config: Config):
        daily.ensure_daily(WED, "work")
        daily.ensure_daily(WED, "daily")
        assert [n for n, _ in daily.notebooks_with_daily(WED)] == ["daily", "work"]


class TestCarryOver:
    def test_open_todos_from_earlier_days(self, mock_config: Config):
        _write(daily.daily_path(date(2025, 10, 2), "work"), "- [ ] last month's item")
        _write(daily.daily_path(date(2025, 11, 21), "work"), "- [x] last week's done")
        _write(
            daily.daily_path(date(2025, 11, 24), "work"),
            "- [ ] monday open\n- [x] monday done",
        )
        _write(
            daily.daily_path(date(2025, 11, 25), "work"),
            "- [^] tuesday started\n  - [ ] child",
        )
        _write(daily.daily_path(WED, "work"), "- [ ] today's own")
        _write(daily.daily_path(date(2026, 1, 2), "work"), "- [ ] the future")
        _write(daily.daily_path(date(2025, 11, 24), "projects"), "- [ ] other notebook")

        carried = daily.carry_over_todos(WED, "work")
        assert [c.todo.content for c in carried] == [
            "last month's item",
            "monday open",
            "tuesday started",
            "child",
        ]
        assert [c.day for c in carried] == [
            date(2025, 10, 2),
            date(2025, 11, 24),
            date(2025, 11, 25),
            date(2025, 11, 25),
        ]

    def test_nothing_open_nothing_carried(self, mock_config: Config):
        _write(daily.daily_path(date(2025, 11, 20), "work"), "- [x] all done\nprose")
        assert daily.carry_over_todos(WED, "work") == []


@pytest.fixture
def frozen_wed(monkeypatch):
    class MockDate(date):
        @classmethod
        def today(cls) -> date:
            return WED

    monkeypatch.setattr("nb.cli.notes.date", MockDate)
    monkeypatch.setattr("nb.core.daily.date", MockDate)
    return WED


class TestCommands:
    def test_today_in_notebook_context(
        self, cli_runner: CliRunner, mock_cli_config: Config, monkeypatch, frozen_wed
    ):
        monkeypatch.chdir(mock_cli_config.notes_root / "work")
        result = cli_runner.invoke(cli, ["-s", "today"])
        assert result.exit_code == 0, result.output
        assert (
            mock_cli_config.notes_root / "work" / "daily" / "2025-11-26.md"
        ).exists()

    def test_today_shows_carry_over(
        self, cli_runner: CliRunner, mock_cli_config: Config, frozen_wed
    ):
        _write(daily.daily_path(date(2025, 11, 24), "work"), "- [ ] ship the report")
        _write(daily.daily_path(date(2025, 11, 14), "work"), "- [ ] call the bank")
        result = cli_runner.invoke(cli, ["-s", "today", "-n", "work"])
        assert result.exit_code == 0, result.output
        assert "Open from earlier days (2)" in result.output
        assert "Mon" in result.output and "ship the report" in result.output
        assert "Nov 14" in result.output and "call the bank" in result.output

    def test_today_all(
        self, cli_runner: CliRunner, mock_cli_config: Config, frozen_wed
    ):
        _write(daily.daily_path(WED, "work"), "work entry")
        _write(daily.daily_path(WED, "projects"), "projects entry")
        result = cli_runner.invoke(cli, ["today", "--all"])
        assert result.exit_code == 0, result.output
        assert "work entry" in result.output and "projects entry" in result.output
        assert not daily.daily_path(WED, "daily").exists()  # --all never creates

    def test_week_and_offset(
        self, cli_runner: CliRunner, mock_cli_config: Config, frozen_wed
    ):
        _write(daily.daily_path(date(2025, 11, 24), "work"), "monday words")
        _write(daily.daily_path(date(2025, 11, 18), "work"), "last week words")
        result = cli_runner.invoke(cli, ["week", "-n", "work"])
        assert result.exit_code == 0, result.output
        assert (
            "monday words" in result.output and "last week words" not in result.output
        )
        result = cli_runner.invoke(cli, ["week", "-1", "-n", "work"])
        assert result.exit_code == 0, result.output
        assert (
            "last week words" in result.output and "monday words" not in result.output
        )

    def test_open_date_in_notebook(
        self, cli_runner: CliRunner, mock_cli_config: Config
    ):
        result = cli_runner.invoke(cli, ["-s", "open", "2025-11-26", "-n", "work"])
        assert result.exit_code == 0, result.output
        assert daily.daily_path(WED, "work").exists()

    def test_log_goes_to_context_daily(
        self, cli_runner: CliRunner, mock_cli_config: Config, monkeypatch
    ):
        monkeypatch.chdir(mock_cli_config.notes_root / "projects")
        result = cli_runner.invoke(cli, ["log", "--plain", "from projects"])
        assert result.exit_code == 0, result.output
        path = daily.daily_path(date.today(), "projects")
        assert "from projects" in path.read_text(encoding="utf-8")


def test_add_todo_to_daily_note_uses_notebook(mock_config: Config):
    from nb.core.todos import add_todo_to_daily_note

    todo = add_todo_to_daily_note("call the vendor", WED, notebook="work")
    assert todo.source.path == daily.daily_path(WED, "work")
    assert todo.notebook == "work"
    assert "- [ ] call the vendor" in todo.source.path.read_text(encoding="utf-8")

    def test_today_in_the_editor_prints_no_carry_over(
        self, cli_runner: CliRunner, mock_cli_config: Config, frozen_wed, monkeypatch
    ):
        _write(daily.daily_path(date(2025, 11, 24), "work"), "- [ ] ship the report")
        opened = []
        monkeypatch.setattr(
            "nb.core.notes.open_note", lambda path, line=None: opened.append(path)
        )
        result = cli_runner.invoke(cli, ["today", "-n", "work"])
        assert result.exit_code == 0, result.output
        assert opened == [daily.daily_path(WED, "work")]
        assert "Open from earlier days" not in result.output


def test_print_note_renders_frontmatter_compactly(tmp_path, capsys, monkeypatch):
    from rich.console import Console

    from nb.cli import utils

    monkeypatch.setattr(utils, "console", Console(width=60, highlight=False))
    note = tmp_path / "n.md"
    fields = "".join(f"k{i}: v{i}\n" for i in range(8))
    note.write_text(
        f"---\ntags: [a, b]\nsummary: {'long ' * 40}\n{fields}---\n\n# Title\n\nBody\n",
        encoding="utf-8",
    )
    utils.print_note(note)
    out = capsys.readouterr().out
    assert "tags: a, b" in out
    assert "… 4 more: k4, k5, k6, k7" in out
    assert "───────" not in out.split("n.md ───", 1)[1]  # no rules from the fences
    summary = [line for line in out.splitlines() if "summary:" in line]
    assert len(summary) == 1 and summary[0].endswith("…")  # cut, not wrapped
    assert all(len(line) <= 60 for line in out.splitlines())
    assert "long long" not in out.split("summary:", 1)[1].split("\n", 1)[1]
    assert "Title" in out and "Body" in out

    assert utils.split_frontmatter("---\n\nnot yaml: [\n---\ntext")[0] is None
    assert utils.split_frontmatter("---\njust a rule\n---\n")[0] is None
    assert utils.split_frontmatter("# plain\n") == (None, "# plain\n")
