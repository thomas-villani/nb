"""Resolve a note reference (`nb open REF`) to a file: the staged matcher.

`resolve_ref` splits REF into an optional notebook prefix and a path relative to the
notebook, then tries the stages in `_STAGES` in order. The first stage with any match
decides: one match is the answer, several are returned for a picker (never a fall-through
to a looser stage). Dates sit between the exact stages and the loose ones, so a note named
"friday-retro" is found by `friday-retro`, and `friday` still means that day's daily.

Scope: an explicit notebook (`-n`, or a leading notebook name) is searched alone. Otherwise
the working directory's notebook goes first and every notebook second; outside any notebook
everything is searched at once (dates still mean the default notebook's daily). When no
stage matches, `suggestions` holds the closest names ("did you mean").

Candidates come from the index, refreshed for the scope first (a stat per unchanged file),
so members, converted documents and titles are all included and edits made elsewhere count.
This module never prompts; `nb.cli.utils.resolve_note_ref` adds the picker and messages,
and MCP `read_note` reports ambiguity as text.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from nb import config as _config


@dataclass
class Candidate:
    """One indexed note, with the keys the stages match on (lowercased)."""

    path: Path  # absolute
    notebook: str | None
    rel: str  # notebook-relative, posix, without a .md suffix (members: the file name)
    title: str
    alias: str | None
    mtime: float

    @property
    def stem(self) -> str:
        return self.rel.rsplit("/", 1)[-1]

    @property
    def label(self) -> str:
        return f"{self.notebook}/{self.rel}" if self.notebook else self.rel


@dataclass
class Resolution:
    path: Path | None = None
    stage: str = "none"  # which stage decided (see _STAGES), "file", "date", or "none"
    matches: list[Candidate] = field(default_factory=list)  # several: pick one
    suggestions: list[Candidate] = field(default_factory=list)  # nothing matched
    notebook: str | None = None  # where a new note named REF would go
    rel: str = ""  # REF without the notebook prefix
    when: date | None = None  # REF read as a date (path is that daily, maybe missing)

    @property
    def ambiguous(self) -> bool:
        return self.path is None and bool(self.matches)


def _norm(text: str) -> str:
    text = text.strip().replace("\\", "/").strip("/")
    if text.startswith("./"):
        text = text[2:]
    if text.lower().endswith(".md"):
        text = text[:-3]
    return text.lower()


def _segments(c: Candidate, q: str) -> bool:
    """Each part of Q is inside the matching part of the path's tail:
    "clients/acme" matches "clients/2026-11-02_acme-kickoff"."""
    qs = q.split("/")
    if len(qs) < 2:
        return False
    rs = c.rel.lower().split("/")
    return len(rs) >= len(qs) and all(
        a in b for a, b in zip(qs, rs[-len(qs) :], strict=True)
    )


_STAGES: list[tuple[str, Callable[[Candidate, str], bool]]] = [
    ("alias", lambda c, q: c.alias is not None and c.alias.lower() == q),
    ("path", lambda c, q: c.rel.lower() == q),
    ("stem", lambda c, q: c.stem.lower() == q),
    # (dates are tried here; see resolve_ref)
    ("path-prefix", lambda c, q: c.rel.lower().startswith(q)),
    ("stem-prefix", lambda c, q: c.stem.lower().startswith(q)),
    ("substring", lambda c, q: q in c.rel.lower()),
    ("segments", _segments),
    ("title", lambda c, q: c.title.lower() == q),
    ("title-substring", lambda c, q: bool(c.title) and q in c.title.lower()),
]
_EXACT = 3  # the first three stages run before dates


def _match(
    q: str, cands: list[Candidate], stages: list[tuple[str, Callable]]
) -> tuple[str, list[Candidate]] | None:
    for name, test in stages:
        hits = [c for c in cands if test(c, q)]
        if hits:
            hits.sort(key=lambda c: -c.mtime)  # newest first in a picker
            return name, hits
    return None


def _as_date(text: str) -> date | None:
    """TEXT as a date, but only when all of it reads as one ("meeting 3" is not).

    Words alone count only as named days and weekdays ("today", "last friday"); a bare
    month ("may", "march") is left to name a note.
    """
    from nb.utils.dates import NAMED_DATES, WEEKDAYS, parse_fuzzy_date

    words = text.strip().lower().split()
    if not any(ch.isdigit() for ch in text):
        if words and words[0] in ("next", "last") and len(words) == 2:
            words = words[1:]
        if " ".join(words) not in NAMED_DATES and not (
            len(words) == 1 and words[0] in (*WEEKDAYS, "week")
        ):
            return None
    return parse_fuzzy_date(text, fuzzy=False)


def _lookup_notebook(name: str) -> str | None:
    """A registered notebook by name (case-insensitive), or by unique prefix."""
    config = _config.get_config()
    names = config.notebook_names()
    low = name.lower()
    for n in names:
        if n.lower() == low:
            return n
    prefixed = [n for n in names if n.lower().startswith(low)]
    return prefixed[0] if len(prefixed) == 1 else None


def candidates(notebook: str | None = None, refresh: bool = True) -> list[Candidate]:
    """Indexed notes of NOTEBOOK (None: every note), after an incremental refresh."""
    from nb.index.db import get_db
    from nb.index.scanner import index_all_notes

    config = _config.get_config()
    if refresh:
        index_all_notes(notebook=notebook)
    db = get_db()
    sql = "SELECT path, notebook, title, source_alias, mtime FROM notes"
    params: tuple = ()
    if notebook is not None:
        sql += " WHERE notebook = ?"
        params = (notebook,)

    # Paths are compared as lowercased posix strings (Path.relative_to per row was
    # most of the cost on a large index).
    root = config.notes_root.as_posix().rstrip("/")
    dirs: dict[str | None, str] = {}
    out = []
    for row in db.fetchall(sql, params):
        stored = row["path"]
        full = stored if Path(stored).is_absolute() else f"{root}/{stored}"
        path = Path(full)
        nb = row["notebook"] or None
        if nb not in dirs:
            d = config.notebook_dir(nb) if nb else config.notes_root
            dirs[nb] = d.as_posix().rstrip("/").lower() + "/"
        prefix = dirs[nb]
        if full.lower().startswith(prefix):
            rel = full[len(prefix) :]
        else:  # a reference member outside the notebook's directory
            rel = path.name
        if rel.lower().endswith(".md"):
            rel = rel[:-3]
        out.append(
            Candidate(
                path=path,
                notebook=nb,
                rel=rel,
                title=row["title"] or "",
                alias=row["source_alias"],
                mtime=row["mtime"] or 0.0,
            )
        )
    return out


def _suggest(q: str, cands: list[Candidate], n: int = 5) -> list[Candidate]:
    from nb.utils.fuzzy import get_fuzzy_matches

    keys: dict[str, Candidate] = {}
    for c in cands:
        for key in (c.stem, c.rel, c.label):
            keys.setdefault(key.lower(), c)
    seen: list[Candidate] = []
    for key in get_fuzzy_matches(q, list(keys), n=n * 3):
        c = keys[key]
        if c not in seen:
            seen.append(c)
    return seen[:n]


def resolve_ref(
    ref: str,
    notebook: str | None = None,
    *,
    create_daily: bool = False,
    use_cwd: bool = True,
    readable: Callable[[str | None], bool] | None = None,
    refresh: bool = True,
) -> Resolution:
    """Resolve REF (see the module docstring). Never prompts.

    Args:
        ref: What the user typed: "ideas", "work/meet", "friday", a path to a file.
        notebook: Explicit notebook (`-n`); REF is then a path inside it.
        create_daily: When REF is a date, create that daily if missing.
        use_cwd: Let the working directory choose the first notebook (off for MCP).
        readable: Optional notebook filter; notes it rejects are never candidates.
        refresh: Refresh the index for the scope first.
    """
    from nb.core.context import resolve_context
    from nb.core.daily import daily_path, ensure_daily

    config = _config.get_config()
    raw = ref.strip()

    # A path to an existing file (absolute, or relative to the working directory).
    as_file = Path(raw).expanduser()
    if as_file.suffix and as_file.is_file():
        return Resolution(path=as_file.resolve(), stage="file", rel=raw)

    here = resolve_context() if use_cwd else None
    local = here.notebook if here is not None and here.from_location else None

    explicit = None
    rest = raw
    if notebook:
        explicit = _lookup_notebook(notebook) or notebook
    elif "/" in raw.replace("\\", "/"):
        first, _, tail = raw.replace("\\", "/").partition("/")
        named = _lookup_notebook(first)
        if named and tail:
            # "daily/x" inside a repo with a daily/ folder means the folder, if it exists
            shadowed = (
                local
                and local != named
                and (config.notebook_dir(local) / first).is_dir()
            )
            if not shadowed:
                explicit, rest = named, tail

    q = _norm(rest)
    res = Resolution(rel=rest)
    if not q:
        return res

    def pool(nb: str | None) -> list[Candidate]:
        cands = candidates(nb, refresh=refresh)
        if readable is not None:
            cands = [c for c in cands if readable(c.notebook)]
        return cands

    # Scopes, narrowest first; the date and create targets use the first one.
    if explicit:
        scopes: list[str | None] = [explicit]
    elif local:
        scopes = [local, None]
    else:
        scopes = [None]
    target = explicit or (here.notebook if here is not None else None)
    res.notebook = explicit or local or target

    # A date wins over the loose stages, but not over a note of exactly that name. The
    # dailies themselves are named by date, so they don't count as such a note.
    when = _as_date(rest) if target is not None else None

    def not_daily(c: Candidate) -> bool:
        return when is None or c.stem != when.isoformat()

    searched: list[Candidate] = []
    for i, scope in enumerate(scopes):
        cands = pool(scope)
        searched = cands
        hit = _match(q, [c for c in cands if not_daily(c)], _STAGES[:_EXACT])
        if hit is None and i == 0 and when is not None and target is not None:
            res.when, res.stage, res.notebook = when, "date", target
            if create_daily:
                res.path = ensure_daily(when, target)
            else:
                p = daily_path(when, target)
                res.path = p if p.exists() else None
            return res
        if hit is None:
            hit = _match(q, cands, _STAGES[_EXACT:])
        if hit is not None:
            res.stage, hits = hit
            if len(hits) == 1:
                res.path = hits[0].path
            else:
                res.matches = hits
            return res

    res.suggestions = _suggest(q, searched)
    return res
