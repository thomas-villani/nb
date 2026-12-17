"""Transcription CLI command for nb.

Transcribes existing audio files using Deepgram.
Requires optional dependencies: uv sync --extra recorder
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import click
from rich.console import Console

from nb.cli.completion import complete_notebook
from nb.config import get_config

console = Console()


@click.command("transcribe")
@click.argument("audio_file", type=click.Path(exists=True, path_type=Path))
@click.option("--name", "-N", help="Name for the transcript (default: filename)")
@click.option(
    "--notebook",
    "-n",
    help="Notebook[/section] for the transcript (default: the current directory's, else asked)",
    shell_complete=complete_notebook,
)
@click.option("--speakers", "-s", help="Speaker names (e.g., '0:Alice,1:Bob')")
@click.option("--attendees", "-a", help="Attendee list (e.g., 'Alice,Bob,Charlie')")
@click.option(
    "--copy", "copy_file", is_flag=True, help="Copy audio file to .nb/recordings/"
)
@click.option(
    "--summarize/--no-summarize",
    default=True,
    show_default=True,
    help="Generate meeting notes from the transcript using the LLM",
)
def transcribe_cmd(
    audio_file: Path,
    name: str | None,
    notebook: str | None,
    speakers: str | None,
    attendees: str | None,
    copy_file: bool,
    summarize: bool,
) -> None:
    """Transcribe an audio or video file using Deepgram.

    AUDIO_FILE can be any format Deepgram reads: WAV, MP3, M4A, FLAC, OGG, and
    video such as MP4 or WebM (no ffmpeg needed). The note goes to -n, else the
    notebook (and section) you're in, else you're asked. It is named
    <date>_<name>.md, dated by the file's modification time.

    \b
    Examples:
      nb transcribe ~/Downloads/meeting.mp3
      nb transcribe meeting.mp4 --name client-call
      nb transcribe recording.wav -n work/clients --speakers "0:Me,1:Client"
      nb transcribe meeting.wav --copy   # Also copy to .nb/recordings/

    \b
    Requires:
      - uv sync --extra recorder
      - DEEPGRAM_API_KEY environment variable
    """
    from nb.cli.record import (
        _target_or_ask,
        _write_transcript_note,
        resolve_transcript_target,
    )
    from nb.recorder.formatter import parse_attendees, parse_speaker_names, to_json
    from nb.recorder.transcriber import TranscriptResult, get_api_key, transcribe

    if not get_api_key():
        console.print("[red]Deepgram API key not found.[/red]")
        console.print("[dim]Set DEEPGRAM_API_KEY environment variable.[/dim]")
        raise SystemExit(1)

    audio_file = Path(audio_file).resolve()
    config = get_config()

    # Ask (if needed) before the upload, so nothing waits on you afterwards
    target = _target_or_ask(resolve_transcript_target(notebook))

    # Dated by when the file was made, not when it is transcribed
    recorded_at = datetime.fromtimestamp(audio_file.stat().st_mtime)
    recording_name = name or audio_file.stem
    if recording_name[:4].isdigit() and recording_name[4:5] == "-":
        recording_id = recording_name  # already dated
    else:
        recording_id = f"{recorded_at:%Y-%m-%d}_{recording_name}"
    recording_id = _confirm_new_id(recording_id, target)

    console.print(f"[bold]Transcribing:[/bold] {audio_file.name}")
    console.print(f"[dim]Transcript: {target.label}[/dim]")

    recordings_dir = config.nb_dir / "recordings"
    recordings_dir.mkdir(parents=True, exist_ok=True)
    if copy_file:
        dest_path = recordings_dir / f"{recording_id}{audio_file.suffix}"
        if dest_path.exists():
            console.print(
                f"[yellow]File already exists in recordings: {dest_path.name}[/yellow]"
            )
        else:
            import shutil

            shutil.copy2(audio_file, dest_path)
            console.print(f"[dim]Copied to: {dest_path.name}[/dim]")
    json_output_path = recordings_dir / f"{recording_id}.json"

    console.print("[cyan]Uploading to Deepgram...[/cyan]")
    try:
        result: TranscriptResult = transcribe(
            audio_file, timeout=config.recorder.transcribe_timeout
        )
    except Exception as e:
        console.print(f"[red]Transcription failed: {e}[/red]")
        raise SystemExit(1) from e

    console.print("[cyan]Processing transcript...[/cyan]")
    speaker_names = parse_speaker_names(speakers)
    to_json(
        result,
        json_output_path,
        source_file=audio_file.name,
        recorded_at=recorded_at,
        speaker_names=speaker_names,
        attendees=parse_attendees(attendees),
    )
    console.print(f"[green]JSON saved:[/green] {json_output_path.name}")

    _write_transcript_note(
        result,
        recording_id=recording_id,
        recorded_at=recorded_at,
        target=target,
        speaker_names=speaker_names,
        summarize=summarize,
    )

    console.print()
    console.print("[bold]Transcription complete[/bold]")
    console.print(f"  Duration: {_format_duration(result.duration)}")
    console.print(f"  Speakers: {len(result.speaker_ids)}")
    console.print(f"  Utterances: {len(result.utterances)}")


def _confirm_new_id(recording_id: str, target) -> str:
    """RECORDING_ID, or the next free one after warning that the note already exists.
    Asked before the upload; without a terminal it goes ahead."""
    new_id = _unused_id(recording_id, target)
    if new_id == recording_id:
        return recording_id

    from rich.prompt import Confirm

    from nb.cli.record import _can_prompt

    console.print(
        f"[yellow]Already transcribed:[/yellow] {recording_id}.md is in {target.label}"
    )
    if _can_prompt() and not Confirm.ask(
        f"Transcribe again as {new_id}.md?", default=False
    ):
        console.print("[dim]Cancelled.[/dim]")
        raise SystemExit(1)
    return new_id


def _unused_id(recording_id: str, target) -> str:
    """RECORDING_ID, or with -2, -3, ... when that note already exists (a second
    transcription of the same file never overwrites the first note)."""
    candidate, n = recording_id, 2
    while target.note_path(candidate).exists():
        candidate, n = f"{recording_id}-{n}", n + 1
    return candidate


def _format_duration(seconds: float) -> str:
    """Format seconds as MM:SS or HH:MM:SS."""
    total = int(seconds)
    hours = total // 3600
    minutes = (total % 3600) // 60
    secs = total % 60

    if hours > 0:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def register_transcribe_commands(cli: click.Group) -> None:
    """Register transcribe command with the CLI."""
    cli.add_command(transcribe_cmd)
