"""Tests for notebook manifests (.nb.toml) and context resolution."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from nb.config import Config, NotebookConfig
from nb.core.context import context_from_path, resolve_context, split_notebook_ref
from nb.core.manifest import (
    MANIFEST_NAME,
    Manifest,
    Member,
    dumps_manifest,
    find_manifest_root,
    load_manifest,
    portable_path,
    save_manifest,
)


class TestManifestFile:
    def test_roundtrip(self, tmp_path: Path):
        m = Manifest(
            name='odd "name"',
            ignore=["scratch/**", "*.tmp"],
            members=[
                Member(path="~/repos/vizier/TODO.md", section="vizier"),
                Member(path="docs", recursive=False, sync=False, alias="d"),
            ],
        )
        save_manifest(tmp_path, m)
        loaded = load_manifest(tmp_path)
        assert loaded == m

    def test_defaults_omitted(self):
        text = dumps_manifest(Manifest(name="x", members=[Member(path="a.md")]))
        assert "recursive" not in text and "sync" not in text and "ignore" not in text

    def test_missing_or_invalid(self, tmp_path: Path):
        assert load_manifest(tmp_path) is None
        (tmp_path / MANIFEST_NAME).write_text("name = [unterminated", encoding="utf-8")
        assert load_manifest(tmp_path) is None

    def test_name_defaults_to_directory(self, tmp_path: Path):
        (tmp_path / MANIFEST_NAME).write_text("", encoding="utf-8")
        assert load_manifest(tmp_path).name == tmp_path.name

    def test_cache_sees_external_edits(self, tmp_path: Path):
        save_manifest(tmp_path, Manifest(name="before"))
        assert load_manifest(tmp_path).name == "before"
        path = tmp_path / MANIFEST_NAME
        path.write_text('name = "after"\n', encoding="utf-8")
        st = path.stat()
        os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 10_000_000))
        assert load_manifest(tmp_path).name == "after"

    def test_find_manifest_root(self, tmp_path: Path):
        save_manifest(tmp_path, Manifest(name="x"))
        deep = tmp_path / "a" / "b"
        deep.mkdir(parents=True)
        assert find_manifest_root(deep) == tmp_path.resolve()


class TestMembers:
    def test_portable_path(self, tmp_path: Path):
        root = tmp_path / "nb"
        root.mkdir()
        inside = root / "docs" / "spec.pdf"
        assert portable_path(inside, root) == "docs/spec.pdf"
        home_file = Path.home() / "some" / "file.md"
        assert portable_path(home_file, root) == "~/some/file.md"

    def test_resolve(self, tmp_path: Path):
        assert Member(path="docs/a.pdf").resolve(tmp_path) == tmp_path / "docs/a.pdf"
        assert Member(path="~/x.md").resolve(tmp_path) == Path.home() / "x.md"

    def test_name(self):
        assert Member(path="~/repos/vizier/TODO.md").name == "TODO"
        assert Member(path="~/repos/vizier/docs/").name == "docs"
        assert Member(path="a.md", alias="viz").name == "viz"

    def test_find_member(self, tmp_path: Path):
        target = tmp_path / "t.md"
        target.write_text("x", encoding="utf-8")
        m = Manifest(name="n", members=[Member(path=target.as_posix(), alias="tt")])
        assert m.find_member("tt", tmp_path) is m.members[0]
        assert m.find_member(str(target), tmp_path) is m.members[0]
        assert m.find_member("nope", tmp_path) is None


@pytest.fixture
def ctx_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Config:
    from nb import config as config_module

    notes_root = tmp_path / "notes"
    (notes_root / ".nb").mkdir(parents=True)
    (notes_root / "daily").mkdir()
    repo = tmp_path / "repos" / "tomato"
    (repo / "src").mkdir(parents=True)
    cfg = Config(
        notes_root=notes_root,
        editor="echo",
        notebooks=[
            NotebookConfig(name="daily", date_based=True),
            NotebookConfig(name="tomato", path=repo),
            NotebookConfig(name="python", path=tmp_path / "python"),
        ],
    )
    (tmp_path / "python").mkdir()
    monkeypatch.setattr(config_module, "_config", cfg)
    return cfg


class TestContext:
    def test_split_ref(self):
        assert split_notebook_ref("work/vizier") == ("work", "vizier")
        assert split_notebook_ref("work") == ("work", None)
        assert split_notebook_ref("work\\a\\") == ("work", "a")

    def test_flag_wins(self, ctx_config: Config):
        ctx = resolve_context("python/viz", cwd=ctx_config.notes_root)
        assert (ctx.notebook, ctx.section, ctx.source) == ("python", "viz", "flag")

    def test_inside_notebook_dir(self, ctx_config: Config, tmp_path: Path):
        repo = tmp_path / "repos" / "tomato"
        ctx = resolve_context(cwd=repo)
        assert (ctx.notebook, ctx.section, ctx.source) == ("tomato", None, "cwd")
        ctx = resolve_context(cwd=repo / "src")
        assert (ctx.notebook, ctx.section) == ("tomato", "src")

    def test_inside_member_directory(self, ctx_config: Config, tmp_path: Path):
        vizier = tmp_path / "repos" / "vizier"
        (vizier / "pkg").mkdir(parents=True)
        (vizier / "TODO.md").write_text("- [ ] x\n", encoding="utf-8")
        save_manifest(
            tmp_path / "python",
            Manifest(
                name="python",
                members=[
                    Member(path=(vizier / "TODO.md").as_posix(), section="vizier")
                ],
            ),
        )
        ctx = resolve_context(cwd=vizier / "pkg")
        assert (ctx.notebook, ctx.section, ctx.source) == ("python", "vizier", "member")

    def test_member_in_home_dir_does_not_claim_everything(
        self, ctx_config: Config, tmp_path: Path
    ):
        save_manifest(
            tmp_path / "python",
            Manifest(name="python", members=[Member(path="~/stray-todo.md")]),
        )
        assert context_from_path(Path.home() / "anything-else") is None

    def test_default(self, ctx_config: Config, tmp_path: Path):
        elsewhere = tmp_path / "elsewhere"
        elsewhere.mkdir()
        ctx = resolve_context(cwd=elsewhere)
        assert (ctx.notebook, ctx.source) == ("daily", "default")
        ctx_config.default_notebook = "python"
        assert resolve_context(cwd=elsewhere).notebook == "python"

    def test_notebook_for_path_innermost(self, ctx_config: Config, tmp_path: Path):
        inner = tmp_path / "repos" / "tomato" / "src"
        ctx_config.notebooks.append(NotebookConfig(name="inner", path=inner))
        nb, rel = ctx_config.notebook_for_path(inner / "a.md")
        assert nb.name == "inner" and rel == Path("a.md")
