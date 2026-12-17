# AI

`nb` calls Claude for three things: `nb summarize`, the meeting notes after a recording, and
the summaries of clipped bookmarks. Anthropic is the only provider; set `ANTHROPIC_API_KEY`.
For questions across your notes, connect an agent instead (see [Agents](agents.md)).

## Summaries

```bash
nb summarize                         # today's daily
nb summarize yesterday
nb summarize vizier/design/storage   # one note
nb summarize vizier                  # a whole notebook
nb summarize vizier --days 7         # its last week
nb summarize --tag client-x          # every note with a tag
nb summarize vizier -p "focus on decisions and open questions"
```

Each run is one request. For a notebook or a tag, every matching note goes in, including
documents added with `nb add` (as their converted text). If they don't all fit, the longest
notes are trimmed to their beginning and end, and only as a last resort are the oldest left
out.

| Option | |
|---|---|
| `-o today` | append the summary to today's daily |
| `-o work/summaries` | save it as a note (a notebook alone: a new note there) |
| `-fm` | store it in the note's front matter (one note only) |
| `--fast` | the fast model instead of the smart one |
| `-C` | copy it to the clipboard |

## Models

`llm.models.smart` and `llm.models.fast` in the config choose the models. `llm.max_tokens`,
`llm.system_prompt` and `llm.base_url` (for a proxy) are there too.
