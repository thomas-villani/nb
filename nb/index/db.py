"""SQLite database management for nb."""

from __future__ import annotations

import logging
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

_logger = logging.getLogger(__name__)

# Bump on any schema change. A database at another version has its cache tables dropped
# and rebuilt (there is no migration chain); see init_db.
SCHEMA_VERSION = 23

# Cache tables: everything here is derived from files and rebuilt by `nb index`.
CACHE_SCHEMA = """
CREATE TABLE IF NOT EXISTS notes (
    path TEXT PRIMARY KEY,         -- relative to notes_root when under it, else absolute
    id TEXT,
    title TEXT,
    date TEXT,
    notebook TEXT,
    content_hash TEXT,
    content TEXT,
    mtime REAL,
    external INTEGER DEFAULT 0,    -- 1 for reference members added with `nb add`
    source_alias TEXT,             -- member name for reference members
    updated_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_notes_date ON notes(date);
CREATE INDEX IF NOT EXISTS idx_notes_notebook ON notes(notebook);
CREATE INDEX IF NOT EXISTS idx_notes_external ON notes(external);
CREATE INDEX IF NOT EXISTS idx_notes_id ON notes(id);
CREATE INDEX IF NOT EXISTS idx_notes_source_alias ON notes(source_alias);

CREATE TABLE IF NOT EXISTS note_tags (
    note_path TEXT REFERENCES notes(path) ON DELETE CASCADE,
    tag TEXT,
    PRIMARY KEY (note_path, tag)
);
CREATE INDEX IF NOT EXISTS idx_note_tags_tag ON note_tags(tag);

CREATE TABLE IF NOT EXISTS note_links (
    source_path TEXT REFERENCES notes(path) ON DELETE CASCADE,
    target_path TEXT,
    display_text TEXT,
    link_type TEXT DEFAULT 'wiki',
    is_external INTEGER DEFAULT 0,
    line_number INTEGER,
    PRIMARY KEY (source_path, target_path)
);
CREATE INDEX IF NOT EXISTS idx_note_links_target ON note_links(target_path);
CREATE INDEX IF NOT EXISTS idx_note_links_external ON note_links(is_external);

CREATE TABLE IF NOT EXISTS note_sections (
    note_path TEXT NOT NULL,
    section TEXT NOT NULL,
    depth INTEGER NOT NULL,
    PRIMARY KEY (note_path, section),
    FOREIGN KEY (note_path) REFERENCES notes(path) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_note_sections_section ON note_sections(section);

CREATE TABLE IF NOT EXISTS todos (
    id TEXT PRIMARY KEY,
    content TEXT,
    raw_content TEXT,
    completed INTEGER DEFAULT 0,
    status TEXT DEFAULT 'pending',
    source_type TEXT,
    source_path TEXT,
    source_external INTEGER DEFAULT 0,
    source_alias TEXT,
    line_number INTEGER,
    created_date TEXT,
    due_date TEXT,
    completed_date TEXT,
    priority INTEGER,
    project TEXT,
    section TEXT,
    details TEXT,
    parent_id TEXT REFERENCES todos(id) ON DELETE CASCADE,
    content_hash TEXT
);
CREATE INDEX IF NOT EXISTS idx_todos_completed ON todos(completed);
CREATE INDEX IF NOT EXISTS idx_todos_completed_date ON todos(completed_date);
CREATE INDEX IF NOT EXISTS idx_todos_due ON todos(due_date);
CREATE INDEX IF NOT EXISTS idx_todos_parent ON todos(parent_id);
CREATE INDEX IF NOT EXISTS idx_todos_project ON todos(project);
CREATE INDEX IF NOT EXISTS idx_todos_source ON todos(source_path);
CREATE INDEX IF NOT EXISTS idx_todos_status ON todos(status);

CREATE TABLE IF NOT EXISTS todo_tags (
    todo_id TEXT REFERENCES todos(id) ON DELETE CASCADE,
    tag TEXT,
    PRIMARY KEY (todo_id, tag)
);
CREATE INDEX IF NOT EXISTS idx_todo_tags_tag ON todo_tags(tag);

CREATE TABLE IF NOT EXISTS todo_sections (
    todo_id TEXT NOT NULL,
    section TEXT NOT NULL,
    depth INTEGER NOT NULL,
    PRIMARY KEY (todo_id, section),
    FOREIGN KEY (todo_id) REFERENCES todos(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_todo_sections_section ON todo_sections(section);

-- Full-text search: external-content FTS5 over notes(title, content), kept in sync by
-- triggers so every code path that writes the notes table is indexed. Requires
-- PRAGMA recursive_triggers (set in Database.connect) so INSERT OR REPLACE fires the
-- delete trigger for the old row.
CREATE VIRTUAL TABLE IF NOT EXISTS notes_fts USING fts5(
    title, content,
    content='notes', content_rowid='rowid',
    tokenize='porter unicode61', prefix='2 3'
);
CREATE TRIGGER IF NOT EXISTS notes_fts_ai AFTER INSERT ON notes BEGIN
    INSERT INTO notes_fts(rowid, title, content) VALUES (new.rowid, new.title, new.content);
END;
CREATE TRIGGER IF NOT EXISTS notes_fts_ad AFTER DELETE ON notes BEGIN
    INSERT INTO notes_fts(notes_fts, rowid, title, content)
    VALUES ('delete', old.rowid, old.title, old.content);
END;
CREATE TRIGGER IF NOT EXISTS notes_fts_au AFTER UPDATE ON notes BEGIN
    INSERT INTO notes_fts(notes_fts, rowid, title, content)
    VALUES ('delete', old.rowid, old.title, old.content);
    INSERT INTO notes_fts(rowid, title, content) VALUES (new.rowid, new.title, new.content);
END;
"""

