"""`nb sync`: two devices (two notes roots) and a local bare repository as the remote."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from nb.cli import cli
from nb.config import Config
from nb.core import sync as core
from nb.core.manifest import Manifest, load_manifest, save_manifest

FAKE_KEY = "sk-ant-" + "a1" * 20


def git(cwd: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


def write(root: Path, path: str, text: str) -> Path:
    file = root / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(text.encode("utf-8"))
    return file


def read(root: Path, path: str) -> str:
    return (root / path).read_bytes().decode("utf-8")


@pytest.fixture(autouse=True)
def isolated_git(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The user's git settings (signing, hooks, autocrlf) stay out of it."""
    config = tmp_path_factory.mktemp("git") / "gitconfig"
    config.write_text("[core]\n\tautocrlf = true\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")


@pytest.fixture
def remote(tmp_path: Path) -> str:
    bare = tmp_path / "remote.git"
    git(tmp_path, "init", "-q", "--bare", "--initial-branch=main", str(bare))
    return str(bare)


@pytest.fixture
def a(mock_config: Config) -> Path:
    """The first device: the configured notes root."""
    return mock_config.notes_root


@pytest.fixture
def b(tmp_path: Path) -> Path:
    """The second device. Notebook registration still goes to the first one's config."""
    root = tmp_path / "other"
    (root / ".nb").mkdir(parents=True)
    return root


@pytest.fixture
def pair(a: Path, b: Path, remote: str) -> tuple[Path, Path]:
    """Two devices in sync."""
    write(a, "todo.md", "# Todo\n\n- [ ] one\n")
    write(a, "work/plan.md", "first\nsecond\nthird\n")
    for root in (a, b):
        core.init_repo(root, remote)
        core.sync(root)
    return a, b


