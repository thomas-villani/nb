"""Configuration dataclass models for nb."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class SectionConfig:
    """Configuration for a section (subfolder) within a notebook.

    Sections are created when merging a notebook into another with --section,
    or can be manually configured. Each section can override notebook-level settings
    like todo_exclude.
    """

    name: str
    todo_exclude: bool = (
        False  # If True, exclude this section from `nb todo` by default
    )


@dataclass
class NotebookConfig:
    """Configuration for a notebook."""

    name: str
    date_based: str | bool = False  # False/"none", True/"daily", or "weekly"
    todo_exclude: bool = False  # If True, exclude from `nb todo` by default
    path: Path | None = None  # Notebook directory (None = notes_root/name)
    color: str | None = None  # Display color (e.g., "blue", "green", "#ff5500")
    icon: str | None = None  # Display icon/emoji (e.g., "📝", "🔧")
    sections: list[SectionConfig] = field(default_factory=list)  # Per-section settings

    @property
    def is_external(self) -> bool:
        """Check if this notebook is external (outside notes_root)."""
        return self.path is not None

    @property
    def date_mode(self) -> str:
        """Return normalized date mode: 'none', 'daily', or 'weekly'.

        Handles backward compatibility:
        - False/None/"none" -> "none" (flat structure)
        - True/"daily" -> "daily" (one file per day)
        - "weekly" -> "weekly" (one file per week with daily sections)
        """
        if (
            self.date_based is False
            or self.date_based is None
            or self.date_based == "none"
        ):
            return "none"
        if self.date_based is True or self.date_based == "daily":
            return "daily"
        if self.date_based == "weekly":
            return "weekly"
        return "none"


@dataclass
class LinkedNoteConfig:
    """A notebook's reference member (from `.nb.toml`), with its path resolved."""

    path: Path
    alias: str
    notebook: str  # Target notebook name (required)
    recursive: bool = True  # For directories, scan recursively
    todo_exclude: bool = (
        False  # Exclude todos from nb todo (unless explicitly requested)
    )
    sync: bool = True  # Sync todo completions back to source file
    section: str | None = None  # Section within the notebook


@dataclass
class SearchConfig:
    """Configuration for search behavior."""

    recency_decay_days: int = 30  # Half-life for recency boost


@dataclass
class TodoConfig:
    """Configuration for todo behavior."""

    default_sort: str = "source"  # source, tag, priority, created
    inbox_file: str = "todo.md"  # Name of inbox file in notes_root
    auto_complete_children: bool = True  # Complete subtasks when parent is done


@dataclass
class RecorderConfig:
    """Configuration for audio recording.

    Deepgram API key is loaded from DEEPGRAM_API_KEY environment variable.
    """

    mic_device: int | None = None  # Microphone device index (-1 or None for default)
    loopback_device: int | None = None  # System audio device index
    sample_rate: int = 16000  # Sample rate in Hz (16000 recommended for speech)
    auto_delete_audio: bool = False  # Delete WAV file after successful transcription
    transcribe_timeout: int = 600  # Deepgram API timeout in seconds (default 10 min)
    mic_speaker_label: str = "You"  # Label for microphone speaker in transcripts
    deepgram_api_key: str | None = (
        None  # Loaded from DEEPGRAM_API_KEY env var (not config)
    )


@dataclass
class ClipConfig:
    """Configuration for web clipping."""

    user_agent: str = "nb-web-clipper/1.0"  # User-Agent header for HTTP requests
    timeout: int = 30  # Request timeout in seconds
    auto_tag_domain: bool = True  # Auto-tag with source domain


@dataclass
class RaindropCollectionConfig:
    """Configuration for a single Raindrop collection mapping.

    Maps a Raindrop collection to a specific notebook with optional settings.
    """

    name: str  # Collection name in Raindrop
    notebook: str  # Target notebook in nb
    auto_archive: bool = True  # Archive after clipping
    extra_tags: list[str] = field(default_factory=list)  # Additional tags to add


