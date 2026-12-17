# Roadmap

What's planned or wanted after 1.0. The 0.8-era brainstorm (moonshots and all) is kept in
[`docs/design/roadmap-0.8-brainstorm.md`](docs/design/roadmap-0.8-brainstorm.md); the design
behind 1.0 is [`docs/design/simplification.md`](docs/design/simplification.md).

## Meetings

- **Meeting notes from notes + transcript**: pass the notes typed during a recording to
  `generate_meeting_notes` along with the transcript, so the summary follows what you thought
  mattered.
- **Speaker names**: list the meeting's attendees (at the start, or after), have the model match
  them to Deepgram's speaker numbers from the transcript, and when it can't, let you assign
  them by listening to a short sample of each speaker. Check for simpler diarization or naming
  options first. (`-s 0:Alice,1:Bob` and `-a` exist today.)

## Capture

- **Phone**: the form could offer the notebook names for `@` (nb could post them on pull).

## Docs

- **Publish the site**: `mkdocs.yml` builds one from `nb/docs` (`mkdocs serve`). Pick a host
  (GitHub Pages is the obvious one once the repo is public). Material for MkDocs reaches end of
  life in May 2027; its successor, Zensical, reads the same `mkdocs.yml`.
