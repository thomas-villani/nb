# Capture

Ways to get things into `nb` without opening a terminal first.

## From your phone

A small Cloudflare Worker (the free tier is plenty) holds what you send from a web page
installed on the phone. `nb` pulls it in.

### Setup

```bash
npx wrangler login     # once; opens a browser, needs Node.js
nb phone deploy        # creates the database, deploys the Worker, saves URL + token
nb phone link          # the link to open on the phone, with a QR code (phone extra)
```

Open the link on the phone and choose "Add to Home screen" (or "Install app"). On Android the
installed app also appears in the share sheet, so sharing a page sends its link. The token
travels in the link and stays on the phone; keep the link to yourself.

`nb phone deploy` again updates the Worker and keeps the token; `--new-token` replaces it, and
phones then need the new link. `nb phone status` shows what's waiting.

### What you send

| Send | Becomes |
|---|---|
| `buy pruning shears` | a todo in the general list |
| `@work/clients call Bob` | a todo in that notebook's (or section's) `todo.md`; names match by prefix or fuzzily, and an unknown name goes to the general list as typed |
| `n: idea about irrigation` (or the Note switch) | a timestamped line in the default notebook's daily for the day it was sent |
| `n: @work idea` | the same, in work's daily |
| a link on its own | a clipped note in `inbox.default_notebook`; if clipping fails, a "read <url>" todo |

`@due(friday)` and the rest of the [todo syntax](todos.md#due-dates) work in what you send.

### When it's pulled

- at the start of `nb todo` and `nb today`, at most every 10 minutes and for at most about a
  second (links wait for a full pull, since clipping is slow)
- `nb phone pull` and `nb inbox pull`
- the tray app, every 5 minutes, with a notification when something arrives

The phone keeps unsent items and retries when it's back online. Each item is written exactly
once, even when two pulls overlap.

## The Windows tray app

```bash
nb quickcapture                             # run it
nb quickcapture install                     # start it at login (no admin needed)
nb quickcapture --hotkey ctrl+shift+space   # another hotkey (default Ctrl+Alt+N)
nb quickcapture status / uninstall
```

The hotkey opens a small popup anywhere in Windows. Type a line and choose where it goes:
today's daily, or today's daily of another notebook. It's added as a todo, or as a timestamped
line with "as todo" unchecked. It needs the `quickcapture` extra.

## Web pages and documents

```bash
nb clip https://example.com/article                # into today's daily
nb clip https://example.com/article -n research    # as a note in research
nb clip https://example.com/article --to projects/reading   # append to a note
nb clip https://example.com/docs -s "Install*"     # only that section of the page
nb clip ~/Documents/report.pdf --title "Q4 report"
```

`nb clip` converts the page (or a PDF, DOCX, PPTX, EPUB, ... file) to markdown.

## Raindrop.io

`nb inbox` clips bookmarks from [Raindrop.io](https://raindrop.io) collections into notebooks,
with a short AI summary of each (`inbox.auto_summarize`). Get a token from Raindrop's
integration settings and set `RAINDROP_API_KEY`.

```bash
nb inbox list                 # what's waiting
nb inbox pull                 # clip, asking about each item
nb inbox pull --auto          # clip everything
nb inbox pull -c research     # one collection
nb inbox sync                 # bring tag and note changes over from Raindrop
nb inbox clear                # drop what's pending without clipping (Raindrop is unchanged)
nb inbox history
```

Map collections to notebooks in the config:

```yaml
inbox:
  default_notebook: bookmarks
  raindrop:
    collections:
      - name: nb-inbox
        notebook: bookmarks
      - name: research
        notebook: research
        auto_archive: false
      - name: work-reading
        notebook: work
        extra_tags: [work]
```
