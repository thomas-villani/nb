"""Phone capture: item rules, the pull (write, then ack), deploy, and the CLI.

The Worker itself is tested with Node: `node --test` in nb/phone/worker.
"""

from __future__ import annotations

import json
import time
from datetime import date

import pytest

import nb.phone.items as items
import nb.phone.pull as pull
from nb.cli import cli
from nb.config import Config
from nb.phone import deploy as deploy_mod
from nb.phone.client import TOKEN_VAR, URL_VAR, PhoneError, PhoneItem, save_settings


def item(text, kind=None, id="i1", created="2026-11-20T15:30:00Z"):
    return PhoneItem(id=id, created_at=created, text=text, kind=kind)


class FakeClient:
    def __init__(self, pending=(), fail_ack=False, fail_pending=False):
        self.items = list(pending)
        self.acked: list[str] = []
        self.fail_ack = fail_ack
        self.fail_pending = fail_pending

    def pending(self):
        if self.fail_pending:
            raise PhoneError("offline")
        return [i for i in self.items if i.id not in self.acked]

    def ack(self, ids):
        if self.fail_ack and ids:
            raise PhoneError("offline")
        self.acked.extend(ids)


@pytest.fixture
def general(mock_config: Config):
    path = mock_config.notes_root / mock_config.todo.inbox_file

    def read():
        return path.read_text(encoding="utf-8") if path.exists() else ""

    return read


# --- what an item becomes -----------------------------------------------------


class TestParse:
    @pytest.mark.parametrize(
        ("text", "kind", "expected"),
        [
            ("buy pruning shears", None, ("todo", "buy pruning shears", None)),
            ("n: idea about irrigation", None, ("note", "idea about irrigation", None)),
            ("Note:  idea", None, ("note", "idea", None)),
            ("idea", "note", ("note", "idea", None)),
            ("@tomato fix the trellis", None, ("todo", "fix the trellis", "tomato")),
            ("@py/vizier read docs", None, ("todo", "read docs", "py/vizier")),
            ("n: @work standup idea", None, ("note", "standup idea", "work")),
            (
                "https://example.com/a?b=1",
                None,
                ("clip", "https://example.com/a?b=1", None),
            ),
            ("https://example.com", "note", ("note", "https://example.com", None)),
            (
                "read https://example.com later",
                None,
                ("todo", "read https://example.com later", None),
            ),
            ("email bob@example.com", None, ("todo", "email bob@example.com", None)),
            ("@work", None, ("todo", "@work", None)),  # nothing after the target
        ],
    )
    def test_rules(self, text, kind, expected):
        a = items.parse(item(text, kind))
        assert (a.kind, a.text, a.target) == expected

    def test_captured_at_is_local_time(self):
        from datetime import UTC, datetime

        dt = items.captured_at(item("x", created="2026-11-20T15:30:00Z"))
        expected = datetime(2026, 11, 20, 15, 30, tzinfo=UTC).astimezone()
        assert dt == expected.replace(tzinfo=None)
        assert items.captured_at(item("x", created="garbage")).year >= 2026


