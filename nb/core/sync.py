"""`nb sync`: notes_root on several devices through a git remote.

Design: docs/design/sync.md. The order matters: choose files -> commit -> fetch -> check the
merge without touching the working tree -> merge -> push. Whatever fails, local files are as
the user left them and the local commit is kept for the next run.
"""

from __future__ import annotations

import os
import platform
import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from nb.core.manifest import MANIFEST_NAME, Manifest, load_manifest, save_manifest
from nb.core.walk import DEFAULT_IGNORE_DIRS, compile_patterns, ignore_spec_for

if TYPE_CHECKING:
    import pathspec

REMOTE = "origin"
MIN_GIT = (2, 38)  # merge-tree --write-tree
MAX_SIZE = 10_000_000  # for files included by type; `sync` patterns override it
HARD_MAX_SIZE = 100_000_000  # GitHub refuses the push above this
PUSH_ATTEMPTS = 3

SYNC_EXTENSIONS = frozenset(
    # Notes and text
    ".md .markdown .txt .rst .org .tex "
    # Source
    ".py .pyi .js .mjs .cjs .jsx .ts .tsx .css .scss .sql .sh .bash .ps1 .psm1 .bat .cmd "
    ".r .rmd .qmd .jl .lua .go .rs .c .h .cpp .hpp .cs .java .kt .swift .rb .php .pl "
    ".vue .svelte .vba .bas .graphql .proto .dot .mmd .puml "
    # Text data and web pages
    ".json .jsonl .csv .htm .html .xml .svg .bib "
    # Project configuration
    ".toml .yaml .yml .ini .cfg .lock".split()
)
SYNC_NAMES = frozenset(
    {
        "makefile",
        "dockerfile",
        "justfile",
        "license",
        MANIFEST_NAME,
        ".gitignore",
        ".nbignore",
    }
)

_KEY_SUFFIXES = (".env", ".pem", ".key", ".pfx", ".p12", ".ppk", ".keystore", ".jks")
_KEY_NAMES = frozenset({"credentials.json", ".netrc", ".npmrc", ".pypirc"})
_SECRET = re.compile(
    rb"sk-ant-[\w-]{20,}|\bsk-(?:proj-)?[A-Za-z0-9_-]{32,}|\bAKIA[0-9A-Z]{16}\b"
    rb"|\bgh[pousr]_[A-Za-z0-9]{30,}|\bgithub_pat_\w{30,}|\bxox[abprs]-[\w-]{20,}"
    rb"|\bAIza[\w-]{35}|-----BEGIN [A-Z ]*PRIVATE KEY-----"
    # api_key = "..." with a long value containing a digit
    rb"|(?i:api[_-]?key|secret|token|password)[\"']?\s*[:=]\s*[\"']"
    rb"(?=[\w\-/+=]*\d)[\w\-/+=]{24,}[\"']"
)

_MARKER = "# Written by `nb sync`"
_EXCLUDE = (
    f"{_MARKER}: it picks the files itself, so a plain `git add -A` adds nothing new.\n"
    "*\n"
)
_ATTRIBUTES = f"""\
{_MARKER} on every run; changes here are lost.
* text=auto
*.bat text eol=crlf
*.cmd text eol=crlf
todo.md merge=union
TODO.md merge=union
**/daily/*.md merge=union
"""


class SyncError(Exception):
    """The sync stopped. Local files are unchanged; the message says what to do."""


class SecretsFound(SyncError):
    def __init__(self, paths: list[str]) -> None:
        super().__init__("These files seem to contain API keys or passwords")
        self.paths = paths


class SyncConflict(SyncError):
    """The same part of a file was changed on two devices."""

    def __init__(self, paths: list[str], merge_args: list[str]) -> None:
        super().__init__("Changed differently on two devices")
        self.paths = paths
        self.merge_args = merge_args


class Offline(SyncError):
    """The remote couldn't be reached."""


# =============================================================================
# Choosing files
# =============================================================================


@dataclass
class Selection:
    """What belongs in the repository (paths relative to notes_root, with `/`)."""

    files: dict[str, int] = field(default_factory=dict)  # path -> size
    skipped: dict[str, int] = field(default_factory=dict)  # not a synced type
    too_big: dict[str, int] = field(default_factory=dict)
    blocked: list[str] = field(default_factory=list)  # credential files
    repos: list[str] = field(default_factory=list)  # nested git repositories


