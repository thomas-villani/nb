"""Where transcripts go: -n, the working directory, or a prompt (stage 6)."""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

import pytest
from click.testing import CliRunner

import nb.cli.record as record
from nb.cli import cli
from nb.config import Config, NotebookConfig
from nb.recorder.transcriber import TranscriptResult, Utterance


@pytest.fixture
def repo(mock_cli_config: Config, tmp_path, monkeypatch) -> Path:
    """A notebook outside notes_root with a meetings/ section; cwd is neutral."""
    repo = tmp_path / "repo"
    (repo / "meetings").mkdir(parents=True)
    mock_cli_config.notebooks.append(NotebookConfig(name="repo", path=repo))
    neutral = tmp_path / "elsewhere"
    neutral.mkdir()
    monkeypatch.chdir(neutral)
    return repo


def _result(recording_id: str = "x") -> TranscriptResult:
    return TranscriptResult(
        recording_id=recording_id,
        duration=65.0,
        utterances=[
            Utterance(speaker=0, channel=0, start=0.0, end=5.0, text="Let's ship it"),
            Utterance(speaker=1, channel=1, start=5.5, end=9.0, text="Agreed"),
        ],
    )


@pytest.fixture
def fake_deepgram(monkeypatch):
    import nb.recorder.transcriber as tr

    calls = []

    def fake(path, **kwargs):
        calls.append(path)
        return _result(path.stem)

    monkeypatch.setattr(tr, "transcribe", fake)
    monkeypatch.setattr(tr, "get_api_key", lambda: "test-key")
    return calls


class TestTarget:
    def test_flag_with_section(self, repo):
        t = record.resolve_transcript_target("repo/meetings")
        assert (t.notebook, t.section) == ("repo", "meetings")
        assert t.note_path("2026-11-23_x") == repo / "meetings" / "2026-11-23_x.md"

    def test_cwd_notebook_and_section(self, repo, monkeypatch):
        monkeypatch.chdir(repo / "meetings")
        t = record.resolve_transcript_target(None)
        assert t.label == "repo/meetings"

    def test_no_context_means_ask(self, repo):
        assert record.resolve_transcript_target(None) is None

    def test_ask_without_terminal_uses_default(self, repo, mock_cli_config):
        t = record.ask_transcript_target()
        assert t.notebook == mock_cli_config.effective_default_notebook()

    def test_ask_prompts_for_notebook_and_section(self, repo, monkeypatch):
        monkeypatch.setattr(record, "_can_prompt", lambda: True)
        monkeypatch.setattr("rich.prompt.Prompt.ask", lambda *a, **k: "repo/calls")
        t = record.ask_transcript_target()
        assert (t.notebook, t.section) == ("repo", "calls")

    def test_ask_prompt_text_renders(self, repo, monkeypatch):
        """The real Prompt.ask renders its text as markup: "[/section]" must be
        escaped, or it raises MarkupError (only typed input is faked here)."""
        from rich.prompt import Prompt

        seen = []

        def fake_input(console, prompt, password, stream=None):
            seen.append(str(prompt))
            return "repo/calls"

        monkeypatch.setattr(record, "_can_prompt", lambda: True)
        monkeypatch.setattr(Prompt, "get_input", staticmethod(fake_input))
        t = record.ask_transcript_target()
        assert (t.notebook, t.section) == ("repo", "calls")
        assert "notebook[/section]" in seen[0]