class TestApply:
    def test_plain_todo_goes_to_general(self, general):
        assert items.apply(item("buy shears @due(2026-12-04)")) == "todo -> General"
        assert "- [ ] buy shears @due(2026-12-04)" in general()

    def test_relative_due_is_written_as_a_date(self, general):
        from nb.core.todos import resolve_due_input

        expected = resolve_due_input("@due(friday)")  # the coming Friday, as a date
        assert expected != "@due(friday)"
        items.apply(item("buy shears @due(friday)"))
        assert f"- [ ] buy shears {expected}" in general()

    def test_target_todo_goes_to_the_notebook_todo_file(self, mock_config):
        assert items.apply(item("@wor call Bob")) == "todo -> work"  # prefix match
        assert "- [ ] call Bob" in (
            mock_config.notebook_dir("work") / "todo.md"
        ).read_text(encoding="utf-8")

    def test_target_section(self, mock_config):
        assert (
            items.apply(item("@projects/garden buy seeds")) == "todo -> projects/garden"
        )
        path = mock_config.notebook_dir("projects") / "garden" / "todo.md"
        assert "- [ ] buy seeds" in path.read_text(encoding="utf-8")

    def test_daily_notebook_target_goes_to_today(self, mock_config):
        assert items.apply(item("@daily stretch")) == "todo -> daily daily"
        today = mock_config.notebook_dir("daily") / f"{date.today().isoformat()}.md"
        assert "- [ ] stretch" in today.read_text(encoding="utf-8")

    def test_unknown_target_keeps_text_in_general(self, general):
        what = items.apply(item("@zzzqqq fix it"))
        assert what == "todo -> General (no notebook matches @zzzqqq)"
        assert "- [ ] @zzzqqq fix it" in general()

    def test_note_goes_to_the_capture_day_daily(self, mock_config):
        captured = item("n: irrigation idea", created="2026-11-20T15:30:00Z")
        local = items.captured_at(captured)  # the Worker's times are UTC
        what = items.apply(captured)
        assert what == f"note -> daily daily {local.date().isoformat()}"
        path = mock_config.notebook_dir("daily") / f"{local.date().isoformat()}.md"
        text = path.read_text(encoding="utf-8")
        assert f"{local:%H:%M}: irrigation idea" in text

    def test_note_with_target(self, mock_config):
        items.apply(item("n: @work standup", created="2026-11-20T09:00:00"))
        path = mock_config.notebook_dir("work") / "daily" / "2026-11-20.md"
        assert "standup" in path.read_text(encoding="utf-8")

    def test_link_is_clipped(self, mock_config, monkeypatch):
        import nb.core.clip as clip

        seen = {}
        monkeypatch.setattr(clip, "clip_url", lambda url: seen.setdefault("url", url))
        monkeypatch.setattr(
            clip,
            "save_clipped_note",
            lambda c, notebook=None: mock_config.notes_root / "bookmarks" / "post.md",
        )
        assert (
            items.apply(item("https://example.com/post")) == "clip -> bookmarks/post.md"
        )
        assert seen["url"] == "https://example.com/post"

    def test_failed_clip_keeps_the_link_as_a_todo(self, monkeypatch, general):
        import nb.core.clip as clip

        def boom(url):
            raise OSError("no network")

        monkeypatch.setattr(clip, "clip_url", boom)
        assert items.apply(item("https://example.com/post")).startswith(
            "todo -> General"
        )
        assert "- [ ] read https://example.com/post" in general()


# --- pulling --------------------------------------------------------------------


class TestPull:
    def test_writes_then_acks(self, general):
        client = FakeClient([item("one", id="a"), item("two", id="b")])
        result = pull.pull_phone_items(client)
        assert [w for _, w in result.written] == ["todo -> General"] * 2
        assert client.acked == ["a", "b"]
        assert general().count("- [ ] ") == 2

    def test_not_set_up(self, mock_config, monkeypatch):
        monkeypatch.delenv(URL_VAR, raising=False)
        monkeypatch.delenv(TOKEN_VAR, raising=False)
        assert pull.pull_phone_items() is None

    def test_failed_ack_is_not_written_twice(self, general):
        client = FakeClient([item("once", id="a")], fail_ack=True)
        result = pull.pull_phone_items(client)
        assert result.written and "not acked yet" in result.error
        client.fail_ack = False
        again = pull.pull_phone_items(client)
        assert not again.written and client.acked == ["a"]
        assert general().count("once") == 1

    def test_failed_write_is_retried_and_not_acked(self, monkeypatch, general):
        calls = []

        def flaky(i):
            calls.append(i.id)
            if len(calls) == 1:
                raise OSError("disk full")
            return "todo -> General"

        monkeypatch.setattr(items, "apply", flaky)
        client = FakeClient([item("x", id="a")])
        first = pull.pull_phone_items(client)
        assert first.failed and not client.acked
        second = pull.pull_phone_items(client)
        assert second.written and client.acked == ["a"]

    def test_item_claimed_by_another_pull_is_skipped(self, general):
        assert pull._claim("a") == "claimed"  # another process is writing it
        result = pull.pull_phone_items(FakeClient([item("x", id="a")]))
        assert not result.written and general() == ""

    def test_stale_claim_is_retried(self, general):
        from nb.index.db import get_db

        pull._claim("a")
        db = get_db()
        db.execute("UPDATE phone_items SET claimed_at = '2020-01-01T00:00:00'")
        db.commit()
        result = pull.pull_phone_items(FakeClient([item("x", id="a")]))
        assert result.written

    def test_links_can_be_deferred(self, general):
        client = FakeClient([item("https://example.com", id="l"), item("todo", id="t")])
        result = pull.process(client.pending(), client, clip_links=False)
        assert result.deferred == 1 and client.acked == ["t"]

    def test_fetch_error(self, mock_config):
        result = pull.pull_phone_items(FakeClient(fail_pending=True))
        assert result.error == "offline" and not result.written