@dataclass
class RaindropConfig:
    """Configuration for Raindrop.io integration.

    API token is loaded from RAINDROP_API_KEY environment variable.

    Supports both legacy single-collection config and new multi-collection mapping.
    """

    # Legacy single collection (backwards compatibility)
    collection: str = "nb-inbox"  # Collection to pull from
    auto_archive: bool = True  # Move to archive after clipping
    api_token: str | None = None  # Loaded from RAINDROP_API_KEY env var (not config)

    # Multi-collection support
    collections: list[RaindropCollectionConfig] = field(default_factory=list)

    # Sync settings
    sync_tags: bool = True  # Sync tag changes from Raindrop to notes
    sync_notes: bool = True  # Sync note changes from Raindrop to notes
    push_summary: bool = False  # Push AI summary to Raindrop note if empty

    def get_all_collections(
        self, default_notebook: str = "bookmarks"
    ) -> list[RaindropCollectionConfig]:
        """Get all configured collections, including legacy single collection.

        If `collections` list is defined, returns it.
        Otherwise, synthesizes a list from the legacy single-collection config.

        Args:
            default_notebook: Fallback notebook for legacy config (from InboxConfig)

        Returns:
            List of collection configurations
        """
        if self.collections:
            return self.collections
        # Backwards compatibility: convert single collection to list format
        return [
            RaindropCollectionConfig(
                name=self.collection,
                notebook=default_notebook,
                auto_archive=self.auto_archive,
            )
        ]


@dataclass
class InboxConfig:
    """Configuration for inbox/web clipping integration."""

    source: str = "raindrop"  # Source service (currently only "raindrop")
    default_notebook: str = "bookmarks"  # Where clips go by default
    auto_summarize: bool = True  # Auto-generate AI summary/tags when clipping
    raindrop: RaindropConfig = field(default_factory=RaindropConfig)


@dataclass
class GitConfig:
    """Configuration for git integration."""

    enabled: bool = False  # Master switch for git integration
    auto_commit: bool = True  # Auto-commit after note changes
    commit_message_template: str = (
        "Update {path}"  # Supports {path}, {notebook}, {title}, {date}
    )


@dataclass
class LLMModelConfig:
    """Configuration for LLM model selection per use case."""

    smart: str = "claude-sonnet-5-5"  # For complex tasks (planning, analysis)
    fast: str = "claude-haiku-5-5"  # For simple tasks (extraction, quick queries)


@dataclass
class LLMConfig:
    """Configuration for LLM integration (Anthropic Claude, via direct REST calls).

    API key is loaded from the ANTHROPIC_API_KEY environment variable.
    """

    models: LLMModelConfig = field(default_factory=LLMModelConfig)
    api_key: str | None = None  # Loaded from env var (not config)
    base_url: str | None = None  # Custom API endpoint (e.g., for proxies)
    max_tokens: int = 16000  # Ceiling on response tokens (thinking counts toward it)
    temperature: float | None = (
        None  # Unset by default: current Claude models reject custom sampling
    )
    system_prompt: str | None = None  # Global system prompt for all AI commands


@dataclass
class McpConfig:
    """Settings for the MCP memory server (`nb serve --mcp`).

    Exposes an `nb` notes store as cross-tool memory over the Model Context
    Protocol. See etc/mcp-memory-spec.md.
    """

    memory_notebook: str = "memory"  # default sink for remember()
    profile: str = "memory"  # memory | full (only "memory" honored currently)
    readable_notebooks: list[str] = field(default_factory=list)  # [] => all notebooks
    recall_recency_boost: float = 0.3  # passed to NoteSearch.search recency_boost
    recall_default_limit: int = 6  # default number of passages returned by recall
    log_writes: bool = True  # append agent writes to .nb/mcp.log


@dataclass
class TodoViewConfig:
    """Configuration for a saved todo view.

    Views store filter settings that can be applied when listing todos.
    """

    name: str
    filters: dict[str, Any] = field(default_factory=dict)
    # Filter keys currently supported by the CLI:
    # - notebooks: list[str] - filter to specific notebooks
    # - notes: list[str] - filter to specific note paths
    # - tag: str - filter by a single tag (note: singular, not 'tags')
    # - priority: int - filter by priority (1, 2, 3)
    # - exclude_tags: list[str] - exclude todos with these tags
    # - hide_later: bool - hide "DUE LATER" section
    # - hide_no_date: bool - hide "NO DUE DATE" section
    # - include_completed: bool - include completed todos