def is_credential_file(name: str) -> bool:
    name = name.lower()
    return (
        name.startswith((".env.", "id_rsa", "id_ed25519", "id_ecdsa"))
        or name.endswith(_KEY_SUFFIXES)
        or name in _KEY_NAMES
    )


@dataclass
class _Rules:
    """Ignore and `sync` patterns of one directory, applying to everything below it."""

    prefix: str
    ignore: pathspec.GitIgnoreSpec | None
    sync: pathspec.GitIgnoreSpec | None

    @classmethod
    def load(cls, directory: Path, prefix: str) -> _Rules | None:
        manifest = load_manifest(directory)
        ignore = ignore_spec_for(directory)
        sync = compile_patterns(manifest.sync) if manifest else None
        return cls(prefix, ignore, sync) if ignore or sync else None


def select_files(root: Path) -> Selection:
    """Walk ROOT and sort its files into synced and left out."""
    found = Selection()
    rules_for: dict[str, list[_Rules]] = {}

    for dirpath, dirnames, filenames in os.walk(root):
        directory = Path(dirpath)
        rel = directory.relative_to(root).as_posix()
        prefix = "" if rel == "." else rel + "/"
        parent = prefix.rstrip("/").rpartition("/")[0]
        rules = (
            list(rules_for.get(parent + "/" if parent else "", [])) if prefix else []
        )
        own = _Rules.load(directory, prefix)
        if own:
            rules.append(own)
        rules_for[prefix] = rules

        def ignored(path: str, rules: list[_Rules] = rules) -> bool:
            return any(
                r.ignore is not None and r.ignore.match_file(path[len(r.prefix) :])
                for r in rules
            )

        keep = []
        for d in dirnames:
            if d.startswith(".") or d in DEFAULT_IGNORE_DIRS:
                continue
            full = directory / d
            if (full / ".git").exists():
                found.repos.append(prefix + d)
            elif not (full / "pyvenv.cfg").exists() and not ignored(prefix + d + "/"):
                keep.append(d)
        dirnames[:] = keep

        for name in filenames:
            path = prefix + name
            if is_credential_file(name):
                found.blocked.append(path)
                continue
            full = directory / name
            if ignored(path) or full.is_symlink():
                continue
            try:
                size = full.stat().st_size
            except OSError:
                continue

            wanted: bool | None = None  # the innermost `sync` pattern that matches
            for r in rules:
                if r.sync is not None:
                    verdict = r.sync.check_file(path[len(r.prefix) :]).include
                    wanted = wanted if verdict is None else verdict
            if wanted is None:
                by_type = name.lower() in SYNC_NAMES or (
                    not name.startswith(".")
                    and Path(name).suffix.lower() in SYNC_EXTENSIONS
                )
                if by_type and size > MAX_SIZE:
                    found.too_big[path] = size
                    continue
                wanted = by_type
            if not wanted:
                found.skipped[path] = size
            elif size > HARD_MAX_SIZE:
                found.too_big[path] = size
            else:
                found.files[path] = size
    return found


def files_with_secrets(root: Path, paths: list[str]) -> list[str]:
    hits = []
    for path in paths:
        try:
            if _SECRET.search((root / path).read_bytes()):
                hits.append(path)
        except OSError:
            continue  # deleted
    return hits


# =============================================================================
# Git
# =============================================================================