class TestMaybePull:
    @pytest.fixture
    def configured(self, mock_config, monkeypatch):
        monkeypatch.setenv(URL_VAR, "https://nb.example.workers.dev")
        monkeypatch.setenv(TOKEN_VAR, "t")
        client = FakeClient([item("from phone", id="a")])
        monkeypatch.setattr(
            pull.PhoneClient, "from_env", classmethod(lambda cls, timeout=10: client)
        )
        return client

    def test_pulls_then_waits(self, configured, general):
        result = pull.maybe_pull()
        assert result is not None and len(result.written) == 1
        configured.items.append(item("later", id="b"))
        assert pull.maybe_pull() is None  # throttled
        assert "later" not in general()

    def test_runs_again_after_the_interval(self, configured, general, monkeypatch):
        pull.maybe_pull()
        configured.items.append(item("later", id="b"))
        real = time.time
        monkeypatch.setattr(
            pull.time, "time", lambda: real() + pull.AUTO_PULL_EVERY + 1
        )
        assert pull.maybe_pull() is not None and "later" in general()

    def test_offline_is_silent_and_throttled(self, configured):
        configured.fail_pending = True
        assert pull.maybe_pull() is None
        assert pull.last_pull() is not None

    def test_leaves_links(self, configured):
        configured.items[:] = [item("https://example.com/x", id="l")]
        result = pull.maybe_pull()
        assert result is not None and result.deferred == 1 and not configured.acked

    def test_local_error_is_reported_not_swallowed(self, configured, monkeypatch):
        def broken(item_id):
            raise RuntimeError("no such table: phone_items")

        monkeypatch.setattr(pull, "_claim", broken)
        result = pull.maybe_pull()
        assert result is not None and "no such table" in result.error

    def test_not_configured_costs_nothing(self, mock_config, monkeypatch):
        monkeypatch.delenv(URL_VAR, raising=False)
        assert pull.maybe_pull() is None
        assert pull.last_pull() is None


def test_existing_database_gets_new_state_tables(tmp_path):
    """A database made before phone_items existed (same schema version) gets it on
    open: the trial index had no phone_items, so every pull failed."""
    from nb.index.db import Database, init_db

    db = Database(tmp_path / "index.db")
    init_db(db)
    db.execute("DROP TABLE phone_items")
    db.commit()
    init_db(db)  # version unchanged: used to return before creating anything
    assert db.fetchone("SELECT name FROM sqlite_master WHERE name = 'phone_items'")
    db.close()


# --- settings and deploy ------------------------------------------------------------


