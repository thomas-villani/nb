"""Interactive recording widget using Wijjit.

A fullscreen screen for a recording session:
- elapsed (and remaining) time, live mic and system levels, and a warning when a
  channel has had no signal for a while
- the setup details (system audio source, output, where the transcript goes)
- a notes box, saved to disk as you type (NOTES_PATH), so a crash or a failed
  upload doesn't lose them; they go verbatim into the transcript note
- extend and stop controls (Ctrl+S stops), and auto-stop on timeout

`RecordingScreen` builds the app and does the periodic update (`tick`) separately
from running it, so tests drive it with `wijjit.testing.WijjitHarness`.
"""

from __future__ import annotations

import math
import shutil
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from nb.recorder.audio import RecordingSession

METER_WIDTH = 24
_FLOOR_DB = -60.0  # the empty end of a meter
SILENCE_RMS = 1e-4  # matches the recorder's "dead channel" threshold
SILENCE_WARN_AFTER = 15  # seconds without signal before the meter says so
NOTES_SAVE_INTERVAL = 3  # seconds
TICK_INTERVAL = 0.25  # seconds

TEMPLATE = """
{% frame border_style="single" title="Recording: " ~ name %}
  {% vstack spacing=1 %}

    {% hstack spacing=2 %}
      {% text bold=true color="red" %}● REC{% endtext %}
      {% text bold=true %}{{ elapsed }}{% endtext %}
      {% if has_timeout %}
        {% text dim=true %}{{ remaining }} left{% endtext %}
      {% endif %}
      {% text dim=true %}{{ mode }}{% endtext %}
    {% endhstack %}

    {% if levels %}
      {% vstack spacing=0 %}
        {% for m in levels %}
          {% if m.warn %}
            {% text color="yellow" %}{{ m.text }}{% endtext %}
          {% else %}
            {% text %}{{ m.text }}{% endtext %}
          {% endif %}
        {% endfor %}
      {% endvstack %}
    {% endif %}

    {% if details %}
      {% vstack spacing=0 %}
        {% for d in details %}
          {% if d.level == "error" %}
            {% text color="red" %}{{ d.text }}{% endtext %}
          {% elif d.level == "warn" %}
            {% text color="yellow" %}{{ d.text }}{% endtext %}
          {% else %}
            {% text dim=true %}{{ d.text }}{% endtext %}
          {% endif %}
        {% endfor %}
      {% endvstack %}
    {% endif %}

    {% vstack spacing=0 %}
      {% text bold=true %}Notes{% endtext %}
      {% text dim=true %}Go into the transcript note as typed; {{ notes_hint }}.{% endtext %}
      {% textarea id="user_notes" autofocus=true height=10 width=notes_width wrap=true placeholder="Type meeting notes here..." %}{% endtextarea %}
    {% endvstack %}

    {% hstack spacing=1 %}
      {% if has_timeout %}
        {% button action="extend_5" %}+5 min{% endbutton %}
        {% button action="extend_10" %}+10 min{% endbutton %}
      {% endif %}
      {% button action="stop" %}Stop Recording{% endbutton %}
    {% endhstack %}

    {% text dim=true %}Ctrl+S stops · Tab moves between the notes and the buttons{% endtext %}
    {% if message %}
      {% text color="cyan" %}{{ message }}{% endtext %}
    {% endif %}

  {% endvstack %}
{% endframe %}
"""


def _format_time(seconds: int) -> str:
    """Format seconds as M:SS or H:MM:SS."""
    hours = seconds // 3600
    minutes = (seconds % 3600) // 60
    secs = seconds % 60
    if hours > 0:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def meter(rms: float | None, width: int = METER_WIDTH) -> str:
    """A level bar for RMS (0..1), on a dB scale from -60 dB (empty) to 0 dB."""
    if not rms or rms <= 0:
        filled = 0
    else:
        db = max(_FLOOR_DB, 20 * math.log10(min(rms, 1.0)))
        filled = round((db - _FLOOR_DB) / -_FLOOR_DB * width)
    return "█" * filled + "░" * (width - filled)


class _Channel:
    """Level and last-signal time of one channel, for its meter line."""

    def __init__(self, label: str, now: float) -> None:
        self.label = label
        self.rms: float | None = None
        self.last_signal = now

    def update(self, rms: float | None, now: float) -> None:
        if rms is None:  # no fresh chunk (just flushed): keep the last reading
            return
        self.rms = rms
        if rms >= SILENCE_RMS:
            self.last_signal = now

    def line(self, now: float) -> dict[str, str]:
        quiet = int(now - self.last_signal)
        note = (
            f"no signal for {_format_time(quiet)}"
            if quiet >= SILENCE_WARN_AFTER
            else ""
        )
        return {
            "text": f"{self.label:<7}{meter(self.rms)}  {note}".rstrip(),
            "warn": note,
        }


def save_notes(path: Path | None, text: str) -> None:
    """Write the notes typed so far (an empty box removes an earlier file)."""
    if path is None:
        return
    try:
        if text.strip():
            path.write_text(text, encoding="utf-8")
        elif path.exists():
            path.unlink()
    except OSError:
        pass  # never let a notes save break a recording