class Repo:
    """The git repository in notes_root, through the system git."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def run(
        self, *args: str, stdin: bytes | None = None, ok: tuple[int, ...] = (0,)
    ) -> subprocess.CompletedProcess[bytes]:
        """Run git; raise SyncError with its message for an exit code not in OK."""
        env = {**os.environ, "LC_ALL": "C", "GIT_LITERAL_PATHSPECS": "1"}
        # Set when nb runs from a git hook or alias; they'd point git at another repository
        for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
            env.pop(name, None)
        source: dict = {"input": stdin} if stdin is not None else {}
        if stdin is None:
            source["stdin"] = subprocess.DEVNULL
        try:
            done = subprocess.run(
                ["git", *args], cwd=self.root, env=env, capture_output=True, **source
            )
        except FileNotFoundError:
            raise SyncError("git isn't installed, or isn't on your PATH.") from None
        if done.returncode not in ok:
            message = (done.stderr or done.stdout).decode("utf-8", "replace").strip()
            raise SyncError(f"git {args[0]} failed:\n{message}")
        return done

    def text(self, *args: str, ok: tuple[int, ...] = (0,)) -> str:
        return self.run(*args, ok=ok).stdout.decode("utf-8", "surrogateescape").strip()

    def paths(self, *args: str) -> list[str]:
        """Output of a command run with -z."""
        out = self.run(*args).stdout.decode("utf-8", "surrogateescape")
        return [p for p in out.split("\0") if p]

    def exists(self) -> bool:
        return (self.root / ".git").exists()

    def rev(self, name: str) -> str | None:
        return self.text("rev-parse", "-q", "--verify", name, ok=(0, 1)) or None

    def branch(self) -> str:
        name = self.text("symbolic-ref", "-q", "--short", "HEAD", ok=(0, 1))
        if not name:
            raise SyncError(
                f"{self.root} isn't on a branch. Switch to one with git first."
            )
        return name

    def remote_url(self) -> str | None:
        return self.text("config", "--get", f"remote.{REMOTE}.url", ok=(0, 1)) or None

    def tracked(self) -> list[str]:
        return self.paths("ls-files", "-z")

    def check_version(self) -> None:
        text = self.text("--version")
        match = re.search(r"(\d+)\.(\d+)", text)
        if match and (int(match[1]), int(match[2])) < MIN_GIT:
            wanted = ".".join(map(str, MIN_GIT))
            raise SyncError(f"nb sync needs git {wanted} or later (found: {text}).")

    def configure(self) -> None:
        """Settings of this clone. They aren't part of the repository, so every device
        gets them here."""
        info = Path(self.text("rev-parse", "--git-path", "info"))
        info = info if info.is_absolute() else self.root / info
        info.mkdir(parents=True, exist_ok=True)
        exclude = info / "exclude"
        current = exclude.read_text(encoding="utf-8") if exclude.exists() else ""
        if _MARKER not in current:
            exclude.write_text(current + _EXCLUDE, encoding="utf-8", newline="\n")
        (info / "attributes").write_text(_ATTRIBUTES, encoding="utf-8", newline="\n")
        # LF in the repository and on disk, whatever the global settings are
        for key, value in (
            ("core.autocrlf", "false"),
            ("core.eol", "lf"),
            ("core.safecrlf", "false"),
            ("core.longpaths", "true"),
        ):
            self.run("config", key, value)

    def identity(self) -> list[str]:
        """-c options with a stand-in author when git has none configured."""
        if self.text("config", "--get", "user.email", ok=(0, 1)):
            return []
        return ["-c", "user.name=nb", "-c", "user.email=nb@localhost"]


# =============================================================================
# Syncing
# =============================================================================


@dataclass
class SyncResult:
    committed: list[str] = field(default_factory=list)  # changed here since last time
    received: list[str] = field(default_factory=list)  # changed here by the merge
    merged: list[str] = field(default_factory=list)  # changed on both sides
    pushed: bool = False
    registered: list[str] = field(default_factory=list)  # notebooks new to this device


@dataclass
class Preview:
    selection: Selection
    added: list[str]
    changed: list[str]
    deleted: list[str]
    secrets: list[str]


def preview(root: Path) -> Preview:
    """What the next sync would commit. Changes nothing, and needs no repository."""
    selection = select_files(root)
    repo = Repo(root)
    if not repo.exists():
        added = sorted(selection.files)
        return Preview(selection, added, [], [], files_with_secrets(root, added))
    tracked = set(repo.tracked())
    added = sorted(set(selection.files) - tracked)
    deleted = repo.paths("ls-files", "-z", "--deleted")
    gone = set(deleted)
    changed = [p for p in repo.paths("ls-files", "-z", "--modified") if p not in gone]
    secrets = files_with_secrets(root, added + changed)
    return Preview(selection, added, changed, deleted, secrets)


def _default_branch(repo: Repo, url: str) -> str:
    """The remote's default branch; `main` when the remote is empty."""
    try:
        out = repo.text("ls-remote", "--symref", "--", url, "HEAD")
    except SyncError as e:
        raise Offline(str(e)) from None
    match = re.search(r"^ref: refs/heads/(\S+)\s+HEAD", out, re.M)
    return match[1] if match else "main"