@dataclass
class KanbanColumnConfig:
    """Configuration for a single kanban board column.

    Columns define filters to determine which todos appear in each column.
    """

    name: str
    filters: dict[str, Any] = field(default_factory=dict)
    # Supported filter keys:
    # - status: "pending" | "in_progress" | "completed"
    # - due_today: bool - todos due today
    # - due_this_week: bool - todos due within 7 days
    # - overdue: bool - past due, not completed
    # - no_due_date: bool - todos without a due date
    # - priority: int - filter by priority (1, 2, 3)
    # - tags: list[str] - filter by tags
    color: str = "white"  # Display color for the column header


@dataclass
class KanbanBoardConfig:
    """Configuration for a kanban board.

    Boards contain multiple columns, each with their own filters.
    """

    name: str
    columns: list[KanbanColumnConfig] = field(default_factory=list)


# Default kanban board configuration
DEFAULT_KANBAN_COLUMNS = [
    KanbanColumnConfig(
        name="Backlog",
        filters={"status": "pending", "no_due_date": True},
        color="cyan",
    ),
    KanbanColumnConfig(
        name="In Progress",
        filters={"status": "in_progress"},
        color="green",
    ),
    KanbanColumnConfig(
        name="Due Today",
        filters={"due_today": True, "status": "pending"},
        color="yellow",
    ),
    KanbanColumnConfig(
        name="Done",
        filters={"status": "completed"},
        color="dim",
    ),
]


@dataclass
class Config:
    """Application configuration."""

    notes_root: Path
    editor: str
    env_file: Path | None = None  # Custom .env file path (default: .nb/.env)
    notebooks: list[NotebookConfig] = field(
        default_factory=lambda: [
            NotebookConfig(name="daily", date_based=True),
            NotebookConfig(name="projects", date_based=False),
            NotebookConfig(name="work", date_based=False),
            NotebookConfig(name="personal", date_based=False),
        ]
    )
    todo_views: list[TodoViewConfig] = field(default_factory=list)
    kanban_boards: list[KanbanBoardConfig] = field(default_factory=list)
    search: SearchConfig = field(default_factory=SearchConfig)
    todo: TodoConfig = field(default_factory=TodoConfig)
    recorder: RecorderConfig = field(default_factory=RecorderConfig)
    clip: ClipConfig = field(default_factory=ClipConfig)
    inbox: InboxConfig = field(default_factory=InboxConfig)
    git: GitConfig = field(default_factory=GitConfig)
    llm: LLMConfig = field(default_factory=LLMConfig)
    mcp: McpConfig = field(default_factory=McpConfig)
    date_format: str = "%Y-%m-%d"
    time_format: str = "%H:%M"
    daily_title_format: str = "%A, %B %d, %Y"  # e.g., "Friday, November 28, 2025"
    week_start_day: str = "monday"  # monday or sunday
    default_notebook: str | None = None  # Where context-free commands land

    def get_todo_view(self, name: str) -> TodoViewConfig | None:
        """Get a todo view configuration by name."""
        for view in self.todo_views:
            if view.name == name:
                return view
        return None

    def todo_view_names(self) -> list[str]:
        """Get list of todo view names."""
        return [view.name for view in self.todo_views]

    def get_kanban_board(self, name: str) -> KanbanBoardConfig | None:
        """Get a kanban board configuration by name."""
        for board in self.kanban_boards:
            if board.name == name:
                return board
        return None

    def kanban_board_names(self) -> list[str]:
        """Get list of kanban board names."""
        return [board.name for board in self.kanban_boards]

    def get_notebook(self, name: str) -> NotebookConfig | None:
        """Get a notebook configuration by name."""
        for nb in self.notebooks:
            if nb.name == name:
                return nb
        return None

    def notebook_names(self) -> list[str]:
        """Get list of notebook names."""
        return [nb.name for nb in self.notebooks]

    def excluded_notebooks(self) -> list[str]:
        """Get list of notebooks excluded from todo by default."""
        return [nb.name for nb in self.notebooks if nb.todo_exclude]

    def excluded_sections(self) -> list[tuple[str, str]]:
        """Get list of (notebook, section) pairs excluded from todo by default."""
        result = []
        for nb in self.notebooks:
            for sec in nb.sections:
                if sec.todo_exclude:
                    result.append((nb.name, sec.name))
        return result

    def get_notebook_path(self, name: str) -> Path | None:
        """Get the filesystem path for a notebook.

        For internal notebooks, returns notes_root/name.
        For external notebooks, returns the configured path.
        Returns None if notebook doesn't exist.
        """
        nb = self.get_notebook(name)
        if nb is None:
            return None
        if nb.path is not None:
            return nb.path
        return self.notes_root / name

    def notebook_root(self, nb: NotebookConfig) -> Path:
        """Directory of notebook NB."""
        return nb.path if nb.path is not None else self.notes_root / nb.name

    def notebook_for_path(self, path: Path) -> tuple[NotebookConfig, Path] | None:
        """The notebook whose directory contains PATH, and PATH relative to it.

        PATH may be absolute or relative to notes_root. With nested notebook
        directories, the innermost one wins.
        """
        if not path.is_absolute():
            path = self.notes_root / path
        best: tuple[NotebookConfig, Path] | None = None
        for nb in self.notebooks:
            try:
                rel = path.relative_to(self.notebook_root(nb))
            except ValueError:
                continue
            if best is None or len(rel.parts) < len(best[1].parts):
                best = (nb, rel)
        return best

    def effective_default_notebook(self) -> str | None:
        """The notebook context-free commands use: the configured default, else
        `daily` if registered, else the first notebook."""
        names = self.notebook_names()
        if self.default_notebook in names:
            return self.default_notebook
        if "daily" in names:
            return "daily"
        return names[0] if names else None

    def external_notebooks(self) -> list[NotebookConfig]:
        """Get list of external notebooks."""
        return [nb for nb in self.notebooks if nb.is_external]

    @property
    def nb_dir(self) -> Path:
        """Return path to .nb configuration directory."""
        return self.notes_root / ".nb"

    @property
    def db_path(self) -> Path:
        """Return path to SQLite database."""
        return self.nb_dir / "index.db"

    @property
    def config_path(self) -> Path:
        """Return path to config file."""
        return self.nb_dir / "config.yaml"