class RecordingScreen:
    """The recording widget: `app` to show, `tick` for the periodic update.

    Args:
        session: Active recording session (duration, live_levels, mode, ...).
        name: Recording name for display.
        mode_str: Recording mode description (e.g., "mic + system").
        timeout_seconds: Auto-stop after this many seconds, or None for no limit.
        details: Setup lines shown under the meters, as (text, level) with level
            "" (dim), "warn" or "error": system audio source, output, transcript target.
        notes_path: Where the notes are saved while typing (None: not saved).
    """

    def __init__(
        self,
        session: RecordingSession,
        name: str,
        mode_str: str,
        timeout_seconds: int | None,
        details: list[tuple[str, str]] | None = None,
        notes_path: Path | None = None,
    ) -> None:
        from wijjit import Wijjit

        from nb.recorder.audio import RecordingMode

        self.session = session
        self.notes_path = notes_path
        self._saved_notes = ""
        self._last_save = time.time()

        now = time.time()
        self.channels: list[tuple[int, _Channel]] = []  # (index into live_levels())
        if session.mode in (RecordingMode.BOTH, RecordingMode.MIC_ONLY):
            self.channels.append((0, _Channel("Mic", now)))
        if session.mode in (RecordingMode.BOTH, RecordingMode.SYSTEM_ONLY):
            self.channels.append((1, _Channel("System", now)))

        app = self.app = Wijjit(
            initial_state={
                "elapsed": "0:00",
                "remaining": _format_time(timeout_seconds) if timeout_seconds else "",
                "timeout_seconds": timeout_seconds,
                "message": "",
                "user_notes": "",
                "levels": [],
            }
        )
        detail_rows = [{"text": t, "level": lvl} for t, lvl in details or []]
        notes_hint = (
            f"saved as you type to {notes_path.name}"
            if notes_path
            else "saved with the transcript"
        )

        @app.view("main", default=True)
        def main_view() -> dict[str, Any]:
            def get_data() -> dict[str, Any]:
                current_timeout = app.state.get("timeout_seconds")
                return {
                    "name": name,
                    "mode": mode_str,
                    "elapsed": app.state.get("elapsed", "0:00"),
                    "remaining": app.state.get("remaining", ""),
                    "has_timeout": bool(current_timeout and current_timeout > 0),
                    "message": app.state.get("message", ""),
                    "levels": app.state.get("levels", []),
                    "details": detail_rows,
                    "notes_hint": notes_hint,
                    # "fill" isn't honored by the textarea; size it to the terminal
                    "notes_width": max(
                        40, min(120, shutil.get_terminal_size().columns - 6)
                    ),
                }

            return {"template": TEMPLATE, "data": get_data}

        @app.on_action("stop")
        def on_stop(event: Any) -> None:
            self.stop()

        @app.on_key("ctrl+s")
        def on_ctrl_s(event: Any) -> None:
            self.stop()

        @app.on_action("extend_5")
        def on_extend_5(event: Any) -> None:
            self.extend(5)

        @app.on_action("extend_10")
        def on_extend_10(event: Any) -> None:
            self.extend(10)

    @property
    def notes(self) -> str:
        return self.app.state.get("user_notes") or ""

    def stop(self, message: str = "Stopping recording...") -> None:
        self.app.state["message"] = message
        self.app.quit()

    def extend(self, minutes: int) -> None:
        current = self.app.state.get("timeout_seconds") or 0
        self.app.state["timeout_seconds"] = current + minutes * 60
        self.app.state["message"] = f"Extended by {minutes} minutes"

    def tick(self, now: float | None = None, force_save: bool = False) -> bool:
        """One periodic update: time, levels, notes autosave, timeout. False once the
        screen should close (recording ended, failed, or ran out of time)."""
        now = time.time() if now is None else now
        session = self.session
        if not session.is_recording or session._error:
            self.app.quit()
            return False

        elapsed = int(session.duration)
        self.app.state["elapsed"] = _format_time(elapsed)

        levels = session.live_levels()
        for index, channel in self.channels:
            channel.update(levels[index], now)
        self.app.state["levels"] = [channel.line(now) for _, channel in self.channels]

        notes = self.notes
        if notes != self._saved_notes and (
            force_save or now - self._last_save >= NOTES_SAVE_INTERVAL
        ):
            save_notes(self.notes_path, notes)
            self._saved_notes, self._last_save = notes, now

        current_timeout = self.app.state.get("timeout_seconds")
        if current_timeout and current_timeout > 0:
            remaining = max(0, current_timeout - elapsed)
            self.app.state["remaining"] = _format_time(remaining)
            if remaining <= 0:
                self.stop("Time's up! Stopping recording...")
                return False
        return True

    def finish(self) -> str:
        """Save the notes one last time and return them, exactly as typed."""
        notes = self.notes
        save_notes(self.notes_path, notes)
        return notes

    def run(self) -> str:
        """Show the screen until stopped or timed out; returns the notes."""
        done = threading.Event()

        def timer_loop() -> None:
            while not done.is_set():
                try:
                    if not self.tick():
                        return
                except Exception:
                    pass  # a display glitch must never end a recording
                time.sleep(TICK_INTERVAL)

        timer = threading.Thread(target=timer_loop, daemon=True)
        timer.start()
        try:
            self.app.run()
        except KeyboardInterrupt:
            pass
        done.set()
        return self.finish()


def run_recording_widget(
    session: RecordingSession,
    name: str,
    mode_str: str,
    timeout_seconds: int | None,
    details: list[tuple[str, str]] | None = None,
    notes_path: Path | None = None,
) -> str:
    """Run the interactive recording widget (see `RecordingScreen`). Blocks until the
    user stops the recording or the timeout is reached; returns the typed notes."""
    return RecordingScreen(
        session, name, mode_str, timeout_seconds, details, notes_path
    ).run()