def init_repo(root: Path, url: str) -> None:
    """Make ROOT a repository that syncs with URL. Commits and transfers nothing.

    A ROOT that is already a repository keeps its history and branch.
    """
    repo = Repo(root)
    repo.check_version()
    existing = repo.remote_url() if repo.exists() else None
    if existing and existing != url:
        raise SyncError(
            f"{root} already syncs with {existing}. To change it: "
            f"git remote set-url {REMOTE} <url>"
        )
    branch = _default_branch(repo, url)  # also proves the URL works, before git init
    if not repo.exists():
        repo.run("init", "-q", f"--initial-branch={branch}")
    if not existing:
        repo.run("remote", "add", "--", REMOTE, url)
    repo.configure()


def _ensure_manifests(root: Path) -> bool:
    """Give registered notebooks under ROOT a `.nb.toml`, which is how the other devices
    learn about them. True if any was missing."""
    from nb.config import get_config

    config = get_config()
    wrote = False
    for nb in config.notebooks:
        directory = config.notebook_root(nb)
        if (
            directory.is_dir()
            and directory.resolve().is_relative_to(root.resolve())
            and not (directory / MANIFEST_NAME).exists()
        ):
            save_manifest(directory, Manifest(name=nb.name))
            wrote = True
    return wrote


def _commit(repo: Repo, allow_secrets: bool) -> list[str]:
    """Commit the selected files and every change to a tracked one."""
    selection = select_files(repo.root)
    new = sorted(set(selection.files) - set(repo.tracked()))
    repo.run("add", "-u")
    if new:
        # -f: .git/info/exclude covers everything not added here
        names = "\0".join(new).encode("utf-8", "surrogateescape")
        repo.run(
            "add", "-f", "--pathspec-from-file=-", "--pathspec-file-nul", stdin=names
        )
    if repo.rev("HEAD"):
        staged = repo.paths("diff", "--cached", "--name-only", "--no-renames", "-z")
    else:
        staged = repo.tracked()
    if not staged:
        return []
    if not allow_secrets:
        hits = files_with_secrets(repo.root, staged)
        if hits:
            repo.run("reset", "-q")  # the index only; the files stay as they are
            raise SecretsFound(hits)
    count = f"{len(staged)} file{'' if len(staged) == 1 else 's'}"
    message = f"nb sync from {platform.node() or 'unknown'}: {count}"
    repo.run(*repo.identity(), "commit", "-q", "-m", message)
    return staged


def _fetch(repo: Repo, branch: str) -> str | None:
    """Fetch, and return the remote branch's commit (None: the remote has no such branch)."""
    try:
        repo.run("fetch", "-q", "--prune", REMOTE)
    except SyncError as e:
        raise Offline(str(e)) from None
    return repo.rev(f"refs/remotes/{REMOTE}/{branch}")


def _check_collisions(repo: Repo, theirs: str) -> None:
    """Refuse if an incoming file would replace a different file that isn't synced here."""
    tracked = {os.path.normcase(p) for p in repo.tracked()}
    clashes = []
    present: dict[str, str] = {}  # path -> incoming blob
    for entry in repo.paths("ls-tree", "-r", "-z", theirs):
        meta, _, path = entry.partition("\t")
        if os.path.normcase(path) in tracked or not (repo.root / path).exists():
            continue
        if (repo.root / path).is_file():
            present[path] = meta.split()[2]
        else:
            clashes.append(path)
    if present:
        names = "".join(f"{p}\n" for p in present).encode("utf-8", "surrogateescape")
        hashes = repo.run("hash-object", "--stdin-paths", stdin=names).stdout.split()
        clashes += [
            path
            for (path, blob), here in zip(present.items(), hashes, strict=True)
            if here.decode() != blob
        ]
    if clashes:
        listing = "\n".join(f"  {p}" for p in clashes)
        raise SyncError(
            "These files come from another device, but a different file that isn't synced "
            f"has the same name here. Rename or move yours first:\n{listing}"
        )


