# Meetings

`nb record` captures your microphone and the computer's audio, transcribes the recording with
speaker labels, and has Claude write meeting notes. It needs the `recorder` extra,
`DEEPGRAM_API_KEY` for transcription and `ANTHROPIC_API_KEY` for the notes.

## Recording

```bash
nb record start                       # 30-minute auto-stop (nb rec start)
nb record start -t 60                 # up to an hour (-t 0: no limit)
nb record start -N standup            # a name for the recording
nb record start -n work/clients       # where the note goes
nb record start --mic-only            # just you (dictation: -d)
nb record start --no-summarize        # transcript only, no meeting notes
```

While it records, a screen shows the elapsed time, live levels for the microphone and the
system audio, a warning if either goes silent, and a box for your own notes. The notes are saved
as you type; Ctrl+S stops the recording.

When it stops, the audio is sent to Deepgram, and the note is written with your notes, the
meeting notes and the transcript:

```markdown
## Notes            (what you typed, as typed)
## Meeting Summary  (from Claude)
## Transcript       ([0:12] You: ...)
```

### Where the note goes

`-n notebook[/section]`, else the notebook (and section) you're in, else you're asked when the
recording stops (Enter takes the default notebook). The note is `<that directory>/<recording
id>.md`. The audio and the raw transcript stay in `~/notes/.nb/recordings/`.

### Audio setup

On Windows, system audio is captured with WASAPI loopback from whatever output device is in
use, so participants are recorded through headphones and Bluetooth too, and a device change
mid-meeting is followed. `nb record test` checks your devices and recommends a setup (`--save` keeps it);
`nb record devices` lists them. Each channel is leveled after recording.

## Speakers

Deepgram numbers the speakers. The microphone channel is labeled `You`
(`recorder.mic_speaker_label`). To name the others when transcribing again:

```bash
nb record transcribe <id> -s "0:Alice,1:Bob"
nb record transcribe <id> -a "Alice,Bob,Charlie"    # attendees, for the meeting notes
```

## Other recordings

```bash
nb record list                        # recordings and whether they're transcribed
nb record transcribe <id>             # transcribe (again)
nb record transcribe --all            # everything pending
nb record recover [<id>]              # rebuild the note from the saved transcript, no upload
nb record purge                       # delete transcribed audio, keep the transcripts
```

`nb record recover` also rescues a recording whose note was never written, for example after a
crash: the WAV file is valid up to the moment it stopped.

### Files from elsewhere

`nb transcribe` takes any audio or video file Deepgram reads (WAV, MP3, M4A, FLAC, OGG, MP4,
WebM, ...) and writes the same kind of note, dated by the file's modification time:

```bash
nb transcribe ~/Downloads/client-call.mp4 -n work/clients
nb transcribe meeting.wav --speakers "0:Me,1:Client" --no-summarize
```

If the note already exists, it asks before transcribing again, and writes a second note (`-2`, `-3`)
rather than overwriting the first.