# State tables: not derivable from files, so they survive schema resets and rebuilds.
STATE_SCHEMA = """
CREATE TABLE IF NOT EXISTS schema_version (
    version INTEGER PRIMARY KEY
);

-- Bookmarks pulled from external services (Raindrop). Remembers what was already
-- clipped so collections that don't auto-archive aren't clipped twice.
CREATE TABLE IF NOT EXISTS inbox_items (
    id TEXT PRIMARY KEY,           -- External service item ID (e.g., Raindrop ID)
    source TEXT NOT NULL,          -- Source service (e.g., 'raindrop')
    url TEXT NOT NULL,             -- Original URL of the bookmark
    title TEXT,
    clipped_at TEXT,               -- When the item was clipped to a note
    note_path TEXT,                -- Path to the note where content was clipped
    archived INTEGER DEFAULT 0,    -- Whether item was archived in source service
    skipped INTEGER DEFAULT 0,     -- Whether item was skipped during pull
    created_at TEXT NOT NULL,
    raindrop_tags TEXT,
    raindrop_note TEXT,
    collection_name TEXT,
    last_synced_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_inbox_items_source ON inbox_items(source);
CREATE INDEX IF NOT EXISTS idx_inbox_items_url ON inbox_items(url);
CREATE INDEX IF NOT EXISTS idx_inbox_items_clipped ON inbox_items(clipped_at);

-- Note view history (`nb history`, `nb last --viewed`)
CREATE TABLE IF NOT EXISTS note_views (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    note_path TEXT NOT NULL,
    viewed_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_note_views_path ON note_views(note_path);
CREATE INDEX IF NOT EXISTS idx_note_views_time ON note_views(viewed_at);

-- Items pulled from the phone capture Worker (nb.core.phone). A row is claimed before
-- the item is written and marked done after, so overlapping pulls (tray + CLI) don't
-- write an item twice and an item written but not yet acked isn't written again.
CREATE TABLE IF NOT EXISTS phone_items (
    id TEXT PRIMARY KEY,           -- Worker item ID
    claimed_at TEXT NOT NULL,
    done_at TEXT,                  -- NULL while being written
    result TEXT                    -- what it became, e.g. "todo: General"
);
"""

# Dropped on reset/rebuild, children first. Includes tables from older schemas.
CACHE_TABLES = (
    "notes_fts",
    "todo_sections",
    "note_sections",
    "todo_tags",
    "note_tags",
    "note_links",
    "todos",
    "notes",
    # Removed features (pre-v22 databases)
    "attachments",
    "linked_files",
    "linked_notes",
    "note_aliases",
    "pinned_notes",
)

# Columns that older databases may lack in the state tables
_STATE_COLUMNS = {
    "inbox_items": (
        "raindrop_tags",
        "raindrop_note",
        "collection_name",
        "last_synced_at",
    ),
}


