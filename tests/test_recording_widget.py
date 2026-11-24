"""The recording screen and the notes typed during a recording."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from click.testing import CliRunner

import nb.cli.record as record
from nb.cli import cli
from nb.config import Config
from nb.recorder.audio import RecordingMode, RecordingSession
from nb.recorder.formatter import to_json, to_markdown
from nb.recorder.transcriber import TranscriptResult, Utterance
from nb.tui import recording as widget

NOTES = "Decisions:\n    - ship Friday\n\n  * ask Bob   about pricing"


def _result(recording_id: str) -> TranscriptResult:
    return TranscriptResult(
        recording_id=recording_id,
        duration=30.0,
        utterances=[Utterance(speaker=0, channel=0, start=0.0, end=3.0, text="Hello")],
    )


class TestMeter:
    def test_bounds(self):
        assert widget.meter(None) == "░" * widget.METER_WIDTH
        assert widget.meter(0.0) == "░" * widget.METER_WIDTH
        assert widget.meter(1.0) == "█" * widget.METER_WIDTH
        assert widget.meter(5.0) == "█" * widget.METER_WIDTH  # clipped

    def test_db_scale(self):
        half = widget.meter(10 ** (-30 / 20))  # -30 dB: half of the -60..0 range
        assert half.count("█") == widget.METER_WIDTH // 2

    def test_silence_warning_after_a_while(self):
        ch = widget._Channel("System", now=0.0)
        ch.update(0.0, now=ch.last_signal + 5)
        assert not ch.line(ch.last_signal + 5)["warn"]
        assert "no signal for 0:20" in ch.line(ch.last_signal + 20)["text"]
        ch.update(0.1, now=ch.last_signal + 21)  # signal again: warning clears
        assert not ch.line(ch.last_signal)["warn"]

    def test_no_fresh_chunk_keeps_last_reading(self):
        ch = widget._Channel("Mic", now=0.0)
        ch.update(0.2, now=0.0)
        ch.update(None, now=1.0)
        assert ch.rms == 0.2


def test_live_levels(tmp_path):
    s = RecordingSession(
        output_path=tmp_path / "x.wav",
        mic_device=None,
        loopback_device=None,
        sample_rate=16000,
        mode=RecordingMode.BOTH,
    )
    assert s.live_levels() == (None, None)
    s._mic_buffer.append(np.full((256, 1), 0.5, dtype=np.float32))
    mic, system = s.live_levels()
    assert mic == pytest.approx(0.5) and system is None


def test_save_notes_writes_and_clears(tmp_path):
    path = tmp_path / "rec.notes.md"
    widget.save_notes(path, NOTES)
    assert path.read_text(encoding="utf-8") == NOTES
    widget.save_notes(path, "   \n")
    assert not path.exists()
    widget.save_notes(None, NOTES)  # no path: nothing happens


class FakeSession:
    """Just what the screen reads from a RecordingSession."""

    def __init__(self, mode=RecordingMode.BOTH, levels=(0.1, 0.0)):
        self.mode = mode
        self.levels = levels
        self.duration = 65.0
        self.is_recording = True
        self._error = None

    def live_levels(self):
        return self.levels


@pytest.fixture
def screen(tmp_path):
    pytest.importorskip("wijjit.testing")
    return widget.RecordingScreen(
        FakeSession(),
        "standup",
        "mic + system",
        timeout_seconds=None,
        details=[("Transcript: repo/meetings", "")],
        notes_path=tmp_path / "rec.notes.md",
    )


def _harness(screen):
    from wijjit.testing import WijjitHarness

    return WijjitHarness(screen.app, size=(100, 40))


class TestScreen:
    def test_layout(self, screen):
        screen.tick()
        with _harness(screen) as h:
            h.assert_no_errors()
            text = h.screen()
            assert "Recording: standup" in text and "{{" not in text
            assert "1:05" in text
            assert "Transcript: repo/meetings" in text
            assert "Mic" in text and "System" in text
            assert "Ctrl+S stops" in text

    def test_typed_notes_are_kept_verbatim_and_saved(self, screen):
        with _harness(screen) as h:
            # the notes box has focus from the start: no Tab needed
            assert h.focused is not None and "TextArea" in type(h.focused).__name__
            h.type("ship   it")
            h.press("enter")
            h.type("  - ask Bob")
            typed = "ship   it\n  - ask Bob"
            assert screen.notes == typed
            screen.tick(force_save=True)
        assert screen.notes_path.read_text(encoding="utf-8") == typed
        assert screen.finish() == typed

    def test_ctrl_s_stops(self, screen):
        with _harness(screen) as h:
            h.type("note")
            assert h.running
            h.press("ctrl+s")
            assert not h.running
        assert screen.notes == "note"  # Ctrl+S isn't typed into the box

    def test_stop_button(self, screen):
        with _harness(screen) as h:
            h.wait_for_text("Stop Recording")
            for _ in range(5):  # tab to the button
                h.press("tab")
                if h.focused is not None and "Button" in type(h.focused).__name__:
                    break
            h.press("enter")
            assert not h.running

    def test_silent_system_channel_warns(self, screen):
        now = screen.channels[1][1].last_signal + widget.SILENCE_WARN_AFTER + 5
        screen.tick(now=now)
        with _harness(screen) as h:
            assert "no signal for 0:20" in h.screen()

    def test_timeout_shows_remaining_and_extends(self, tmp_path):
        pytest.importorskip("wijjit.testing")
        s = widget.RecordingScreen(FakeSession(), "x", "mic", timeout_seconds=120)
        s.tick()
        with _harness(s) as h:
            assert "0:55 left" in h.screen()
            assert "+5 min" in h.screen()
        s.extend(5)
        s.tick()
        assert s.app.state["remaining"] == "5:55"

    def test_recording_ending_closes_screen(self, screen):
        screen.session.is_recording = False
        assert screen.tick() is False


def test_markdown_keeps_notes_verbatim(tmp_path):
    out = tmp_path / "n.md"
    to_markdown(_result("x"), out, user_notes="\n\n" + NOTES + "  \n\n")
    body = out.read_text(encoding="utf-8")
    assert "## Notes\n\n" + NOTES + "\n" in body
    assert "## Transcript" in body


def test_blank_notes_add_no_sections(tmp_path):
    out = tmp_path / "n.md"
    to_markdown(_result("x"), out, user_notes="  \n ")
    body = out.read_text(encoding="utf-8")
    assert "## Notes" not in body and "## Transcript" not in body


@pytest.fixture
def recordings(mock_cli_config: Config, tmp_path, monkeypatch) -> Path:
    monkeypatch.setattr(record, "_check_recorder_available", lambda: True)
    monkeypatch.chdir(tmp_path)
    d = mock_cli_config.nb_dir / "recordings"
    d.mkdir(parents=True, exist_ok=True)
    return d


def test_recover_keeps_saved_notes(cli_runner: CliRunner, recordings, mock_cli_config):
    rid = "2026-11-20_1000_sync"
    to_json(_result(rid), recordings / f"{rid}.json")
    (recordings / f"{rid}.notes.md").write_text(NOTES, encoding="utf-8")
    r = cli_runner.invoke(
        cli, ["record", "recover", rid, "-n", "daily", "--no-summarize"]
    )
    assert r.exit_code == 0, r.output
    note = mock_cli_config.notebook_dir("daily") / f"{rid}.md"
    assert NOTES in note.read_text(encoding="utf-8")


def test_transcribe_retry_keeps_saved_notes(
    cli_runner: CliRunner, recordings, mock_cli_config, monkeypatch
):
    """A failed upload after `record start` leaves the WAV and notes; `record
    transcribe` later puts the notes in the note."""
    import nb.recorder.transcriber as tr

    monkeypatch.setattr(tr, "transcribe", lambda path, **k: _result(path.stem))
    monkeypatch.setattr(tr, "get_api_key", lambda: "test-key")
    rid = "2026-11-21_0900_plan"
    (recordings / f"{rid}.wav").write_bytes(b"RIFF")
    (recordings / f"{rid}.notes.md").write_text(NOTES, encoding="utf-8")
    r = cli_runner.invoke(
        cli, ["record", "transcribe", rid, "-n", "daily", "--no-summarize"]
    )
    assert r.exit_code == 0, r.output
    note = mock_cli_config.notebook_dir("daily") / f"{rid}.md"
    assert NOTES in note.read_text(encoding="utf-8")