def test_save_settings_replaces_lines(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("ANTHROPIC_API_KEY=x\nNB_CAPTURE_URL=old\n", encoding="utf-8")
    monkeypatch.delenv(URL_VAR, raising=False)
    monkeypatch.delenv(TOKEN_VAR, raising=False)
    save_settings({URL_VAR: "https://new", TOKEN_VAR: "tok"}, env)
    assert env.read_text(encoding="utf-8") == (
        "ANTHROPIC_API_KEY=x\nNB_CAPTURE_URL=https://new\nNB_CAPTURE_TOKEN=tok\n"
    )


class FakeWrangler:
    def __init__(self, logged_in=True, databases=()):
        self.logged_in = logged_in
        self.databases = list(databases)
        self.calls: list[list[str]] = []
        self.secrets = None
        self.config = None

    def __call__(self, args, cwd, echo):
        self.calls.append(args)
        if args[0] == "whoami":
            return 0, (
                "You are logged in" if self.logged_in else "You are not authenticated."
            )
        if args[:2] == ["d1", "list"]:
            return 0, "banner\n" + json.dumps(self.databases)
        if args[:2] == ["d1", "create"]:
            self.databases.append({"name": args[2], "uuid": "db-123"})
            return 0, "created"
        if args[0] == "deploy":
            self.config = json.loads(open(args[args.index("--config") + 1]).read())
            self.secrets = json.loads(
                open(args[args.index("--secrets-file") + 1]).read()
            )
            return 0, "Uploaded nb-capture\n  https://nb-capture.someone.workers.dev\n"
        raise AssertionError(args)


@pytest.fixture
def env_file(mock_config, monkeypatch):
    monkeypatch.delenv(URL_VAR, raising=False)
    monkeypatch.delenv(TOKEN_VAR, raising=False)
    return mock_config.notes_root / ".nb" / ".env"


def test_deploy_first_time(env_file, tmp_path):
    w = FakeWrangler()
    url, token = deploy_mod.deploy(tmp_path / "phone", run=w, say=lambda m: None)
    assert url == "https://nb-capture.someone.workers.dev"
    assert ["d1", "create", "nb-capture"] in w.calls
    assert w.config["d1_databases"][0]["database_id"] == "db-123"
    assert w.config["main"].endswith("nb/phone/worker/src/index.js")
    assert w.secrets == {TOKEN_VAR: token} and len(token) >= 40
    assert not (tmp_path / "phone" / "secrets.json").exists()
    assert f"{URL_VAR}={url}" in env_file.read_text(encoding="utf-8")


def test_redeploy_keeps_the_token_and_database(env_file, tmp_path, monkeypatch):
    monkeypatch.setenv(TOKEN_VAR, "kept-token")
    w = FakeWrangler(databases=[{"name": "nb-capture", "uuid": "db-1"}])
    _, token = deploy_mod.deploy(tmp_path / "phone", run=w, say=lambda m: None)
    assert token == "kept-token"
    assert not any(c[:2] == ["d1", "create"] for c in w.calls)
    _, new = deploy_mod.deploy(
        tmp_path / "phone", new_token=True, run=w, say=lambda m: None
    )
    assert new != "kept-token"


def test_deploy_needs_a_login(env_file, tmp_path):
    with pytest.raises(deploy_mod.DeployError, match="wrangler login"):
        deploy_mod.deploy(tmp_path / "phone", run=FakeWrangler(logged_in=False))


def test_worker_source_ships_in_the_package():
    assert deploy_mod.WORKER_MAIN.is_file()
    for name in ("page.js", "icons.js"):
        assert (deploy_mod.WORKER_MAIN.parent / name).is_file()


# --- CLI -------------------------------------------------------------------------------


def test_phone_pull_cli(cli_runner, mock_cli_config, monkeypatch):
    client = FakeClient([item("call the vet", id="a")])
    monkeypatch.setenv(URL_VAR, "https://nb.example.workers.dev")
    monkeypatch.setenv(TOKEN_VAR, "t")
    monkeypatch.setattr(
        pull.PhoneClient, "from_env", classmethod(lambda cls, timeout=10: client)
    )
    r = cli_runner.invoke(cli, ["phone", "pull"])
    assert r.exit_code == 0, r.output
    assert "call the vet" in r.output and "General" in r.output


def test_phone_commands_need_setup(cli_runner, mock_cli_config, monkeypatch):
    monkeypatch.delenv(URL_VAR, raising=False)
    monkeypatch.delenv(TOKEN_VAR, raising=False)
    r = cli_runner.invoke(cli, ["phone", "link"])
    assert r.exit_code == 1 and "nb phone deploy" in r.output


def test_todo_pulls_from_phone_first(cli_runner, mock_cli_config, monkeypatch):
    client = FakeClient([item("from the phone", id="a")])
    monkeypatch.setenv(URL_VAR, "https://nb.example.workers.dev")
    monkeypatch.setenv(TOKEN_VAR, "t")
    monkeypatch.setattr(
        pull.PhoneClient, "from_env", classmethod(lambda cls, timeout=10: client)
    )
    r = cli_runner.invoke(cli, ["todo", "--all"])
    assert r.exit_code == 0, r.output
    assert "Pulled 1 item from your phone" in r.output
    assert "from the phone" in r.output