class TestSelection:
    def test_types_and_dependency_folders(self, tmp_path: Path):
        for path in ("a.md", "nb/build.py", "nb/app.ts", "nb/data.json", "nb/page.htm"):
            write(tmp_path, path, "x")
        for path in (
            "nb/run.log",
            "nb/deck.pptx",
            "nb/node_modules/m/index.js",
            "nb/.venv/lib/x.py",
            "nb/__pycache__/x.py",
            ".nb/config.yaml",
        ):
            write(tmp_path, path, "x")
        write(tmp_path, "nb/myenv/pyvenv.cfg", "x")
        write(tmp_path, "nb/myenv/lib.py", "x")
        found = core.select_files(tmp_path)
        assert set(found.files) == {
            "a.md",
            "nb/build.py",
            "nb/app.ts",
            "nb/data.json",
            "nb/page.htm",
        }
        assert set(found.skipped) == {"nb/run.log", "nb/deck.pptx"}

    def test_credentials_never_even_when_asked_for(self, tmp_path: Path):
        (tmp_path / "nb").mkdir()
        save_manifest(tmp_path / "nb", Manifest(name="nb", sync=["*"]))
        blocked = ["nb/.env", "nb/.env.local", "nb/uspto.env", "nb/server.pem"]
        for path in blocked:
            write(tmp_path, path, "x")
        found = core.select_files(tmp_path)
        assert sorted(found.blocked) == sorted(blocked)
        assert set(found.files) == {"nb/.nb.toml"}

    def test_nested_repositories_are_left_alone(self, tmp_path: Path):
        write(tmp_path, "nb/kb/note.md", "x")
        (tmp_path / "nb/kb/.git").mkdir()
        found = core.select_files(tmp_path)
        assert found.repos == ["nb/kb"] and not found.files

    def test_size_limit_and_sync_patterns(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr(core, "MAX_SIZE", 10)
        (tmp_path / "nb").mkdir()
        save_manifest(
            tmp_path / "nb",
            Manifest(name="nb", sync=["My Figure.png", "big.txt", "!drafts/*.md"]),
        )
        for path in ("nb/My Figure.png", "nb/big.txt", "nb/large.txt"):
            write(tmp_path, path, "x" * 20)
        write(tmp_path, "nb/drafts/d.md", "x")
        write(tmp_path, "nb/other.png", "x")
        found = core.select_files(tmp_path)
        assert set(found.files) >= {"nb/My Figure.png", "nb/big.txt"}
        assert set(found.too_big) >= {"nb/large.txt"}
        assert set(found.skipped) == {"nb/drafts/d.md", "nb/other.png"}

    def test_ignore_files_apply(self, tmp_path: Path):
        write(tmp_path, ".gitignore", "*.txt\n")
        write(tmp_path, "nb/.nbignore", "scratch/\n")
        for path in ("nb/a.txt", "nb/scratch/b.md", "nb/c.md"):
            write(tmp_path, path, "x")
        assert "nb/c.md" in (files := core.select_files(tmp_path).files)
        assert "nb/a.txt" not in files and "nb/scratch/b.md" not in files

    def test_manifest_keeps_sync_list(self, tmp_path: Path):
        save_manifest(tmp_path, Manifest(name="x", sync=["*.bib", "!a.bib"]))
        loaded = load_manifest(tmp_path)
        assert loaded is not None and loaded.sync == ["*.bib", "!a.bib"]


class TestSync:
    def test_changes_travel_both_ways(self, pair):
        a, b = pair
        assert read(b, "work/plan.md") == "first\nsecond\nthird\n"
        write(b, "work/new.md", "from b\n")
        (b / "work/plan.md").unlink()
        assert core.sync(b).pushed
        result = core.sync(a)
        assert set(result.received) == {"work/new.md", "work/plan.md"}
        assert read(a, "work/new.md") == "from b\n"
        assert not (a / "work/plan.md").exists()

    def test_nothing_to_do(self, pair):
        a, _ = pair
        core.sync(a)
        result = core.sync(a)
        assert not (result.committed or result.received or result.pushed)

    def test_git_add_all_picks_up_nothing(self, pair):
        a, _ = pair
        write(a, "work/data.sqlite", "x")
        git(a, "add", "-A")
        assert git(a, "status", "--porcelain") == ""

    def test_todo_lists_keep_both_sides(self, pair):
        a, b = pair
        write(a, "todo.md", "# Todo\n\n- [ ] one\n- [ ] from a\n")
        write(b, "todo.md", "# Todo\n\n- [ ] one\n- [ ] from b\n")
        write(a, "work/daily/2026-12-17.md", "a\n")
        write(b, "work/daily/2026-12-17.md", "b\n")
        core.sync(a)
        result = core.sync(b)
        core.sync(a)
        assert result.merged == ["todo.md", "work/daily/2026-12-17.md"]
        for root in (a, b):
            text = read(root, "todo.md")
            assert "from a" in text and "from b" in text and "<<<" not in text
            assert sorted(read(root, "work/daily/2026-12-17.md").split()) == ["a", "b"]

    def test_conflict_changes_nothing_then_merges_by_hand(self, pair):
        a, b = pair
        write(a, "work/plan.md", "first\nA\nthird\n")
        write(a, "work/extra.md", "x\n")
        write(b, "work/plan.md", "first\nB\nthird\n")
        core.sync(a)
        with pytest.raises(core.SyncConflict) as stop:
            core.sync(b)
        assert stop.value.paths == ["work/plan.md"]
        assert read(b, "work/plan.md") == "first\nB\nthird\n"
        assert not (b / "work/extra.md").exists()

        # The printed instructions
        me = ["-c", "user.name=t", "-c", "user.email=t@t"]
        done = subprocess.run(["git", *me, "merge", *stop.value.merge_args], cwd=b)
        assert done.returncode == 1
        with pytest.raises(core.SyncError, match="unfinished merge"):
            core.sync(b)
        write(b, "work/plan.md", "first\nA and B\nthird\n")
        git(b, "add", "-u")
        git(b, *me, "commit", "--no-edit")
        assert core.sync(b).pushed
        core.sync(a)
        assert read(a, "work/plan.md") == "first\nA and B\nthird\n"

    def test_crlf_does_not_conflict(self, pair):
        a, b = pair
        write(a, "work/plan.md", "first A\nsecond\nthird\n")
        write(b, "work/plan.md", "first\r\nsecond\r\nthird B\r\n")
        core.sync(a)
        core.sync(b)
        assert read(b, "work/plan.md") == "first A\nsecond\nthird B\n"

    def test_unsynced_file_is_not_overwritten(self, pair, monkeypatch):
        a, b = pair
        write(a, "work/log.txt", "from a\n")
        core.sync(a)
        mine = write(b, "work/log.txt", "a different, big file here\n")
        monkeypatch.setattr(core, "MAX_SIZE", 25)
        with pytest.raises(core.SyncError, match="work/log.txt"):
            core.sync(b)
        assert mine.read_text() == "a different, big file here\n"

    def test_tracked_file_stays_synced_when_rules_change(self, pair):
        a, b = pair
        write(a, "work/.nbignore", "plan.md\n")
        write(a, "work/plan.md", "edited\n")
        core.sync(a)
        core.sync(b)
        assert read(b, "work/plan.md") == "edited\n"

    def test_joining_with_notes_of_its_own(self, a: Path, b: Path, remote: str):
        write(a, "todo.md", "- [ ] a\n")
        write(b, "todo.md", "- [ ] b\n")
        write(b, "personal/only-b.md", "b\n")
        for root in (a, b, a):
            core.init_repo(root, remote)
            core.sync(root)
        assert (a / "personal/only-b.md").exists()
        assert set(read(a, "todo.md").splitlines()) >= {"- [ ] a", "- [ ] b"}

    def test_new_device_takes_the_existing_manifests(
        self, a: Path, b: Path, remote: str, mock_config: Config
    ):
        """Both devices have a `projects` notebook; only the first has a manifest."""
        real = Manifest(name="projects", ignore=["scratch/"])
        save_manifest(a / "projects", real)
        core.init_repo(a, remote)
        core.sync(a)
        (b / "projects").mkdir()
        mock_config.notes_root = b
        core.init_repo(b, remote)
        core.sync(b)
        assert load_manifest(b / "projects") == real

    def test_joining_empty_device(self, a: Path, b: Path, remote: str):
        write(a, "todo.md", "- [ ] a\n")
        core.init_repo(a, remote)
        core.sync(a)
        core.init_repo(b, remote)
        result = core.sync(b)
        assert "todo.md" in result.received and not result.pushed
        assert read(b, "todo.md") == "- [ ] a\n"

    @pytest.mark.parametrize("first", [True, False])
    def test_secrets_stop_the_sync(self, a: Path, remote: str, first: bool):
        core.init_repo(a, remote)
        if not first:
            core.sync(a)
        write(a, "work/run.py", f'key = "{FAKE_KEY}"\n')
        with pytest.raises(core.SecretsFound) as stop:
            core.sync(a)
        assert stop.value.paths == ["work/run.py"]
        assert "work/run.py" not in git(a, "ls-files")
        assert (a / "work/run.py").exists()
        assert "work/run.py" in core.sync(a, allow_secrets=True).committed

    def test_offline_keeps_the_commit(self, pair, remote: str):
        a, _ = pair
        write(a, "work/offline.md", "x\n")
        moved = Path(remote).rename(Path(remote).with_name("away.git"))
        with pytest.raises(core.Offline):
            core.sync(a)
        moved.rename(remote)
        result = core.sync(a)
        assert result.pushed and not result.committed

    def test_push_race_is_retried(self, pair, monkeypatch: pytest.MonkeyPatch):
        a, b = pair
        write(a, "work/a.md", "a\n")
        write(b, "work/b.md", "b\n")
        real_push, raced = core._push, []

        def push(repo, branch):
            if not raced:
                raced.append(True)
                core.sync(b)  # the other device gets in first
            return real_push(repo, branch)

        monkeypatch.setattr(core, "_push", push)
        result = core.sync(a)
        assert result.pushed and result.received == ["work/b.md"]

    def test_arriving_notebook_is_registered(self, pair, mock_config: Config):
        a, b = pair
        (b / "research").mkdir()
        save_manifest(b / "research", Manifest(name="research"))
        core.sync(b)
        assert core.sync(a).registered == ["research"]
        nb = mock_config.get_notebook("research")
        assert nb is not None and not nb.is_external

    def test_not_set_up(self, a: Path):
        with pytest.raises(core.SyncError, match="nb sync init"):
            core.sync(a)

    def test_init_with_a_bad_url_leaves_no_repository(self, a: Path, tmp_path: Path):
        with pytest.raises(core.SyncError):
            core.init_repo(a, str(tmp_path / "nope.git"))
        assert not (a / ".git").exists()


class TestCli:
    def test_dry_run_changes_nothing(self, cli_runner, mock_cli_config):
        a = mock_cli_config.notes_root
        write(a, "work/note.md", "x\n")
        write(a, "work/data.xlsx", "x\n")
        result = cli_runner.invoke(cli, ["sync", "--dry-run"])
        assert result.exit_code == 0, result.output
        assert "work/note.md" in result.output and ".xlsx" in result.output
        assert 'sync = ["figures/*.png"]' in result.output
        assert not (a / ".git").exists()

    def test_init_asks_before_sending(self, remote: str, cli_runner, mock_cli_config):
        a = mock_cli_config.notes_root
        write(a, "work/note.md", "x\n")
        result = cli_runner.invoke(cli, ["sync", "init", remote], input="n\n")
        assert result.exit_code == 0, result.output
        assert git(Path(remote), "for-each-ref") == ""
        result = cli_runner.invoke(cli, ["sync"])
        assert result.exit_code == 0 and "sent" in result.output, result.output
        assert "Already up to date" in cli_runner.invoke(cli, ["sync"]).output

    def test_received_notes_are_searchable(
        self, b: Path, remote: str, cli_runner, mock_cli_config
    ):
        for root in (mock_cli_config.notes_root, b):
            core.init_repo(root, remote)
            core.sync(root)
        write(b, "work/found.md", "# Found\n\nzanzibar\n")
        core.sync(b)
        result = cli_runner.invoke(cli, ["sync"])
        assert result.exit_code == 0 and "received 1 file" in result.output
        assert "found" in cli_runner.invoke(cli, ["search", "zanzibar", "--all"]).output
