"""Output formatting for transcripts.

Converts TranscriptResult to JSON and Markdown formats.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from nb.config import get_config
from nb.recorder.transcriber import TranscriptResult, Utterance


def format_duration(seconds: float) -> str:
    """Format duration in seconds as HH:MM:SS or MM:SS.

    Args:
        seconds: Duration in seconds

    Returns:
        Formatted string like "12:34" or "1:23:45"
    """
    total_seconds = int(seconds)
    hours = total_seconds // 3600
    minutes = (total_seconds % 3600) // 60
    secs = total_seconds % 60

    if hours > 0:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def format_timestamp(seconds: float) -> str:
    """Format timestamp in seconds as [M:SS] or [H:MM:SS].

    Args:
        seconds: Time in seconds

    Returns:
        Formatted string like "[1:23]" or "[1:23:45]"
    """
    total_seconds = int(seconds)
    hours = total_seconds // 3600
    minutes = (total_seconds % 3600) // 60
    secs = total_seconds % 60

    if hours > 0:
        return f"[{hours}:{minutes:02d}:{secs:02d}]"
    return f"[{minutes}:{secs:02d}]"


def to_json(
    result: TranscriptResult,
    output_path: Path,
    source_file: str | None = None,
    recorded_at: datetime | None = None,
    speaker_names: dict[int, str] | None = None,
    attendees: list[str] | None = None,
) -> None:
    """Write transcript to JSON file.

    Args:
        result: TranscriptResult to convert
        output_path: Path for output JSON file
        source_file: Original audio filename (optional)
        recorded_at: Recording timestamp (defaults to now)
        speaker_names: Map of speaker IDs to names (optional)
        attendees: List of attendee names (optional, stored in metadata)
    """
    if recorded_at is None:
        recorded_at = datetime.now()

    # Build speaker info
    # Speaker 0 on channel 0 is the microphone (you)
    config = get_config()
    mic_label = config.recorder.mic_speaker_label
    speakers: dict[str, dict[str, Any]] = {}
    for speaker_id in result.speaker_ids:
        if speaker_names and speaker_id in speaker_names:
            label = speaker_names[speaker_id]
        elif speaker_id == 0:
            # Channel 0, speaker 0 = microphone
            label = mic_label
        else:
            label = f"Speaker {speaker_id}"
        # Determine channel from utterances
        channel = next(
            (u.channel for u in result.utterances if u.speaker == speaker_id), 0
        )
        speakers[str(speaker_id)] = {"label": label, "channel": channel}

    # Build utterances
    utterances = [
        {
            "speaker": u.speaker,
            "start": round(u.start, 2),
            "end": round(u.end, 2),
            "text": u.text,
        }
        for u in result.utterances
    ]

    # Build output structure
    data: dict[str, Any] = {
        "meta": {
            "recording_id": result.recording_id,
            "recorded_at": recorded_at.isoformat(),
            "duration_seconds": round(result.duration, 2),
        },
        "speakers": speakers,
        "utterances": utterances,
    }

    # Add optional metadata
    if source_file:
        data["meta"]["source_file"] = source_file
    if attendees:
        data["meta"]["attendees"] = attendees

    # Write file
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


@dataclass
class LoadedTranscript:
    """A transcript reconstructed from a saved recording JSON file.

    Bundles the :class:`TranscriptResult` with the metadata that was stored
    alongside it (recording timestamp, speaker labels, attendees), so a note
    can be rebuilt without re-transcribing the audio.
    """

    result: TranscriptResult
    recorded_at: datetime
    speaker_names: dict[int, str] = field(default_factory=dict)
    source_file: str | None = None
    attendees: list[str] = field(default_factory=list)


def from_json(json_path: Path) -> LoadedTranscript:
    """Reconstruct a transcript from a recording JSON file written by to_json.

    This is the inverse of :func:`to_json`. It lets the note-building half of
    the transcription workflow run against an existing transcript without
    calling Deepgram again — used by ``nb record recover``.

    Note: the stored JSON does not preserve per-word confidence scores, so the
    reconstructed utterances have ``confidence=0.0``. Channel is recovered from
    the speakers table.

    Args:
        json_path: Path to a recording JSON file.

    Returns:
        A LoadedTranscript with the result and saved metadata.

    Raises:
        KeyError, ValueError: If the JSON is missing required fields or malformed.
    """
    data = json.loads(json_path.read_text(encoding="utf-8"))
    meta = data.get("meta", {})

    speakers = data.get("speakers", {})
    speaker_channel = {
        int(sid): info.get("channel", 0) for sid, info in speakers.items()
    }
    speaker_names = {
        int(sid): info["label"] for sid, info in speakers.items() if "label" in info
    }

    utterances = [
        Utterance(
            speaker=u["speaker"],
            channel=speaker_channel.get(u["speaker"], 0),
            start=u.get("start", 0.0),
            end=u.get("end", 0.0),
            text=u.get("text", ""),
        )
        for u in data.get("utterances", [])
    ]
    utterances.sort(key=lambda u: u.start)

    recording_id = meta.get("recording_id") or json_path.stem
    result = TranscriptResult(
        recording_id=recording_id,
        duration=meta.get("duration_seconds", 0.0),
        utterances=utterances,
    )

    recorded_at_raw = meta.get("recorded_at")
    if recorded_at_raw:
        try:
            recorded_at = datetime.fromisoformat(recorded_at_raw)
        except ValueError:
            recorded_at = datetime.now()
    else:
        recorded_at = datetime.now()

    return LoadedTranscript(
        result=result,
        recorded_at=recorded_at,
        speaker_names=speaker_names,
        source_file=meta.get("source_file"),
        attendees=list(meta.get("attendees", [])),
    )


def _trim_blank_lines(text: str) -> str:
    """TEXT without blank lines at the start and end, and without trailing spaces
    on its last line; everything else (indentation, inner blank lines) is kept."""
    lines = text.replace("\r\n", "\n").split("\n")
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    if lines:
        lines[-1] = lines[-1].rstrip()
    return "\n".join(lines)


def to_markdown(
    result: TranscriptResult,
    output_path: Path,
    title: str | None = None,
    recorded_at: datetime | None = None,
    speaker_names: dict[int, str] | None = None,
    include_frontmatter: bool = True,
    tags: list[str] | None = None,
    user_notes: str | None = None,
    meeting_summary: str | None = None,
) -> None:
    """Write transcript to Markdown file.

    Args:
        result: TranscriptResult to convert
        output_path: Path for output Markdown file
        title: Document title (defaults to "Meeting Transcript")
        recorded_at: Recording timestamp (defaults to now)
        speaker_names: Map of speaker IDs to names (optional)
        include_frontmatter: Whether to include YAML frontmatter
        tags: List of tags for frontmatter
        user_notes: Notes typed during recording (optional)
        meeting_summary: LLM-generated meeting notes (optional)
    """
    if recorded_at is None:
        recorded_at = datetime.now()
    if title is None:
        title = "Meeting Transcript"

    lines: list[str] = []

    # Frontmatter
    if include_frontmatter:
        lines.append("---")
        lines.append(f"date: {recorded_at.strftime('%Y-%m-%d')}")
        if tags:
            lines.append(f"tags: [{', '.join(tags)}]")
        else:
            lines.append("tags: [meeting, transcript]")
        lines.append(f"duration: {format_duration(result.duration)}")
        lines.append("---")
        lines.append("")

    # Title and metadata
    lines.append(f"# {title}")
    lines.append("")
    lines.append(f"**Date:** {recorded_at.strftime('%Y-%m-%d %H:%M')}  ")
    lines.append(f"**Duration:** {format_duration(result.duration)}")
    lines.append("")
    lines.append("---")
    lines.append("")

    # User notes section (typed during recording), verbatim: only blank lines at
    # the start and end are dropped, so indentation and inner spacing survive
    notes = _trim_blank_lines(user_notes) if user_notes else ""
    if notes:
        lines.append("## Notes")
        lines.append("")
        lines.append(notes)
        lines.append("")

    # LLM-generated meeting summary
    if meeting_summary and meeting_summary.strip():
        lines.append("## Meeting Summary")
        lines.append("")
        lines.append(meeting_summary.strip())
        lines.append("")

    # Transcript section (add heading when notes/summary are present)
    if notes or (meeting_summary and meeting_summary.strip()):
        lines.append("## Transcript")
        lines.append("")

    # Group utterances to reduce repetition
    # Combine consecutive utterances from the same speaker
    grouped_utterances: list[tuple[int, float, str]] = []
    current_speaker: int | None = None
    current_start: float = 0.0
    current_texts: list[str] = []

    for u in result.utterances:
        if current_speaker is None:
            current_speaker = u.speaker
            current_start = u.start
            current_texts = [u.text]
        elif u.speaker == current_speaker:
            current_texts.append(u.text)
        else:
            # Emit current group
            grouped_utterances.append(
                (current_speaker, current_start, " ".join(current_texts))
            )
            current_speaker = u.speaker
            current_start = u.start
            current_texts = [u.text]

    # Emit final group
    if current_speaker is not None and current_texts:
        grouped_utterances.append(
            (current_speaker, current_start, " ".join(current_texts))
        )

    # Get mic speaker label from config
    config = get_config()
    mic_label = config.recorder.mic_speaker_label

    # Write utterances
    for speaker_id, start, text in grouped_utterances:
        if speaker_names and speaker_id in speaker_names:
            label = speaker_names[speaker_id]
        elif speaker_id == 0:
            # Channel 0, speaker 0 = microphone
            label = mic_label
        else:
            label = f"Speaker {speaker_id}"
        timestamp = format_timestamp(start)
        lines.append(f"**{label}** {timestamp}: {text}")
        lines.append("")

    # Write file
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def parse_speaker_names(speaker_arg: str | None) -> dict[int, str]:
    """Parse speaker names from CLI argument.

    Args:
        speaker_arg: String like "0:Alice,1:Bob" or None

    Returns:
        Dict mapping speaker IDs to names
    """
    if not speaker_arg:
        return {}

    result: dict[int, str] = {}
    for pair in speaker_arg.split(","):
        pair = pair.strip()
        if ":" not in pair:
            continue
        id_str, name = pair.split(":", 1)
        try:
            speaker_id = int(id_str.strip())
            result[speaker_id] = name.strip()
        except ValueError:
            continue

    return result


def parse_attendees(attendees_arg: str | None) -> list[str]:
    """Parse attendees from CLI argument.

    Args:
        attendees_arg: Comma-separated string like "Alice,Bob,Charlie" or None

    Returns:
        List of attendee names
    """
    if not attendees_arg:
        return []

    return [name.strip() for name in attendees_arg.split(",") if name.strip()]
