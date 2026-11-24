"""Pulling phone items into the notes: write first, then ack.

`pull_phone_items` is shared by `nb phone pull`, `nb inbox pull`, the tray app's
poll and the opportunistic pull in `nb todo` / `nb today` (`maybe_pull`).

Idempotent across overlapping pulls (the tray and a CLI command at once): an item is
claimed in the `phone_items` state table before it's written and marked done after.
A done item is only acked again; a claim older than STALE_CLAIM (a crash mid-write)
is retried. A write that fails drops its claim, so the next pull tries again.
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from nb.phone.client import PhoneClient, PhoneError, PhoneItem

STALE_CLAIM = timedelta(minutes=10)
KEEP_DONE = timedelta(days=90)  # the Worker purges acked items after 30
AUTO_PULL_EVERY = 600  # seconds, for maybe_pull
AUTO_PULL_TIMEOUT = 1.0  # seconds


@dataclass
class PullResult:
    written: list[tuple[PhoneItem, str]] = field(default_factory=list)
    deferred: int = 0  # links left for a full pull
    failed: list[tuple[PhoneItem, str]] = field(default_factory=list)
    error: str | None = None  # couldn't fetch or ack

    def summary(self) -> str:
        bits = []
        if self.written:
            n = len(self.written)
            bits.append(f"{n} item{'s' if n != 1 else ''} from your phone")
        if self.deferred:
            bits.append(f"{self.deferred} link(s) left for `nb phone pull`")
        if self.failed:
            bits.append(f"{len(self.failed)} failed")
        if self.error:
            bits.append(self.error)
        return "; ".join(bits)


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _claim(item_id: str) -> str:
    """'claimed' (write it), 'done' (written before: ack only) or 'busy'."""
    from nb.index.db import get_db

    # Each statement decides atomically (another process may be pulling too).
    db = get_db()
    with db.transaction() as conn:
        cur = conn.execute(
            "INSERT OR IGNORE INTO phone_items (id, claimed_at) VALUES (?, ?)",
            (item_id, _now()),
        )
        if cur.rowcount == 1:
            return "claimed"
        stale = (datetime.now() - STALE_CLAIM).isoformat(timespec="seconds")
        cur = conn.execute(
            "UPDATE phone_items SET claimed_at = ? "
            "WHERE id = ? AND done_at IS NULL AND claimed_at < ?",
            (_now(), item_id, stale),
        )
        if cur.rowcount == 1:
            return "claimed"
        row = conn.execute(
            "SELECT done_at FROM phone_items WHERE id = ?", (item_id,)
        ).fetchone()
        return "done" if row is not None and row["done_at"] else "busy"


def _finish(item_id: str, result: str | None) -> None:
    from nb.index.db import get_db

    db = get_db()
    if result is None:
        db.execute(
            "DELETE FROM phone_items WHERE id = ? AND done_at IS NULL", (item_id,)
        )
    else:
        db.execute(
            "UPDATE phone_items SET done_at = ?, result = ? WHERE id = ?",
            (_now(), result, item_id),
        )
    db.commit()


def _prune() -> None:
    from nb.index.db import get_db

    cutoff = (datetime.now() - KEEP_DONE).isoformat(timespec="seconds")
    db = get_db()
    db.execute(
        "DELETE FROM phone_items WHERE done_at IS NOT NULL AND done_at < ?", (cutoff,)
    )
    db.commit()


def process(
    items: list[PhoneItem],
    client: PhoneClient,
    clip_links: bool = True,
    on_item: Callable[[PhoneItem, str], None] | None = None,
) -> PullResult:
    """Write ITEMS (oldest first), then ack the written ones."""
    from nb.phone.items import apply, parse

    result = PullResult()
    to_ack = []
    for item in items:
        if not clip_links and parse(item).kind == "clip":
            result.deferred += 1
            continue
        state = _claim(item.id)
        if state == "done":
            to_ack.append(item.id)
            continue
        if state == "busy":
            continue
        try:
            what = apply(item)
        except Exception as e:
            _finish(item.id, None)
            result.failed.append((item, f"{type(e).__name__}: {e}"))
            continue
        _finish(item.id, what)
        to_ack.append(item.id)
        result.written.append((item, what))
        if on_item:
            on_item(item, what)
    try:
        client.ack(to_ack)
    except PhoneError as e:
        result.error = f"written, but not acked yet ({e}); the next pull acks them"
    _prune()
    return result


def pull_phone_items(
    client: PhoneClient | None = None,
    clip_links: bool = True,
    on_item: Callable[[PhoneItem, str], None] | None = None,
) -> PullResult | None:
    """Fetch pending items, write them, ack them. None when phone capture isn't set up.

    CLIP_LINKS False leaves bare links on the Worker (clipping fetches the page,
    too slow for an opportunistic pull).
    """
    client = client or PhoneClient.from_env()
    if client is None:
        return None
    try:
        items = client.pending()
    except PhoneError as e:
        return PullResult(error=str(e))
    _mark_pulled()
    return process(items, client, clip_links=clip_links, on_item=on_item)


# --- the opportunistic pull ------------------------------------------------------


def _stamp_path() -> Path:
    from nb.config import get_config

    return get_config().notes_root / ".nb" / "phone-pull.json"


def last_pull() -> float | None:
    try:
        return float(json.loads(_stamp_path().read_text(encoding="utf-8"))["at"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _mark_pulled() -> None:
    try:
        path = _stamp_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"at": time.time()}), encoding="utf-8")
    except OSError:
        pass


def maybe_pull() -> PullResult | None:
    """The pull at the start of `nb todo` / `nb today`: at most every AUTO_PULL_EVERY,
    giving up after AUTO_PULL_TIMEOUT, silent on failure, and leaving links for a full
    pull. None when nothing was tried or nothing came."""
    client = PhoneClient.from_env(timeout=AUTO_PULL_TIMEOUT)
    if client is None:
        return None
    last = last_pull()
    if last is not None and time.time() - last < AUTO_PULL_EVERY:
        return None
    _mark_pulled()  # also on failure: offline shouldn't cost a second every command

    fetched: list[list[PhoneItem]] = []

    def fetch() -> None:
        try:
            fetched.append(client.pending())
        except PhoneError:
            pass

    # The socket timeout doesn't cover DNS; the thread join bounds the whole fetch.
    worker = threading.Thread(target=fetch, daemon=True)
    worker.start()
    worker.join(AUTO_PULL_TIMEOUT + 0.2)
    if not fetched or not fetched[0]:
        return None
    try:
        result = process(fetched[0], client, clip_links=False)
    except Exception as e:  # a local problem, unlike being offline: say so
        return PullResult(
            error=f"couldn't pull from your phone: {type(e).__name__}: {e}"
        )
    return (
        result
        if (result.written or result.deferred or result.failed or result.error)
        else None
    )