def _merge(repo: Repo, theirs: str, branch: str, result: SyncResult) -> None:
    ours = repo.rev("HEAD")
    if ours is not None and not repo.text("rev-list", "-1", theirs, "^HEAD"):
        return  # nothing new
    _check_collisions(repo, theirs)

    options: list[str] = []
    if ours is not None:
        base = repo.text("merge-base", "HEAD", theirs, ok=(0, 1))
        if base:

            def changes(commit: str) -> set[str]:
                args = ("diff", "--name-only", "--no-renames", "-z", base, commit)
                return set(repo.paths(*args))

            result.merged = sorted(changes("HEAD") & changes(theirs))
        else:  # a device that had its own notes before joining
            options = ["--allow-unrelated-histories"]
        # Merges in the object database, so a conflict leaves the files alone
        trial = repo.run(
            "merge-tree",
            "--write-tree",
            "--name-only",
            "--no-messages",
            "-z",
            *options,
            "HEAD",
            theirs,
            ok=(0, 1),
        )
        if trial.returncode == 1:
            out = trial.stdout.decode("utf-8", "surrogateescape").split("\0")
            conflicts = sorted({p for p in out[1:] if p})
            raise SyncConflict(conflicts, [*options, f"{REMOTE}/{branch}"])

    repo.run(*repo.identity(), "merge", "-q", "--no-edit", *options, theirs)
    if ours is None:
        result.received = repo.tracked()
    else:
        result.received = repo.paths(
            "diff", "--name-only", "--no-renames", "-z", ours, "HEAD"
        )


def _push(repo: Repo, branch: str) -> bool:
    """False when another device pushed in the meantime."""
    done = repo.run(
        "push",
        "-q",
        "--porcelain",
        "-u",
        REMOTE,
        f"HEAD:refs/heads/{branch}",
        ok=(0, 1),
    )
    if done.returncode == 0:
        return True
    output = (done.stdout + done.stderr).decode("utf-8", "replace").strip()
    if "fetch first" in output or "non-fast-forward" in output:
        return False
    raise SyncError(f"git push failed:\n{output}")


def _register_notebooks(root: Path, received: list[str]) -> list[str]:
    """Register the notebooks whose manifest just arrived."""
    from nb.config import add_notebook, get_config

    config = get_config()
    added = []
    for path in received:
        directory = (root / path).parent
        if Path(path).name != MANIFEST_NAME or directory == root:
            continue
        manifest = load_manifest(directory)
        if manifest is None or config.notebook_for_path(directory) is not None:
            continue
        if config.get_notebook(manifest.name) is not None:
            continue  # the name is taken by a notebook elsewhere on this device
        internal = directory == root / manifest.name
        add_notebook(manifest.name, path=None if internal else directory)
        added.append(manifest.name)
    return added


def sync(
    root: Path,
    allow_secrets: bool = False,
    on_step: Callable[[str], None] = lambda step: None,
) -> SyncResult:
    """Commit, fetch, merge and push. Raises SyncError when it has to stop."""
    repo = Repo(root)
    repo.check_version()
    if not repo.exists() or repo.remote_url() is None:
        raise SyncError("Sync isn't set up here. Run: nb sync init <repository url>")
    branch = repo.branch()
    for state in ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD"):
        if repo.rev(state):
            raise SyncError(
                f"There's an unfinished merge in {root}. Edit the conflicting files, then "
                "run `git add -u` and `git commit --no-edit` there (or `git merge --abort`)."
            )
    repo.configure()

    on_step("Checking for changes")
    result = SyncResult(committed=_commit(repo, allow_secrets))

    for _ in range(PUSH_ATTEMPTS):
        on_step("Fetching")
        theirs = _fetch(repo, branch)
        if theirs is not None:
            received, merged = result.received, result.merged
            _merge(repo, theirs, branch, result)
            result.received = sorted({*received, *result.received})
            result.merged = sorted({*merged, *result.merged})
        # Only after the merge: on a new device the real manifests arrive with it, and a
        # bare one written earlier would conflict with them
        if _ensure_manifests(root):
            result.committed += _commit(repo, allow_secrets)
        if repo.rev("HEAD") is None or repo.rev("HEAD") == theirs:
            break  # nothing to send
        on_step("Sending")
        if _push(repo, branch):
            result.pushed = True
            break
    else:
        raise SyncError("Another device keeps pushing. Try again in a moment.")

    result.registered = _register_notebooks(root, result.received)
    return result