# Default configuration values
DEFAULT_NOTES_ROOT = Path.home() / "notes"
DEFAULT_EDITOR = "micro"

DEFAULT_CONFIG_YAML = """\
# nb configuration
# See: https://github.com/thomas-villani/nb-cli

# Root directory for all notes
notes_root: ~/notes

# Editor to use (uses $EDITOR if set, otherwise this value)
editor: micro

# Notebook directories (created under notes_root)
# Set date_based: true or "daily" for YYYY/Week/YYYY-MM-DD.md (one file per day)
# Set date_based: "weekly" for YYYY/Week.md (one file per week with daily sections)
# Set todo_exclude: true to exclude from `nb todo` by default
# Set path: to use an external directory as a notebook
# Set color: to customize display color (e.g., blue, green, #ff5500)
# Set icon: to add an emoji/icon prefix (e.g., 📝, 🔧)
notebooks:
  - name: daily
    date_based: true     # Uses date-organized structure
    icon: 📅
  - name: projects
    date_based: false
    color: cyan
    icon: 🔧
  - name: work
    date_based: true
    color: blue
  - name: personal
    date_based: true
    todo_exclude: true
    color: green
  # External notebook example:
  # - name: obsidian
  #   path: ~/Documents/Obsidian/vault
  #   date_based: false

# Search behavior
search:
  recency_decay_days: 30  # Half-life in days for recency boost

# Todo behavior
todo:
  default_sort: source           # source, tag, priority, created
  inbox_file: todo.md            # Name of inbox file in notes_root
  auto_complete_children: true   # Complete subtasks when parent done

# Date/time display formats
date_format: "%Y-%m-%d"
time_format: "%H:%M"
daily_title_format: "%A, %B %d, %Y"  # e.g., "Friday, November 28, 2025"
week_start_day: monday  # monday or sunday

# Where commands land when run outside any notebook directory
# (default: daily, else the first notebook)
# default_notebook: daily
"""