class TestTranscribe:
    def test_mp3_lands_in_cwd_section_dated_by_file(
        self, cli_runner: CliRunner, repo, tmp_path, monkeypatch, fake_deepgram
    ):
        audio = tmp_path / "client call.mp3"
        audio.write_bytes(b"ID3fake")
        stamp = datetime(2026, 11, 10, 14, 0).timestamp()
        os.utime(audio, (stamp, stamp))
        monkeypatch.chdir(repo / "meetings")

        result = cli_runner.invoke(cli, ["transcribe", str(audio), "--no-summarize"])
        assert result.exit_code == 0, result.output
        note = repo / "meetings" / "2026-11-10_client call.md"
        assert note.exists(), result.output
        assert "Let's ship it" in note.read_text(encoding="utf-8")
        assert "Transcript saved" in result.output  # no crash outside notes_root

    def test_second_run_does_not_overwrite(
        self, cli_runner: CliRunner, repo, tmp_path, fake_deepgram
    ):
        audio = tmp_path / "standup.m4a"
        audio.write_bytes(b"fake")
        for _ in range(2):
            r = cli_runner.invoke(
                cli, ["transcribe", str(audio), "-n", "repo", "--no-summarize"]
            )
            assert r.exit_code == 0, r.output
        names = sorted(p.name for p in repo.glob("*standup*.md"))
        assert len(names) == 2 and any(n.endswith("standup-2.md") for n in names)

    def test_second_run_asks_before_uploading(
        self, cli_runner: CliRunner, repo, tmp_path, monkeypatch, fake_deepgram
    ):
        audio = tmp_path / "standup.m4a"
        audio.write_bytes(b"fake")
        args = ["transcribe", str(audio), "-n", "repo", "--no-summarize"]
        assert cli_runner.invoke(cli, args).exit_code == 0

        monkeypatch.setattr(record, "_can_prompt", lambda: True)
        r = cli_runner.invoke(cli, args, input="n\n")
        assert r.exit_code == 1 and "Already transcribed" in r.output
        assert len(fake_deepgram) == 1

        r = cli_runner.invoke(cli, args, input="y\n")
        assert r.exit_code == 0, r.output
        assert len(list(repo.glob("*standup*.md"))) == 2

    def test_summarize_adds_meeting_notes(
        self, cli_runner: CliRunner, repo, tmp_path, monkeypatch, fake_deepgram
    ):
        import nb.recorder.meeting_notes as mn

        monkeypatch.setattr(
            mn, "generate_meeting_notes", lambda text: "- Decided to ship"
        )
        audio = tmp_path / "review.mp4"
        audio.write_bytes(b"fake")
        r = cli_runner.invoke(cli, ["transcribe", str(audio), "-n", "repo"])
        assert r.exit_code == 0, r.output
        note = next(repo.glob("*review.md"))
        assert "Decided to ship" in note.read_text(encoding="utf-8")

    def test_no_context_without_terminal_uses_default(
        self, cli_runner: CliRunner, repo, tmp_path, mock_cli_config, fake_deepgram
    ):
        audio = tmp_path / "memo.ogg"
        audio.write_bytes(b"fake")
        r = cli_runner.invoke(cli, ["transcribe", str(audio), "--no-summarize"])
        assert r.exit_code == 0, r.output
        default_dir = mock_cli_config.notebook_dir(
            mock_cli_config.effective_default_notebook()
        )
        assert list(default_dir.glob("*memo.md"))


class TestRecordCommands:
    def test_recover_into_cwd_notebook(
        self, cli_runner: CliRunner, repo, mock_cli_config, monkeypatch
    ):
        from nb.recorder.formatter import to_json

        monkeypatch.setattr(record, "_check_recorder_available", lambda: True)
        rec_dir = mock_cli_config.nb_dir / "recordings"
        rec_dir.mkdir(parents=True, exist_ok=True)
        to_json(_result("2026-11-20_1000_sync"), rec_dir / "2026-11-20_1000_sync.json")

        # listed as missing a note
        r = cli_runner.invoke(cli, ["record", "recover"])
        assert "2026-11-20_1000_sync" in r.output

        monkeypatch.chdir(repo / "meetings")
        r = cli_runner.invoke(
            cli, ["record", "recover", "2026-11-20_1000_sync", "--no-summarize"]
        )
        assert r.exit_code == 0, r.output
        assert (repo / "meetings" / "2026-11-20_1000_sync.md").exists()

        # a note in a notebook outside notes_root counts as present
        r = cli_runner.invoke(cli, ["record", "recover"])
        assert "All transcripts have a note" in r.output

    def test_record_transcribe_routes_to_flag(
        self, cli_runner: CliRunner, repo, mock_cli_config, monkeypatch, fake_deepgram
    ):
        monkeypatch.setattr(record, "_check_recorder_available", lambda: True)
        rec_dir = mock_cli_config.nb_dir / "recordings"
        rec_dir.mkdir(parents=True, exist_ok=True)
        (rec_dir / "2026-11-21_0900_plan.wav").write_bytes(b"RIFF")
        r = cli_runner.invoke(
            cli,
            [
                "record",
                "transcribe",
                "2026-11-21_0900_plan",
                "-n",
                "repo/meetings",
                "--no-summarize",
            ],
        )
        assert r.exit_code == 0, r.output
        assert (repo / "meetings" / "2026-11-21_0900_plan.md").exists()


def test_clip_into_notebook_section(cli_runner: CliRunner, repo, monkeypatch):
    import nb.core.clip as clip_core
    from nb.core.clip import ClippedContent

    page = ClippedContent(
        url="https://example.com/a",
        title="Pricing Page",
        markdown="body",
        domain="example.com",
    )
    monkeypatch.setattr(clip_core, "clip_url", lambda url, **k: page)
    r = cli_runner.invoke(cli, ["clip", "https://example.com/a", "-n", "repo/meetings"])
    assert r.exit_code == 0, r.output
    assert (repo / "meetings" / "pricing-page.md").exists()