class Database:
    """SQLite database connection manager."""

    def __init__(self, path: Path):
        self.path = path
        self._conn: sqlite3.Connection | None = None
        # Re-entrant lock serializing access to the single shared connection.
        # The TUI runs searches via asyncio.to_thread, so the connection is opened
        # with check_same_thread=False and every statement is guarded by this lock
        # to keep one-writer-at-a-time semantics. Uncontended in the plain CLI.
        self._lock = threading.RLock()

    def connect(self) -> sqlite3.Connection:
        """Get or create a database connection."""
        if self._conn is None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(self.path, check_same_thread=False)
            self._conn.row_factory = sqlite3.Row
            # Enable foreign keys
            self._conn.execute("PRAGMA foreign_keys = ON")
            # Needed so INSERT OR REPLACE on notes fires the FTS delete trigger
            self._conn.execute("PRAGMA recursive_triggers = ON")
        return self._conn

    def close(self) -> None:
        """Close the database connection."""
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Context manager for database transactions."""
        # Hold the lock for the whole transaction so interleaved statements from
        # another thread can't land between this transaction's writes and commit.
        with self._lock:
            conn = self.connect()
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> sqlite3.Cursor:
        """Execute a SQL statement."""
        with self._lock:
            return self.connect().execute(sql, params)

    def executemany(self, sql: str, params: list[tuple[Any, ...]]) -> None:
        """Execute a SQL statement for multiple parameter sets."""
        with self._lock:
            self.connect().executemany(sql, params)

    def fetchone(self, sql: str, params: tuple[Any, ...] = ()) -> sqlite3.Row | None:
        """Execute a query and fetch one row."""
        with self._lock:
            return self.connect().execute(sql, params).fetchone()

    def fetchall(self, sql: str, params: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
        """Execute a query and fetch all rows."""
        with self._lock:
            return self.connect().execute(sql, params).fetchall()

    def commit(self) -> None:
        """Commit the current transaction."""
        with self._lock:
            if self._conn is not None:
                self._conn.commit()


def get_schema_version(db: Database) -> int:
    """Get the current schema version, or 0 if not initialized."""
    try:
        row = db.fetchone("SELECT version FROM schema_version")
        return row["version"] if row else 0
    except sqlite3.OperationalError:
        # Table doesn't exist
        return 0


def set_schema_version(db: Database, version: int) -> None:
    """Set the schema version."""
    db.execute("DELETE FROM schema_version")
    db.execute("INSERT INTO schema_version (version) VALUES (?)", (version,))
    db.commit()


def _drop_cache_tables(db: Database) -> None:
    for table in CACHE_TABLES:
        try:
            db.execute(f"DROP TABLE IF EXISTS {table}")
        except sqlite3.OperationalError as e:
            _logger.debug("Failed to drop table %s: %s", table, e)
    db.commit()


def _ensure_state_tables(db: Database) -> None:
    """Create missing state tables and columns. Idempotent and cheap, so it runs on
    every start: a state table added later (e.g. phone_items) must appear in an
    existing database without a schema bump, since a bump wouldn't recreate it."""
    conn = db.connect()
    with db._lock:
        conn.executescript(STATE_SCHEMA)
    for table, columns in _STATE_COLUMNS.items():
        have = {r["name"] for r in db.fetchall(f"PRAGMA table_info({table})")}
        for col in columns:
            if col not in have:
                db.execute(f"ALTER TABLE {table} ADD COLUMN {col} TEXT")
    db.execute(
        "CREATE INDEX IF NOT EXISTS idx_inbox_items_collection ON inbox_items(collection_name)"
    )
    db.commit()


def _create_schema(db: Database) -> None:
    with db._lock:
        db.connect().executescript(CACHE_SCHEMA)
    set_schema_version(db, SCHEMA_VERSION)


def init_db(db: Database) -> None:
    """Create the schema, or reset the cache tables if the schema version changed.

    The cache is rebuilt from files by the next index run; state tables
    (inbox history, view history) are kept.
    """
    _ensure_state_tables(db)
    version = get_schema_version(db)
    if version == SCHEMA_VERSION:
        return
    if version != 0:
        _logger.info(
            "Index schema v%s -> v%s: rebuilding cache", version, SCHEMA_VERSION
        )
        _drop_cache_tables(db)
    _create_schema(db)


# Singleton database instance
_db: Database | None = None


def get_db() -> Database:
    """Get the global database instance.

    Initializes the database on first call.
    """
    global _db
    if _db is None:
        from nb.config import get_config

        config = get_config()
        _db = Database(config.db_path)
        init_db(_db)
    return _db


def reset_db() -> None:
    """Reset the database instance (useful for testing)."""
    global _db
    if _db is not None:
        _db.close()
        _db = None


def rebuild_db(db: Database) -> None:
    """Drop the cache tables and recreate the schema.

    State tables (inbox history, view history) are kept.
    """
    _drop_cache_tables(db)
    _create_schema(db)
